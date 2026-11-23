"""Hourly upload of closed hours to the bucket, and the laptop's fetch back (D-042).

   data/<layer>/<table>/dt=D/hour=H/<files>   ──►  s3://<bucket>/<layer>/<table>/dt=D/hour=H/<files>

Why the same path on both sides: `pl.scan_parquet("s3://bucket/feeds/tables/x/dt=*/…")` and
the local scan are the same code with a different root (DATA_PLAN §6).
Why a manifest per hour (`.uploaded.json`): the upload is resumable and auditable; a file is
listed only after the bucket confirmed its size, with the local sha256 beside it. Prune
deletes an hour only when every file in it is in the manifest; on the VPS it runs for the
feeds layer and, since the laptop stopped pulling (D-063), for raw/events/spot too.
`push` is the other direction for things that are not hour partitions (the refresh's derived
reports/ on the burst server, D-063): every file under a prefix that the bucket lacks.
Why boto3 and not rsync/rclone: one client, in the repo, also used by `fetch`; multipart
and retries come with it.
"""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .spec import read_env_file

log = logging.getLogger(__name__)

MANIFEST = ".uploaded.json"
DEFAULT_LAYERS = ("raw", "events", "spot", "reference", "backfill", "feeds")
CLOSE_GRACE_S = 300  # an hour is closed this long after it ended (last flush + rotation)


def s3_client(env_path: str = "~/.config/polymm/s3.env"):
    import boto3
    from botocore.config import Config

    env = read_env_file(env_path)
    missing = [k for k in ("S3_ENDPOINT", "S3_REGION", "S3_BUCKET", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY") if k not in env]
    if missing:
        raise SystemExit(f"{env_path}: missing {missing}")
    c = boto3.client("s3", endpoint_url=env["S3_ENDPOINT"], region_name=env["S3_REGION"],
                     aws_access_key_id=env["AWS_ACCESS_KEY_ID"], aws_secret_access_key=env["AWS_SECRET_ACCESS_KEY"],
                     config=Config(retries={"max_attempts": 5, "mode": "standard"}, max_pool_connections=8))
    return c, env["S3_BUCKET"]


@functools.lru_cache(maxsize=1)
def transfer_config():
    """Why cap the transfer threads: the first VPS run peaked at 2 GB with boto3's default 10
    threads × 8 MB parts on 160 MB files; 4 threads × 16 MB keeps the same speed on the
    datacenter link (same region) and leaves the recorders their memory on the 4 GB box."""
    from boto3.s3.transfer import TransferConfig

    return TransferConfig(max_concurrency=4, multipart_chunksize=16 * 2**20, multipart_threshold=32 * 2**20)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hour_dirs(root: Path, layers=DEFAULT_LAYERS):
    """Every partition directory holding files: …/dt=D/hour=H, or …/dt=D when there is no hour level."""
    for layer in layers:
        base = root / layer
        if not base.exists():
            continue
        for dt in sorted(base.glob("*/dt=*")) + sorted(base.glob("*/*/dt=*")):
            try:
                hours = sorted(dt.glob("hour=*"))
                for d in hours or [dt]:
                    if any(p.is_file() and not p.name.startswith(".") for p in d.iterdir()):
                        yield d
            except PermissionError as e:
                # Why not raise: a partition we cannot read right now (a deploy made the tree
                # unreachable for ~1 s on 2026-11-13, three runs died) is retried next hour;
                # the other partitions must not wait for it
                log.warning("skipping %s: %s", dt, e)


def partition_end(d: Path) -> datetime | None:
    """When the partition stopped receiving writes: the end of its hour (or day)."""
    try:
        day = next(p for p in d.parts if p.startswith("dt=")).split("=")[1]
        t = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if d.name.startswith("hour="):
            return t + timedelta(hours=int(d.name.split("=")[1]) + 1)
        return t + timedelta(days=1)
    except (StopIteration, ValueError):
        return None


def is_closed(d: Path, now: datetime | None = None) -> bool:
    end = partition_end(d)
    now = now or datetime.now(timezone.utc)
    if end is None or end + timedelta(seconds=CLOSE_GRACE_S) > now:
        return False
    return not any(p.suffix == ".tmp" for p in d.iterdir())


def load_manifest(d: Path) -> dict:
    m = d / MANIFEST
    try:
        return json.loads(m.read_text()) if m.exists() else {}
    except json.JSONDecodeError:
        return {}


def remote_listing(client, bucket: str, prefix: str) -> dict[str, tuple[int, str]]:
    out = {}
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for o in page.get("Contents", []):
            out[o["Key"]] = (o["Size"], o.get("ETag", "").strip('"'))
    return out


def upload_partition(client, bucket: str, root: Path, d: Path, dry: bool = False) -> tuple[int, int]:
    """Upload the files of one partition that the manifest does not list yet. Returns (files, bytes)."""
    man = load_manifest(d)
    files = sorted(p for p in d.iterdir() if p.is_file() and not p.name.startswith(".") and p.suffix != ".tmp")
    n = b = 0
    changed = False
    remote: dict[str, tuple[int, str]] | None = None
    for p in files:
        size = p.stat().st_size
        rec = man.get(p.name)
        if rec and rec.get("size") == size:
            continue
        key = str(p.relative_to(root))
        if remote is None:
            # Why list the bucket once per partition: a second machine holding the same days
            # (the laptop's copy of what the VPS uploaded) must not send them again; one LIST
            # per partition tells us what is already there, and a size match is recorded as done
            remote = remote_listing(client, bucket, str(d.relative_to(root)) + "/")
        if key in remote and remote[key][0] == size:
            man[p.name] = {"size": size, "sha256": sha256(p), "etag": remote[key][1], "uploaded_at": "already in bucket"}
            changed = True
            continue
        if dry:
            log.info("would upload %s (%d B)", key, size)
            n += 1
            b += size
            continue
        digest = sha256(p)
        client.upload_file(str(p), bucket, key, Config=transfer_config())
        head = client.head_object(Bucket=bucket, Key=key)
        if head["ContentLength"] != size:
            raise RuntimeError(f"size mismatch after upload: {key} local {size} remote {head['ContentLength']}")
        man[p.name] = {"size": size, "sha256": digest, "etag": head.get("ETag", "").strip('"'),
                       "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        changed = True
        n += 1
        b += size
    if changed:
        tmp = d / (MANIFEST + ".tmp")
        tmp.write_text(json.dumps(man, indent=0, sort_keys=True))
        os.replace(tmp, d / MANIFEST)
        client.upload_file(str(d / MANIFEST), bucket, str((d / MANIFEST).relative_to(root)))
    return n, b


def run_upload(root: Path, env_path: str, layers=DEFAULT_LAYERS, prune_days: int | None = None, prune_layers=("feeds",),
               dry: bool = False) -> dict:
    client, bucket = s3_client(env_path)
    t0 = time.perf_counter()
    stats = {"partitions": 0, "files": 0, "bytes": 0, "pruned": 0, "errors": 0}
    for d in hour_dirs(root, layers):
        if not is_closed(d):
            continue
        try:
            n, b = upload_partition(client, bucket, root, d, dry)
        except Exception:
            stats["errors"] += 1
            log.exception("upload of %s failed", d)
            continue
        stats["partitions"] += 1
        stats["files"] += n
        stats["bytes"] += b
        if n:
            log.info("uploaded %s: %d files, %.1f MB", d.relative_to(root), n, b / 1e6)
    if prune_days is not None and not dry:
        stats["pruned"] = prune(root, prune_days, prune_layers)
    stats["seconds"] = round(time.perf_counter() - t0, 1)
    log.info("upload done: %s", stats)
    return stats


def prune(root: Path, keep_days: int, layers=("feeds",)) -> int:
    """Delete local partitions older than `keep_days` whose every file is in the manifest.
    Why only verified ones: the manifest is written after the bucket confirmed each file."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=keep_days)
    n = 0
    for d in list(hour_dirs(root, layers)):
        end = partition_end(d)
        if end is None or end > cutoff:
            continue
        man = load_manifest(d)
        files = [p for p in d.iterdir() if p.is_file() and not p.name.startswith(".")]
        if files and all(man.get(p.name, {}).get("size") == p.stat().st_size for p in files):
            shutil.rmtree(d)
            n += 1
            parent = d.parent
            if parent.name.startswith("dt=") and not any(parent.iterdir()):
                parent.rmdir()
    if n:
        log.info("pruned %d uploaded partitions older than %d days", n, keep_days)
    return n


def run_fetch(root: Path, env_path: str, prefixes: list[str], dry: bool = False) -> dict:
    """Download every object under the prefixes that is missing locally (or differs in size)."""
    client, bucket = s3_client(env_path)
    stats = {"files": 0, "bytes": 0}
    pag = client.get_paginator("list_objects_v2")
    for prefix in prefixes:
        for page in pag.paginate(Bucket=bucket, Prefix=prefix):
            for o in page.get("Contents", []):
                key, size = o["Key"], o["Size"]
                dst = root / key
                if dst.exists() and dst.stat().st_size == size:
                    continue
                if dry:
                    log.info("would fetch %s (%d B)", key, size)
                else:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    tmp = dst.with_name(dst.name + ".part")
                    client.download_file(bucket, key, str(tmp), Config=transfer_config())
                    os.replace(tmp, dst)
                stats["files"] += 1
                stats["bytes"] += size
    log.info("fetch done: %s", stats)
    return stats


def run_push(root: Path, env_path: str, prefixes: list[str], exclude: tuple[str, ...] = (), dry: bool = False) -> dict:
    """Upload every file under root/<prefix> that the bucket lacks or holds at another size.

    Why size and not a manifest: these trees (reports/) are rewritten in place by each refresh, so
    a per-hour manifest would go stale; one listing per prefix and a size compare is enough, and a
    rewritten file whose size did not change is the one case missed (the next run's file differs).
    `exclude`: path fragments to skip (e.g. "/.rsync-partial/").
    """
    client, bucket = s3_client(env_path)
    stats = {"files": 0, "bytes": 0, "skipped": 0}
    for prefix in prefixes:
        base = root / prefix
        if not base.exists():
            continue
        remote = {k: s for k, (s, _) in remote_listing(client, bucket, prefix.rstrip("/") + "/").items()}
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.name.endswith((".part", ".tmp")):
                continue
            key = str(p.relative_to(root))
            if any(x in "/" + key for x in exclude):
                continue
            size = p.stat().st_size
            if remote.get(key) == size:
                stats["skipped"] += 1
                continue
            if dry:
                log.info("would push %s (%d B)", key, size)
            else:
                client.upload_file(str(p), bucket, key, Config=transfer_config())
            stats["files"] += 1
            stats["bytes"] += size
    log.info("push done: %s", stats)
    return stats


def run_evict(root: Path, env_path: str, prefixes: list[str], include: tuple[str, ...] = (), dry: bool = False) -> dict:
    """Delete local files under root/<prefix> that the bucket holds at the same size (D-063).

    The laptop's half of "fetch, use, delete": a file goes only when the bucket answers for it, so
    whatever is missing or different there stays and is counted in `kept`. `include`: only paths
    containing one of these fragments (e.g. "/replay/"). Upload manifests (.uploaded.json) are not
    compared (each machine writes its own); one is removed only with the last data file beside it.
    """
    client, bucket = s3_client(env_path)
    stats = {"deleted": 0, "bytes": 0, "kept": 0, "kept_bytes": 0}
    kept: list[str] = []
    for prefix in prefixes:
        base = root / prefix
        if not base.exists():
            continue
        remote = {k: s for k, (s, _) in remote_listing(client, bucket, prefix.rstrip("/") + "/").items()}
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.name == MANIFEST:
                continue
            key = str(p.relative_to(root))
            if include and not any(x in "/" + key for x in include):
                continue
            size = p.stat().st_size
            if remote.get(key) != size:
                stats["kept"] += 1
                stats["kept_bytes"] += size
                kept.append(key)
                continue
            if not dry:
                p.unlink()
            stats["deleted"] += 1
            stats["bytes"] += size
        if not dry:
            # bottom-up: drop a manifest left alone in its folder, then empty folders
            for d in sorted((x for x in base.rglob("*") if x.is_dir()), key=lambda x: len(x.parts), reverse=True):
                left = list(d.iterdir())
                if len(left) == 1 and left[0].name == MANIFEST:
                    left[0].unlink()
                    left = []
                if not left:
                    d.rmdir()
    for k in kept[:20]:
        log.warning("kept (not in the bucket at this size): %s", k)
    log.info("evict %s: %s", "dry run" if dry else "done", stats)
    return stats

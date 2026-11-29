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
`fetch` (D-072) is the laptop's and the burst server's way back: it lists the prefixes once, skips what
is already here at the listed size, and downloads the rest 64 objects at a time, each one streamed into
a `.part` file, checked against the listing (byte count) and the ETag (MD5, single-part objects) and
renamed into place; the parsed layers are ~2 500 small objects per table per day, so the fetch is
bound by round trips and the pool, not by bytes (research/refresh_fetch.md).
"""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .spec import read_env_file

log = logging.getLogger(__name__)

MANIFEST = ".uploaded.json"
DEFAULT_LAYERS = ("raw", "events", "spot", "reference", "backfill", "feeds")
CLOSE_GRACE_S = 300  # an hour is closed this long after it ended (last flush + rotation)


def s3_client(env_path: str = "~/.config/polymm/s3.env", pool: int = 8):
    """Why `pool`: botocore keeps one connection pool per client; a fetch with N workers needs N connections or the
    workers queue on the pool (urllib3 warns "connection pool is full") and the parallelism is lost."""
    import boto3
    from botocore.config import Config

    env = read_env_file(env_path)
    missing = [k for k in ("S3_ENDPOINT", "S3_REGION", "S3_BUCKET", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY") if k not in env]
    if missing:
        raise SystemExit(f"{env_path}: missing {missing}")
    c = boto3.client("s3", endpoint_url=env["S3_ENDPOINT"], region_name=env["S3_REGION"],
                     aws_access_key_id=env["AWS_ACCESS_KEY_ID"], aws_secret_access_key=env["AWS_SECRET_ACCESS_KEY"],
                     config=Config(retries={"max_attempts": 5, "mode": "standard"}, max_pool_connections=pool))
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


FETCH_WORKERS = 64  # in-flight downloads; the knee of the laptop benchmark of 2026-11-27 (research/refresh_fetch.md §3)
_PART_RE = re.compile(r"\.part(\.[A-Za-z0-9_-]{1,16})?$")  # our .part names and boto3's .part.<random> temp names


def _dedupe_prefixes(prefixes: list[str]) -> list[str]:
    """Drop a prefix that sits under another one given (`events/` and `events/tob/`): it would be listed twice."""
    out: list[str] = []
    for p in sorted(set(prefixes), key=len):
        if not any(p.startswith(q) for q in out):
            out.append(p)
    return out


def list_objects(client, bucket: str, prefixes: list[str]) -> list[tuple[str, int, str]]:
    """(key, size, etag) of every object under the prefixes, each key once. One LIST call per 1000 keys."""
    seen: set[str] = set()
    out: list[tuple[str, int, str]] = []
    pag = client.get_paginator("list_objects_v2")
    for prefix in _dedupe_prefixes(prefixes):
        for page in pag.paginate(Bucket=bucket, Prefix=prefix):
            for o in page.get("Contents", []):
                k = o["Key"]
                if k.endswith("/") or k in seen:
                    continue
                seen.add(k)
                out.append((k, o["Size"], o.get("ETag", "").strip('"')))
    return out


def remove_part_files(root: Path, prefixes: list[str]) -> int:
    """Delete leftovers of interrupted downloads under root/<prefix>: `x.part` (ours) and `x.part.XXXXXXXX` (boto3's).
    Why: a killed run (2026-11-27 morning) leaves them behind; they are never a valid data file and the size
    check below never looks at them, so they would only sit there and grow the disk."""
    n = 0
    for prefix in _dedupe_prefixes(prefixes):
        base = root / prefix
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.is_file() and _PART_RE.search(p.name):
                p.unlink()
                n += 1
    return n


def download_object(client, bucket: str, key: str, size: int, etag: str, dst: Path, attempts: int = 3) -> bool:
    """One object → dst, atomically: streamed into dst.part, checked, then renamed. Returns True if the MD5 was checked.

    Why get_object and not download_file: boto3's transfer manager first HEADs the object (we already know the size
    from the listing) and spawns its own threads; one GET per object is the whole cost, and this is the loop the
    worker pool runs. Why the MD5: a single-part upload's ETag is the MD5 of the content (checked on the bucket,
    2026-11-27: every small file matched), so a bit flip or a truncated body is caught before the rename; a multipart
    ETag (has a '-') cannot be recomputed without the part size, so those objects are checked by size only.
    Why the retries: botocore retries a failed request, not a body that breaks off mid-stream."""
    tmp = dst.with_name(dst.name + ".part")
    for i in range(attempts):
        try:
            r = client.get_object(Bucket=bucket, Key=key)
            h = hashlib.md5() if etag and "-" not in etag and len(etag) == 32 else None
            n = 0
            with open(tmp, "wb") as f:
                for chunk in r["Body"].iter_chunks(1 << 20):
                    f.write(chunk)
                    n += len(chunk)
                    if h is not None:
                        h.update(chunk)
            if n != size:
                raise OSError(f"{key}: body {n} B, listing says {size} B")
            if h is not None and h.hexdigest() != etag:
                raise OSError(f"{key}: md5 {h.hexdigest()} != etag {etag}")
            os.replace(tmp, dst)
            return h is not None
        except Exception:
            tmp.unlink(missing_ok=True)
            if i == attempts - 1:
                raise
            time.sleep(0.5 * 2 ** i)
    return False  # unreachable


def run_fetch(root: Path, env_path: str, prefixes: list[str], dry: bool = False, workers: int = FETCH_WORKERS) -> dict:
    """Download every object under the prefixes that is missing locally or has another size, `workers` at a time.

    Why a worker pool: a fetch is one HTTPS round trip per object, ~200 ms from the laptop and ~150 ms even from the
    bucket's own datacenter, while the parsed layers are ~2 500 objects of 6-9 KB per table per day; serial, the
    morning run of 2026-11-27 moved 4.8 objects/s whatever their size, so the time is set by the object count and
    many requests in flight cut it by about the number of workers (research/refresh_fetch.md has the measurements).
    Why skip by size and not by hash: the partitions in the bucket are written once (an hour is uploaded after it
    closed, D-042) and reports/ files are pushed by size as well (run_push), so an equal size means the same object;
    hashing 30 GB of local files every run would cost more than the fetch. A wrong size is a truncated file and is
    fetched again. Why one listing per prefix up front: the skip decision is a local stat, so listing everything
    first costs ~1 s per 1 000 objects and lets the pool start at full width.
    """
    client, bucket = s3_client(env_path, pool=max(8, workers))
    t0 = time.perf_counter()
    objs = list_objects(client, bucket, prefixes)
    t_list = time.perf_counter() - t0
    todo = []
    stats = {"listed": len(objs), "files": 0, "bytes": 0, "skipped": 0, "skipped_bytes": 0, "md5_checked": 0, "parts_removed": 0,
             "failed": 0, "workers": workers}
    for key, size, etag in objs:
        dst = root / key
        if dst.exists() and dst.stat().st_size == size:
            stats["skipped"] += 1
            stats["skipped_bytes"] += size
            continue
        todo.append((key, size, etag, dst))
    if dry:
        for key, size, _, _ in todo:
            log.info("would fetch %s (%d B)", key, size)
        stats["files"] = len(todo)
        stats["bytes"] = sum(s for _, s, _, _ in todo)
        log.info("fetch dry run: %s", stats)
        return stats
    stats["parts_removed"] = remove_part_files(root, prefixes)
    for d in {dst.parent for _, _, _, dst in todo}:
        d.mkdir(parents=True, exist_ok=True)
    log.info("fetch: %d objects listed in %.1f s, %d to download (%.1f MB), %d workers", len(objs), t_list, len(todo),
             sum(s for _, s, _, _ in todo) / 1e6, workers)
    failures: list[str] = []
    t1 = time.perf_counter()
    last_log = t1
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(download_object, client, bucket, key, size, etag, dst): (key, size) for key, size, etag, dst in todo}
        for fut in as_completed(futs):
            key, size = futs[fut]
            try:
                if fut.result():
                    stats["md5_checked"] += 1
                stats["files"] += 1
                stats["bytes"] += size
            except Exception as e:  # keep going: one bad object must not stop the other 300 000
                stats["failed"] += 1
                failures.append(key)
                log.error("fetch %s failed: %r", key, e)
            now = time.perf_counter()
            if now - last_log >= 30:
                el = now - t1
                log.info("fetch: %d/%d files, %.1f MB, %.1f files/s, %.2f MB/s", stats["files"], len(todo), stats["bytes"] / 1e6,
                         stats["files"] / el, stats["bytes"] / 1e6 / el)
                last_log = now
    el = time.perf_counter() - t1
    stats["seconds"] = round(time.perf_counter() - t0, 1)
    stats["files_per_s"] = round(stats["files"] / el, 1) if el > 0 else None
    stats["mb_per_s"] = round(stats["bytes"] / 1e6 / el, 2) if el > 0 else None
    log.info("fetch done: %s", stats)
    if failures:
        raise RuntimeError(f"fetch: {len(failures)} objects failed (first: {failures[:5]})")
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

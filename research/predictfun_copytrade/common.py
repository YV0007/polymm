"""Shared helpers: config, a paced read-only HTTP client, wei/price parsing.

Read-only by construction: the client only exposes GET.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))
RAW = DATA / "raw"
REPORTS = Path(os.environ.get("REPORTS_DIR", ROOT / "reports"))

WEI = 10**18
# Non-trading routes: 240/min on legacy keys, 250/min on console keys.
# Stay under the lower one with headroom.
MAX_RPM = int(os.environ.get("MAX_RPM", "220"))


def load_env(path: Path = ROOT / ".env") -> None:
    """Minimal .env loader (no python-dotenv dependency). Never prints values."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def config() -> tuple[str, str, str]:
    load_env()
    key = os.environ.get("PREDICT_API_KEY", "")
    target = os.environ.get("TARGET_ADDRESS", "").strip()
    base = os.environ.get("PREDICT_BASE_URL", "https://api.predict.fun/v1").rstrip("/")
    if "testnet" not in base and (not key or key.startswith("<")):
        sys.exit("PREDICT_API_KEY missing in .env (mainnet needs a key).")
    if not target:
        sys.exit("TARGET_ADDRESS missing in .env")
    return base, key, target


class Client:
    """GET-only client paced under MAX_RPM, honouring RateLimit-* headers."""

    def __init__(self, base: str, key: str):
        self.base = base
        self.s = requests.Session()
        if key and not key.startswith("<") and "testnet" not in base:
            self.s.headers["x-api-key"] = key
        self.s.headers["Accept"] = "application/json"
        self.min_gap = 60.0 / MAX_RPM
        self._last = 0.0
        self.calls = 0

    def get(self, path: str, params: dict | None = None, attempts: int = 6) -> dict:
        url = f"{self.base}{path}"
        net_fail = 0
        attempt = 0
        while attempt < attempts:
            attempt += 1
            wait = self._last + self.min_gap - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                r = self.s.get(url, params=params, timeout=30)
            except requests.RequestException as e:
                # network / DNS blips: keep trying for ~30 min without using up HTTP attempts
                net_fail += 1
                attempt -= 1
                if net_fail > 40:
                    raise
                print(f"  network error ({type(e).__name__}), retry {net_fail}/40", flush=True)
                time.sleep(min(60, 2**net_fail))
                continue
            self.calls += 1
            rem = r.headers.get("RateLimit-Remaining")
            if rem is not None and rem.isdigit() and int(rem) <= 3:
                time.sleep(int(r.headers.get("RateLimit-Reset", "5") or 5) + random.random())
            if r.status_code == 429:
                time.sleep(int(r.headers.get("RateLimit-Reset", "5") or 5) + 1 + random.random())
                continue
            if r.status_code >= 500 and attempt < attempts:
                time.sleep(2**attempt)
                continue
            if r.status_code != 200:
                # never echo headers (they carry the key)
                raise RuntimeError(f"GET {path} -> {r.status_code}: {r.text[:300]}")
            return r.json()
        raise RuntimeError(f"GET {path} failed after {attempts} attempts")


def wei(x) -> float:
    return int(x) / WEI if x not in (None, "") else float("nan")


def match_key(m: dict) -> str:
    """Stable id for a match event (a transaction can hold several)."""
    makers = ",".join(sorted(x["hash"] for x in m.get("makers", [])))
    return f'{m["transactionHash"]}|{m["taker"]["hash"]}|{makers}'


def read_jsonl(path: Path):
    if not path.exists():
        return
    with path.open() as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def save_json(path: Path, obj) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj))
    tmp.replace(path)

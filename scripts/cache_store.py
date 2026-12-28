"""Lightweight stdlib gzip-JSON disk cache for incremental historical lookbacks.

Stored under `.cache/` (gitignored locally; persisted via `actions/cache` in GitHub Actions)
so daily runs stay fast without committing large historical archives to git.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = REPO_ROOT / ".cache"


def _atomic_write_gz(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with NamedTemporaryFile("wb", dir=path.parent, delete=False, suffix=".tmp") as tmp:
        with gzip.GzipFile(fileobj=tmp, mode="wb", compresslevel=5) as gz:
            gz.write(raw)
        tmp_path = Path(tmp.name)
    tmp_path.replace(path)


def _read_gz(path: Path) -> object | None:
    if not path.exists():
        return None
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError, EOFError):
        return None


# ── Per-day A-share OHLCV cache (.cache/daily/YYYYMMDD.json.gz) ───────────────

def load_daily_day(day: str, cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, list[float]] | None:
    """Return {ts_code: [open, high, low, close, pre_close, pct_chg, amount]} or None."""
    data = _read_gz(cache_dir / "daily" / f"{day}.json.gz")
    return data if isinstance(data, dict) else None


def save_daily_day(day: str, records: dict[str, list[float]], cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    _atomic_write_gz(cache_dir / "daily" / f"{day}.json.gz", records)


def prune_daily_days(keep_days: set[str], cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    folder = cache_dir / "daily"
    if not folder.exists():
        return
    for p in folder.glob("*.json.gz"):
        day = p.name.removesuffix(".json.gz")
        if day not in keep_days:
            try:
                p.unlink()
            except OSError:
                pass


# ── Per-day margin_detail cache (.cache/margin_detail/YYYYMMDD.json.gz) ───────

def load_margin_detail_day(day: str, cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, list[float | None]] | None:
    """Return {ts_code: [rzye, rzmre, rzche, rqye, rqyl, rqchl, rqmcl, rzrqye]} or None."""
    data = _read_gz(cache_dir / "margin_detail" / f"{day}.json.gz")
    return data if isinstance(data, dict) else None


def save_margin_detail_day(
    day: str,
    records: dict[str, list[float | None]],
    cache_dir: Path = DEFAULT_CACHE_DIR,
) -> None:
    _atomic_write_gz(cache_dir / "margin_detail" / f"{day}.json.gz", records)


def prune_margin_detail_days(keep_days: set[str], cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    folder = cache_dir / "margin_detail"
    if not folder.exists():
        return
    for p in folder.glob("*.json.gz"):
        day = p.name.removesuffix(".json.gz")
        if day not in keep_days:
            try:
                p.unlink()
            except OSError:
                pass


# ── Shenwan 10-year PE/PB cache (.cache/sw_daily_10y.json.gz) ─────────────────

def load_sw_history(cache_dir: Path = DEFAULT_CACHE_DIR) -> dict:
    data = _read_gz(cache_dir / "sw_daily_10y.json.gz")
    if isinstance(data, dict) and isinstance(data.get("series"), dict):
        return data
    return {"max_date": "", "series": {}}


def save_sw_history(payload: dict, cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    _atomic_write_gz(cache_dir / "sw_daily_10y.json.gz", payload)


# ── Complete, paginated VIP quarterly responses

def load_vip_quarter(dataset: str, period: str, cache_dir: Path = DEFAULT_CACHE_DIR) -> list[dict] | None:
    data = _read_gz(cache_dir / "vip_paginated" / f"{dataset}_{period}.json.gz")
    return data if isinstance(data, list) else None


def save_vip_quarter(dataset: str, period: str, rows: list[dict], cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    _atomic_write_gz(cache_dir / "vip_paginated" / f"{dataset}_{period}.json.gz", rows)


# ── Per-day Eastmoney dc_daily cache (.cache/dc_daily/YYYYMMDD.json.gz) ───────

def load_dc_daily_day(day: str, cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, list[float]] | None:
    """Return {ts_code: [close, pct_change, amount, turnover_rate]} or None."""
    data = _read_gz(cache_dir / "dc_daily" / f"{day}.json.gz")
    return data if isinstance(data, dict) else None


def save_dc_daily_day(day: str, records: dict[str, list[float]], cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    _atomic_write_gz(cache_dir / "dc_daily" / f"{day}.json.gz", records)


def prune_dc_daily_days(keep_days: set[str], cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    folder = cache_dir / "dc_daily"
    if not folder.exists():
        return
    for p in folder.glob("*.json.gz"):
        day = p.name.removesuffix(".json.gz")
        if day not in keep_days:
            try:
                p.unlink()
            except OSError:
                pass


# ── Latest Eastmoney dc_member cache (.cache/dc_member/YYYYMMDD.json.gz) ──────

def load_dc_member_day(day: str, cache_dir: Path = DEFAULT_CACHE_DIR) -> dict | None:
    """Return {'members': {board_code: [con_code, ...]}, 'names': {con_code: name}} or None."""
    data = _read_gz(cache_dir / "dc_member" / f"{day}.json.gz")
    if not isinstance(data, dict):
        return None
    if "members" in data and isinstance(data["members"], dict):
        return {
            "members": data["members"],
            "names": data.get("names") if isinstance(data.get("names"), dict) else {},
        }
    # Graceful fallback for legacy flat {board_code: [codes]} schema
    return {"members": data, "names": {}}


def load_latest_dc_member(cache_dir: Path = DEFAULT_CACHE_DIR) -> dict | None:
    """Return the most recent cached dc_member payload across any trading day, or None."""
    folder = cache_dir / "dc_member"
    if not folder.exists():
        return None
    files = sorted(folder.glob("*.json.gz"))
    for p in reversed(files):
        day = p.name.removesuffix(".json.gz")
        loaded = load_dc_member_day(day, cache_dir=cache_dir)
        if loaded and loaded.get("members"):
            return loaded
    return None


def save_dc_member_day(
    day: str,
    board_members: dict[str, list[str]],
    stock_names: dict[str, str] | None = None,
    cache_dir: Path = DEFAULT_CACHE_DIR,
) -> None:
    payload = {
        "members": {str(k): list(v) for k, v in board_members.items()},
        "names": {str(k): str(v) for k, v in (stock_names or {}).items() if v},
    }
    _atomic_write_gz(cache_dir / "dc_member" / f"{day}.json.gz", payload)


def prune_dc_member_days(keep_days: set[str], cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    folder = cache_dir / "dc_member"
    if not folder.exists():
        return
    for p in folder.glob("*.json.gz"):
        day = p.name.removesuffix(".json.gz")
        if day not in keep_days:
            try:
                p.unlink()
            except OSError:
                pass


# ── Per-day Eastmoney dc_concept cache (.cache/dc_concept/YYYYMMDD.json.gz) ───

def load_dc_concept_day(day: str, cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, dict] | None:
    """Return {theme_code: {...}} for a completed historical trading day, or None."""
    data = _read_gz(cache_dir / "dc_concept" / f"{day}.json.gz")
    return data if isinstance(data, dict) else None


def save_dc_concept_day(day: str, themes: dict[str, dict], cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    _atomic_write_gz(cache_dir / "dc_concept" / f"{day}.json.gz", themes)


def prune_dc_concept_days(keep_days: set[str], cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    folder = cache_dir / "dc_concept"
    if not folder.exists():
        return
    for p in folder.glob("*.json.gz"):
        day = p.name.removesuffix(".json.gz")
        if day not in keep_days:
            try:
                p.unlink()
            except OSError:
                pass

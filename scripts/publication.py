"""Build a matching JSON, offline fallback and Excel release before exposing its manifest."""
import base64
import gzip
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

try:
    from scripts import export_excel
except ImportError:
    import export_excel


def calendar_window(rows, reference):
    start = (reference - timedelta(days=45)).strftime("%Y%m%d")
    by_day = {str(r["cal_date"]): str(r["is_open"]) for r in rows if str(r["cal_date"]) >= start}
    if not by_day:
        raise ValueError("交易日历为空")
    def iso(d):
        return f"{d[:4]}-{d[4:6]}-{d[6:]}"
    days = sorted(by_day)
    # A missing calendar row is unknown, not a holiday.
    first = date.fromisoformat(iso(days[0]))
    for i, day in enumerate(days):
        if iso(day) != (first + timedelta(days=i)).isoformat() or by_day[day] not in {"0", "1"}:
            raise ValueError(f"交易日历不连续或状态不明：{day}")
    return {"from": iso(days[0]), "through": iso(days[-1]),
            "open_days": [iso(d) for d in days if by_day[d] == "1"]}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def complete(folder, snapshot):
    try:
        m = json.loads((folder / "latest.json").read_text(encoding="utf8"))
        return (m["trade_date"] == snapshot["trade_date"] and m["generated_at"] == snapshot["generated_at"]
                and digest(folder / "snapshot.json") == m["snapshot_sha256"]
                and digest(folder / "daily_report.xlsx") == m["excel_sha256"]
                and (folder / "offline.js").is_file())
    except (OSError, KeyError, ValueError):
        return False


def publish(snapshot, folder, *, staged_archive, archive_destination):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder, prefix=".release-") as tmp:
        staging = Path(tmp)
        payload = (json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()
        (staging / "snapshot.json").write_bytes(payload)
        book = staging / "daily_report.xlsx"
        export_excel.export_combined_workbook(snapshot, book)
        manifest = {"trade_date": snapshot["trade_date"], "generated_at": snapshot["generated_at"],
                    "schema_version": snapshot["schema_version"], "snapshot_sha256": hashlib.sha256(payload).hexdigest(),
                    "excel_sha256": digest(book)}
        (staging / "latest.json").write_text(json.dumps(manifest), encoding="utf8")
        packed = base64.b64encode(gzip.compress(payload, compresslevel=6, mtime=0)).decode()
        bundle = json.dumps({"manifest": manifest, "gzip": packed}, separators=(",", ":"))
        (staging / "offline.js").write_text("window.sectorOffline=" + bundle + ";\n", encoding="ascii")
        for name in ("daily_report.xlsx", "snapshot.json", "offline.js"):
            (staging / name).replace(folder / name)
        staged_archive.replace(archive_destination)
        (staging / "latest.json").replace(folder / "latest.json")

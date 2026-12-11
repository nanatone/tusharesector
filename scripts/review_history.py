"""Small, auditable candidate-watch archive and T+1/T+3 follow-up builder."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

ARCHIVE_SCHEMA = 1
RULE_VERSION = "candidate-watch-v1"
WATCH_TIERS = ("A-重点观察", "B-候选", "C-跟踪")
LEGACY_SAFE_TIERS = ("A-重点观察", "B-候选")


def _day(value: object) -> str:
    return str(value or "").replace("-", "")


def _iso(value: str) -> str:
    return f"{value[:4]}-{value[4:6]}-{value[6:]}" if len(value) == 8 else value


def load_archive(cache_dir: Path) -> dict:
    path = Path(cache_dir) / "review_history.json.gz"
    if not path.exists():
        return {"schema_version": ARCHIVE_SCHEMA, "rule_version": RULE_VERSION, "dates": {}}
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, EOFError, json.JSONDecodeError) as error:
        raise ValueError(f"复盘历史文件损坏，已停止更新以保留原文件：{path}") from error
    if payload.get("schema_version") != ARCHIVE_SCHEMA or not isinstance(payload.get("dates"), dict):
        raise ValueError(f"复盘历史版本不兼容，已停止更新以保留原文件：{path}")
    return payload


def _save_archive(cache_dir: Path, payload: dict) -> None:
    path = Path(cache_dir) / "review_history.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with NamedTemporaryFile("wb", dir=path.parent, delete=False, suffix=".tmp") as temp:
        with gzip.GzipFile(fileobj=temp, mode="wb", compresslevel=6) as archive:
            archive.write(raw)
        pending = Path(temp.name)
    try:
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def _candidate_row(row: dict, signal_close: float | None) -> dict:
    return {
        "ts_code": str(row.get("ts_code") or ""), "name": str(row.get("name") or ""),
        "industry": str(row.get("industry") or ""), "tier": str(row.get("tier") or ""),
        "score": row.get("score"), "sources": str(row.get("sources") or ""),
        "themes": list(row.get("themes") or []),
        "exec_action": str(row.get("exec_action") or row.get("native_action") or ""),
        "risk_flags": str(row.get("risk_flags") or ""), "signal_close": signal_close,
    }


def _record_from_snapshot(snapshot: dict, daily: dict[str, dict[str, list]], *, force_legacy_ab: bool = False) -> dict:
    day = _day(snapshot.get("trade_date"))
    items = list((snapshot.get("candidates") or {}).get("items") or [])
    summary = (snapshot.get("candidates") or {}).get("summary") or {}
    total = summary.get("total")
    complete = isinstance(total, int) and total == len(items)
    tiers, scope = list(WATCH_TIERS), "A/B/C观察档"
    if force_legacy_ab and not complete:
        tier_counts = summary.get("tier_counts")
        expected = sum(int(tier_counts.get(t, 0) or 0) for t in LEGACY_SAFE_TIERS) if isinstance(tier_counts, dict) else -1
        actual = sum(str(row.get("tier") or "") in LEGACY_SAFE_TIERS for row in items)
        complete = expected == actual
        tiers, scope = list(LEGACY_SAFE_TIERS), "旧版A/B观察档"
    quotes, candidates = daily.get(day, {}), {}
    for row in items:
        code = str(row.get("ts_code") or "")
        if not code:
            continue
        quote = quotes.get(code)
        close = float(quote[3]) if quote and len(quote) > 3 and quote[3] is not None else None
        candidates[code] = _candidate_row(row, close)
    control = snapshot.get("control") or {}
    return {"date": day, "complete": complete, "scope_tiers": tiers, "scope_label": scope,
            "rule_version": RULE_VERSION, "regime": control.get("regime"),
            "regime_label": control.get("regime_label"), "entry_allowed": bool(control.get("entry_allowed")),
            "pool_total": total, "candidates": candidates}


def _watched(record: dict | None, tiers: set[str] | None = None) -> dict[str, dict]:
    if not record:
        return {}
    allowed = tiers or set(record.get("scope_tiers") or WATCH_TIERS)
    return {code: row for code, row in (record.get("candidates") or {}).items() if row.get("tier") in allowed}


def _previous_trade_day(day: str, trade_days: list[str]) -> str:
    days = sorted({_day(value) for value in trade_days if _day(value) <= day})
    try:
        idx = days.index(day)
    except ValueError:
        return ""
    return days[idx - 1] if idx > 0 else ""


def _streak(code: str, day: str, archive: dict, trade_days: list[str], tiers: set[str]) -> int:
    count = 0
    for value in sorted({_day(v) for v in trade_days if _day(v) <= day}, reverse=True):
        record = archive["dates"].get(value)
        if not record or not record.get("complete") or code not in _watched(record, tiers):
            break
        count += 1
    return count


def _followup(row: dict, signal_day: str, trade_days: list[str], daily: dict[str, dict[str, list]]) -> dict:
    calendar = sorted({_day(value) for value in trade_days})
    try:
        pos = calendar.index(signal_day)
    except ValueError:
        pos = -1
    code, output = row["ts_code"], dict(row)
    output["signal_date"] = _iso(signal_day)
    output["return_note"] = "按每日涨跌幅链式累计（信号日收盘后观察）"
    for horizon in (1, 3):
        date_key, return_key, status_key = f"t{horizon}_date", f"t{horizon}_return_pct", f"t{horizon}_status"
        if pos < 0 or pos + horizon >= len(calendar):
            output.update({date_key: None, return_key: None, status_key: "未到期"})
            continue
        target, factor, valid, adjusted = calendar[pos + horizon], 1.0, True, False
        output[date_key] = _iso(target)
        prior_close = row.get("signal_close")
        for value in calendar[pos + 1: pos + horizon + 1]:
            quote = daily.get(value, {}).get(code)
            if not quote or len(quote) < 6 or quote[5] is None:
                valid = False
                break
            pre_close = float(quote[4]) if quote[4] is not None else None
            if prior_close and pre_close and abs(pre_close / prior_close - 1.0) > 0.01:
                adjusted = True
            factor *= 1.0 + float(quote[5]) / 100.0
            prior_close = float(quote[3]) if quote[3] is not None else prior_close
        if valid:
            output.update({return_key: round((factor - 1.0) * 100.0, 2), status_key: "已观察"})
        else:
            output.update({return_key: None, status_key: "停牌或缺行情"})
        if adjusted:
            output["return_note"] = "检测到除权或基准价跳变，按每日涨跌幅链式累计"
    return output


def update_review_history(snapshot: dict, trade_days: list[str],
                          daily_ohlc_by_day: dict[str, dict[str, list]], *,
                          cache_dir: Path, previous_snapshot: dict | None = None,
                          recent_days: int = 20) -> dict:
    """Archive one signal date and build a compact web/Excel review payload."""
    archive, day = load_archive(cache_dir), _day(snapshot.get("trade_date"))
    prev_day = _previous_trade_day(day, trade_days)
    if prev_day and prev_day not in archive["dates"] and previous_snapshot and _day(previous_snapshot.get("trade_date")) == prev_day:
        archive["dates"][prev_day] = _record_from_snapshot(previous_snapshot, daily_ohlc_by_day, force_legacy_ab=True)

    record = _record_from_snapshot(snapshot, daily_ohlc_by_day)
    archive["dates"][day] = record
    previous = archive["dates"].get(prev_day)
    compare_status, comparison_tiers = "first", set(record["scope_tiers"])
    if not record["complete"]:
        compare_status = "incomplete_current"
    elif prev_day and previous is None:
        compare_status = "gap"
    elif previous and not previous.get("complete"):
        compare_status = "incomplete_previous"
    elif previous:
        compare_status = "ok"
        comparison_tiers &= set(previous.get("scope_tiers") or WATCH_TIERS)

    current_all, current, prior = _watched(record), _watched(record, comparison_tiers), _watched(previous, comparison_tiers)
    new_codes = set(current) - set(prior) if compare_status == "ok" else set()
    continued_codes = set(current) & set(prior) if compare_status == "ok" else set()
    exited_codes = set(prior) - set(current) if compare_status == "ok" else set()
    summary = {"watched": len(current_all),
               "new": len(new_codes) if compare_status == "ok" else None,
               "continued": len(continued_codes) if compare_status == "ok" else None,
               "exited": len(exited_codes) if compare_status == "ok" else None}

    current_rows = []
    for code, row in sorted(current_all.items(), key=lambda item: (item[1].get("tier", ""), -(item[1].get("score") or 0), item[0])):
        out = dict(row)
        if compare_status != "ok" or code not in current:
            out.update({"change_state": "无可比", "streak_days": None})
        elif code in continued_codes:
            out.update({"change_state": "连续", "streak_days": _streak(code, day, archive, trade_days, comparison_tiers)})
        else:
            out.update({"change_state": "新增", "streak_days": 1})
        current_rows.append(out)
    exited = [{**prior[code], "change_state": "退出", "streak_days": None, "exit_date": _iso(day)}
              for code in sorted(exited_codes)]

    record.update({"review_summary": summary, "compare_status": compare_status})
    archive["dates"] = {key: archive["dates"][key] for key in sorted(archive["dates"])}
    _save_archive(cache_dir, archive)

    available_days = sorted(key for key in archive["dates"] if key <= day)
    followups = []
    for signal_day in available_days[-max(recent_days, 4):]:
        signal_record = archive["dates"][signal_day]
        if signal_record.get("complete"):
            followups.extend(_followup(row, signal_day, trade_days, daily_ohlc_by_day)
                             for row in _watched(signal_record).values())
    followups.sort(key=lambda row: (row["signal_date"], row.get("tier", ""), -(row.get("score") or 0), row["ts_code"]), reverse=True)

    short_history = []
    for history_day in available_days[-recent_days:]:
        history, hs = archive["dates"][history_day], archive["dates"][history_day].get("review_summary") or {}
        short_history.append({"date": _iso(history_day), "regime_label": history.get("regime_label"),
                              "entry_allowed": history.get("entry_allowed"), "pool_total": history.get("pool_total"),
                              "watched": hs.get("watched", len(_watched(history))), "new": hs.get("new"),
                              "continued": hs.get("continued"), "exited": hs.get("exited"),
                              "compare_status": history.get("compare_status", "archived"),
                              "scope_label": history.get("scope_label"), "rule_version": history.get("rule_version")})
    return {"schema_version": ARCHIVE_SCHEMA, "rule_version": RULE_VERSION, "trade_date": _iso(day),
            "previous_trade_date": _iso(prev_day) if prev_day else None, "compare_status": compare_status,
            "comparison_scope": previous.get("scope_label") if previous and compare_status == "ok" else record["scope_label"],
            "archive_complete": record["complete"], "summary": summary, "current_watchlist": current_rows,
            "exited": exited, "recent_followups": followups, "short_history": short_history}

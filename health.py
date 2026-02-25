"""Source health tracking: consecutive error/empty counts, alerts."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from fetchers.common import utc_now_iso

log = logging.getLogger(__name__)


def load_health(path: str | Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_health(path: str | Path, health: dict):
    """Atomic write health file (tmp + rename)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(health, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def record_success(health: dict, sid: str, name: str, count: int) -> None:
    h = health.setdefault(sid, _empty_entry(name))
    h["consecutive_errors"] = 0
    h["consecutive_empty"] = 0
    h["last_ok"] = utc_now_iso()
    h["last_count"] = count


def record_empty(health: dict, sid: str, name: str) -> dict | None:
    """Record an empty fetch. Returns alert dict if threshold reached."""
    h = health.setdefault(sid, _empty_entry(name))
    h["consecutive_empty"] = h.get("consecutive_empty", 0) + 1
    h["consecutive_errors"] = 0
    if h["consecutive_empty"] >= 3:
        return {"source": sid, "name": name, "type": "empty",
                "count": h["consecutive_empty"],
                "msg": f"[{sid}] 连续 {h['consecutive_empty']} 次返回 0 条"}
    return None


def record_error(health: dict, sid: str, name: str, err: Exception) -> dict | None:
    """Record a fetch error. Returns alert dict if threshold reached."""
    h = health.setdefault(sid, _empty_entry(name))
    h["consecutive_errors"] = h.get("consecutive_errors", 0) + 1
    h["consecutive_empty"] = 0
    h["last_error"] = str(err)[:200]
    h["last_error_at"] = utc_now_iso()
    if h["consecutive_errors"] >= 3:
        return {"source": sid, "name": name, "type": "error",
                "count": h["consecutive_errors"],
                "msg": f"[{sid}] 连续 {h['consecutive_errors']} 次出错: {str(err)[:100]}"}
    return None


def _empty_entry(name: str) -> dict:
    return {"name": name, "consecutive_errors": 0,
            "consecutive_empty": 0, "last_ok": None, "last_error": None}

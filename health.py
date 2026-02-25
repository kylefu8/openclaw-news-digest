"""Source health tracking: consecutive error/empty counts, alerts, circuit breaker."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from fetchers.common import utc_now_iso

log = logging.getLogger(__name__)

# Circuit breaker defaults
CB_THRESHOLD = 5  # consecutive failures before tripping
CB_COOLDOWN_S = 3600  # 1 hour cooldown


def load_health(path: str | Path) -> dict:  # type: ignore[type-arg]
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))  # type: ignore[no-any-return]
    except Exception:
        return {}


def save_health(path: str | Path, health: dict):
    """Atomic write health file (tmp + rename)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(health, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def is_circuit_open(health: dict, sid: str, threshold: int = CB_THRESHOLD, cooldown: float = CB_COOLDOWN_S) -> bool:
    """Check if a source's circuit breaker is open (should skip).

    Returns True if consecutive failures >= threshold AND cooldown hasn't elapsed.
    """
    h = health.get(sid)
    if not h:
        return False
    failures = h.get("consecutive_errors", 0) + h.get("consecutive_empty", 0)
    if failures < threshold:
        return False
    # Check cooldown: use last_error_at or last_ok as reference
    tripped_at = h.get("circuit_tripped_at")
    if not tripped_at:
        return False
    elapsed = time.time() - tripped_at
    if elapsed >= cooldown:
        log.info(f"[{sid}] circuit breaker cooldown elapsed ({elapsed:.0f}s), retrying")
        return False
    log.info(f"[{sid}] circuit breaker OPEN ({failures} failures, {cooldown - elapsed:.0f}s remaining)")
    return True


def _maybe_trip(h: dict, sid: str, threshold: int = CB_THRESHOLD) -> None:
    """Trip the circuit breaker if failure threshold reached."""
    failures = h.get("consecutive_errors", 0) + h.get("consecutive_empty", 0)
    if failures >= threshold and not h.get("circuit_tripped_at"):
        h["circuit_tripped_at"] = time.time()
        log.warning(f"[{sid}] circuit breaker TRIPPED after {failures} consecutive failures")


def record_success(health: dict, sid: str, name: str, count: int) -> None:
    h = health.setdefault(sid, _empty_entry(name))
    h["consecutive_errors"] = 0
    h["consecutive_empty"] = 0
    h["circuit_tripped_at"] = None  # reset circuit breaker
    h["last_ok"] = utc_now_iso()
    h["last_count"] = count


def record_empty(health: dict, sid: str, name: str) -> dict | None:
    """Record an empty fetch. Returns alert dict if threshold reached."""
    h = health.setdefault(sid, _empty_entry(name))
    h["consecutive_empty"] = h.get("consecutive_empty", 0) + 1
    h["consecutive_errors"] = 0
    _maybe_trip(h, sid)
    if h["consecutive_empty"] >= 3:
        return {
            "source": sid,
            "name": name,
            "type": "empty",
            "count": h["consecutive_empty"],
            "msg": f"[{sid}] 连续 {h['consecutive_empty']} 次返回 0 条",
        }
    return None


def record_error(health: dict, sid: str, name: str, err: Exception) -> dict | None:
    """Record a fetch error. Returns alert dict if threshold reached."""
    h = health.setdefault(sid, _empty_entry(name))
    h["consecutive_errors"] = h.get("consecutive_errors", 0) + 1
    h["consecutive_empty"] = 0
    h["last_error"] = str(err)[:200]
    h["last_error_at"] = utc_now_iso()
    _maybe_trip(h, sid)
    if h["consecutive_errors"] >= 3:
        return {
            "source": sid,
            "name": name,
            "type": "error",
            "count": h["consecutive_errors"],
            "msg": f"[{sid}] 连续 {h['consecutive_errors']} 次出错: {str(err)[:100]}",
        }
    return None


def _empty_entry(name: str) -> dict:
    return {
        "name": name,
        "consecutive_errors": 0,
        "consecutive_empty": 0,
        "last_ok": None,
        "last_error": None,
        "circuit_tripped_at": None,
    }

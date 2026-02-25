"""State management: track pushed items with TTL-based auto-cleanup."""
from __future__ import annotations

import json
import time
from pathlib import Path


class PushState:
    """Tracks which items have been pushed, with automatic TTL expiry.

    Storage format:
    {
        "version": 2,
        "items": {
            "<item_id>": {"url": "...", "title": "...", "pushed_at": 1234567890.0, "event_key": "..."},
            ...
        }
    }
    """

    def __init__(self, path: str | Path, ttl_days: int = 7):
        self.path = Path(path)
        self.ttl_seconds = ttl_days * 86400
        self._data: dict[str, dict] = {}
        self._event_index: set[str] = set()  # O(1) event_key lookup
        self._load()

    def _load(self):
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if raw.get("version") == 2:
                    self._data = raw.get("items", {})
                elif isinstance(raw, dict):
                    # Migrate from v1 (flat url set or old format)
                    self._data = {}
                    for k, v in raw.items():
                        if k in ("version", "items"):
                            continue
                        self._data[k] = {"url": k, "pushed_at": time.time()}
            except Exception:
                self._data = {}
        self._cleanup()
        self._rebuild_event_index()

    def _rebuild_event_index(self):
        self._event_index = {v["event_key"] for v in self._data.values() if v.get("event_key")}

    def _cleanup(self):
        """Remove entries older than TTL."""
        cutoff = time.time() - self.ttl_seconds
        before = len(self._data)
        self._data = {
            k: v for k, v in self._data.items()
            if v.get("pushed_at", 0) > cutoff
        }
        removed = before - len(self._data)
        if removed > 0:
            self._save()
        return removed

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        out = {"version": 2, "items": self._data}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)  # atomic on POSIX

    def is_seen(self, item_id: str) -> bool:
        return item_id in self._data

    def is_event_seen(self, event_key: str) -> bool:
        """Check if an event (by L3 cluster key) was already pushed. O(1)."""
        if not event_key:
            return False
        return event_key in self._event_index

    def mark_pushed(self, item_id: str, url: str = "", title: str = "", event_key: str = ""):
        self._data[item_id] = {
            "url": url,
            "title": title[:80],
            "pushed_at": time.time(),
            "event_key": event_key,
        }
        if event_key:
            self._event_index.add(event_key)
        self._save()

    def mark_batch(self, items: list[dict]):
        """Mark multiple items as pushed. Each dict: {item_id, url, title, event_key}."""
        now = time.time()
        for it in items:
            self._data[it["item_id"]] = {
                "url": it.get("url", ""),
                "title": it.get("title", "")[:80],
                "pushed_at": now,
                "event_key": it.get("event_key", ""),
            }
        self._save()
        self._rebuild_event_index()

    @property
    def size(self) -> int:
        return len(self._data)

    def stats(self) -> dict:
        """Return state file stats."""
        now = time.time()
        ages = [now - v.get("pushed_at", now) for v in self._data.values()]
        return {
            "total": len(self._data),
            "oldest_hours": round(max(ages) / 3600, 1) if ages else 0,
            "newest_hours": round(min(ages) / 3600, 1) if ages else 0,
            "ttl_days": self.ttl_seconds // 86400,
        }

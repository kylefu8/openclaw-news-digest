"""Common data types and utilities shared across fetchers."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode


@dataclass
class NewsItem:
    """Normalized news item produced by any fetcher."""
    site_id: str
    site_name: str
    title: str
    url: str
    published_at: str | None = None   # ISO-8601 or None
    category: str = ""
    source: str = ""                  # display source name
    meta: dict[str, Any] = field(default_factory=dict)

    # Computed after construction
    item_id: str = ""

    def __post_init__(self):
        if not self.source:
            self.source = self.site_name
        if not self.item_id:
            self.item_id = self._make_id()

    def _make_id(self) -> str:
        norm = normalize_url(self.url)
        return hashlib.sha1(norm.encode()).hexdigest()

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_url(url: str) -> str:
    """Normalize a URL for dedup: strip tracking params, fragments, trailing slashes."""
    try:
        p = urlparse(url)
        # Remove common tracking params
        drop = {"utm_source", "utm_medium", "utm_campaign", "utm_content",
                "utm_term", "scm", "spm", "from", "isappinstalled"}
        qs = parse_qs(p.query, keep_blank_values=False)
        filtered = {k: v for k, v in qs.items() if k.lower() not in drop}
        clean_query = urlencode(filtered, doseq=True) if filtered else ""
        path = p.path.rstrip("/") or "/"
        return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", clean_query, ""))
    except Exception:
        return url.strip()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

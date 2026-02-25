"""Generic RSS/Atom fetcher using feedparser."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import feedparser
import requests

from .common import NewsItem

log = logging.getLogger(__name__)


def fetch_rss(
    session: requests.Session,
    *,
    site_id: str,
    site_name: str,
    feed_url: str,
    fallback_urls: list[str] | None = None,
    timeout: tuple[int, int] = (15, 45),
    max_items: int = 50,
) -> list[NewsItem]:
    """Fetch items from an RSS/Atom feed, with optional fallback URLs."""
    urls = [feed_url] + (fallback_urls or [])
    for url in urls:
        try:
            r = session.get(url, timeout=timeout)
            r.raise_for_status()
            feed = feedparser.parse(r.content)
            if not feed.entries:
                continue
            items: list[NewsItem] = []
            for entry in feed.entries[:max_items]:
                title = (entry.get("title") or "").strip()
                link = (entry.get("link") or "").strip()
                if not title or not link:
                    continue
                pub = _parse_time(entry)
                items.append(
                    NewsItem(
                        site_id=site_id,
                        site_name=site_name,
                        title=title,
                        url=link,
                        published_at=pub,
                    )
                )
            if items:
                return items
        except Exception as e:
            log.debug("feed failed: %s", e)
            continue
    return []


def _parse_time(entry) -> str | None:
    """Try to extract ISO-8601 datetime from a feed entry."""
    for key in ("published_parsed", "updated_parsed"):
        tp = entry.get(key)
        if tp:
            try:
                dt = datetime(*tp[:6]).replace(tzinfo=UTC)
                return dt.isoformat()
            except Exception:
                pass
    return None

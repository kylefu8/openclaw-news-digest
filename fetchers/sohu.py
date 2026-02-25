"""搜狐号 JSON API fetcher."""

from __future__ import annotations

import logging

import requests

from .common import NewsItem

log = logging.getLogger(__name__)


def fetch_sohu_author(
    session: requests.Session,
    *,
    site_id: str,
    site_name: str,
    author_id: str,
    timeout: tuple[int, int] = (15, 45),
    max_items: int = 20,
) -> list[NewsItem]:
    """Fetch articles from Sohu MP author via JSON API (v2.sohu.com)."""
    api_url = f"https://v2.sohu.com/author-page-api/author-articles/pc/{author_id}?pageNum=1&pageSize={max_items}"
    try:
        r = session.get(api_url, timeout=timeout)
        r.raise_for_status()
        data = r.json()
        items: list[NewsItem] = []
        for a in data.get("data", {}).get("pcArticleVOS", []) or []:
            title = (a.get("title") or "").strip()
            aid = a.get("id")
            if not title or not aid:
                continue
            url = f"https://www.sohu.com/a/{aid}_{author_id}"
            pub = a.get("publicTime")  # ISO-8601 string
            items.append(
                NewsItem(
                    site_id=site_id,
                    site_name=site_name,
                    title=title,
                    url=url,
                    published_at=pub,
                )
            )
        return items
    except Exception as e:
        log.debug("fetch failed: %s", e)
        return []

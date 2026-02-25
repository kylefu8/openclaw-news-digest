"""聚合站抓取: TechURLs, TopHub."""
from __future__ import annotations

import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .common import NewsItem, BROWSER_UA


def fetch_techurls(
    session: requests.Session,
    *,
    site_id: str = "techurls",
    site_name: str = "TechURLs",
    timeout: tuple[int, int] = (15, 45),
) -> list[NewsItem]:
    """Scrape TechURLs front page."""
    try:
        r = session.get("https://techurls.com/", headers={"User-Agent": BROWSER_UA}, timeout=timeout)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        items: list[NewsItem] = []
        for a in soup.select("a.story-link, a[href^='http']"):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or len(title) < 8 or not href.startswith("http"):
                continue
            # skip internal navigation links
            if "techurls.com" in href and "/category" in href:
                continue
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=href))
        return items
    except Exception:
        return []


def fetch_tophub(
    session: requests.Session,
    *,
    site_id: str = "tophub",
    site_name: str = "TopHub",
    timeout: tuple[int, int] = (15, 45),
) -> list[NewsItem]:
    """Scrape TopHub (tophub.today) AI section."""
    try:
        r = session.get("https://tophub.today/c/ai", headers={"User-Agent": BROWSER_UA}, timeout=timeout)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        items: list[NewsItem] = []
        for a in soup.select("a.title"):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or not href:
                continue
            full_url = href if href.startswith("http") else urljoin("https://tophub.today", href)
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=full_url))
        return items
    except Exception:
        return []

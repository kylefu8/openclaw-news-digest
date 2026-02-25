"""聚合站抓取: TechURLs, TopHub."""
from __future__ import annotations

from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .common import NewsItem


def fetch_techurls(
    session: requests.Session,
    *,
    site_id: str = "techurls",
    site_name: str = "TechURLs",
    timeout: tuple[int, int] = (15, 45),
    **_kw,
) -> list[NewsItem]:
    """Scrape TechURLs front page."""
    # Domains to exclude (internal navigation, ads)
    _EXCLUDE_DOMAINS = {"techurls.com", "google.com", "facebook.com", "twitter.com", "x.com"}
    try:
        r = session.get("https://techurls.com/", timeout=timeout)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        items: list[NewsItem] = []
        for a in soup.select("a.story-link, a[href^='http']"):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or len(title) < 8 or not href.startswith("http"):
                continue
            # Skip internal/ad links by domain
            try:
                domain = href.split("/")[2].lower()
                if any(d in domain for d in _EXCLUDE_DOMAINS):
                    continue
            except IndexError:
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
    **_kw,
) -> list[NewsItem]:
    """Scrape TopHub (tophub.today) AI section."""
    try:
        r = session.get("https://tophub.today/c/ai", timeout=timeout)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        items: list[NewsItem] = []
        # Primary selector, with fallback for layout changes
        links = soup.select("a.title") or soup.select(".item a[href]") or soup.select("td a[href^='http']")
        for a in links:
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or not href:
                continue
            full_url = href if href.startswith("http") else urljoin("https://tophub.today", href)
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=full_url))
        return items
    except Exception:
        return []

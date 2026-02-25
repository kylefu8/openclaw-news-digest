"""中文媒体抓取: 澎湃、BBC中文、联合早报、第一财经、界面、36kr AI、刘润。"""
from __future__ import annotations

import re
import json
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .common import NewsItem, BROWSER_UA


def _get(session: requests.Session, url: str, timeout=(15, 45)) -> requests.Response:
    r = session.get(url, headers={"User-Agent": BROWSER_UA}, timeout=timeout)
    r.raise_for_status()
    return r


# ── 澎湃新闻 ──
def fetch_thepaper(session: requests.Session, *, site_id="thepaper", site_name="澎湃新闻", **kw) -> list[NewsItem]:
    try:
        r = _get(session, "https://www.thepaper.cn/")
        soup = BeautifulSoup(r.text, "html.parser")
        items = []
        for a in soup.select("a[href*='newsDetail_forward']"):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or len(title) < 6 or not href:
                continue
            url = href if href.startswith("http") else urljoin("https://www.thepaper.cn/", href)
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=url))
        return items
    except Exception:
        return []


# ── BBC中文 ──
def fetch_bbc_cn(session: requests.Session, *, site_id="bbc_cn", site_name="BBC中文", **kw) -> list[NewsItem]:
    try:
        r = _get(session, "https://www.bbc.com/zhongwen/simp")
        soup = BeautifulSoup(r.text, "html.parser")
        items = []
        for a in soup.select("a[href*='/zhongwen/']"):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or len(title) < 4 or not href:
                continue
            if href.startswith("/"):
                href = "https://www.bbc.com" + href
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=href))
        return items
    except Exception:
        return []


# ── 联合早报 ──
def fetch_zaobao(session: requests.Session, *, site_id="zaobao", site_name="联合早报", **kw) -> list[NewsItem]:
    try:
        r = _get(session, "https://www.zaobao.com/realtime")
        soup = BeautifulSoup(r.text, "html.parser")
        items = []
        for a in soup.select("a[href*='/news/'], a[href*='/realtime/']"):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or len(title) < 6 or not href:
                continue
            url = href if href.startswith("http") else urljoin("https://www.zaobao.com/", href)
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=url))
        return items
    except Exception:
        return []


# ── 第一财经 ──
def fetch_yicai(session: requests.Session, *, site_id="yicai", site_name="第一财经", **kw) -> list[NewsItem]:
    try:
        r = _get(session, "https://www.yicai.com/")
        soup = BeautifulSoup(r.text, "html.parser")
        items = []
        for a in soup.select("a[href*='/news/']"):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or len(title) < 6 or not href:
                continue
            url = href if href.startswith("http") else urljoin("https://www.yicai.com/", href)
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=url))
        return items
    except Exception:
        return []


# ── 界面新闻 ──
def fetch_jiemian(session: requests.Session, *, site_id="jiemian", site_name="界面新闻", **kw) -> list[NewsItem]:
    try:
        r = _get(session, "https://www.jiemian.com/")
        soup = BeautifulSoup(r.text, "html.parser")
        items = []
        for a in soup.select("a[href*='/article/']"):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or len(title) < 6 or not href:
                continue
            url = href if href.startswith("http") else urljoin("https://www.jiemian.com/", href)
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=url))
        return items
    except Exception:
        return []


# ── 36kr AI ──
def fetch_36kr_ai(session: requests.Session, *, site_id="kr36ai", site_name="36kr AI", **kw) -> list[NewsItem]:
    try:
        r = _get(session, "https://36kr.com/information/AI/")
        soup = BeautifulSoup(r.text, "html.parser")
        items = []
        for a in soup.select("a[href*='/p/']"):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or len(title) < 6 or not href:
                continue
            url = href if href.startswith("http") else urljoin("https://36kr.com/", href)
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=url))
        return items
    except Exception:
        return []


# ── 刘润 (瓦斯阅读) ──
def fetch_liurun(session: requests.Session, *, site_id="mp_liurun", site_name="刘润", **kw) -> list[NewsItem]:
    try:
        r = _get(session, "https://qnmlgb.tech/authors/5ba86a45244d4e61c0c14c03")
        soup = BeautifulSoup(r.text, "html.parser")
        items = []
        for a in soup.select("a[href*='/articles/'], a[href*='/p/']"):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or len(title) < 4 or not href:
                continue
            url = href if href.startswith("http") else urljoin("https://qnmlgb.tech", href)
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=url))
        return items
    except Exception:
        return []

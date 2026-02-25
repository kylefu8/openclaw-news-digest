"""中文媒体抓取: 澎湃、BBC中文、联合早报、第一财经、界面、36kr AI、刘润。"""

from __future__ import annotations

import contextlib
import logging
from datetime import UTC, datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .common import NewsItem

log = logging.getLogger(__name__)


def _get(session: requests.Session, url: str, timeout=(15, 45)) -> requests.Response:
    r = session.get(url, timeout=timeout)
    r.raise_for_status()
    return r


def _scrape_links(
    session: requests.Session,
    *,
    page_url: str,
    selector: str,
    site_id: str,
    site_name: str,
    base_url: str = "",
    min_title_len: int = 6,
    timeout: tuple[int, int] = (15, 45),
) -> list[NewsItem]:
    """Generic link scraper: fetch page, select links by CSS, return NewsItems."""
    try:
        r = _get(session, page_url, timeout=timeout)
        soup = BeautifulSoup(r.text, "html.parser")
        base = base_url or page_url.rstrip("/").rsplit("/", 1)[0] + "/"
        items: list[NewsItem] = []
        for a in soup.select(selector):
            title = a.get_text(strip=True)
            href = str(a.get("href", ""))
            if not title or len(title) < min_title_len or not href:
                continue
            url = href if href.startswith("http") else urljoin(base, href)
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=url))
        return items
    except Exception as e:
        log.debug("fetch failed: %s", e)
        return []


# ── 各源配置（仅定义 page_url + selector，逻辑全部复用 _scrape_links）──


def fetch_thepaper(session, *, site_id="thepaper", site_name="澎湃新闻", timeout=(15, 45)):
    return _scrape_links(
        session,
        page_url="https://www.thepaper.cn/",
        selector="a[href*='newsDetail_forward']",
        site_id=site_id,
        site_name=site_name,
        base_url="https://www.thepaper.cn/",
        timeout=timeout,
    )


def fetch_bbc_cn(session, *, site_id="bbc_cn", site_name="BBC中文", timeout=(15, 45)):
    return _scrape_links(
        session,
        page_url="https://www.bbc.com/zhongwen/simp",
        selector="a[href*='articles/']",
        min_title_len=6,
        site_id=site_id,
        site_name=site_name,
        base_url="https://www.bbc.com",
        timeout=timeout,
    )


def fetch_zaobao(session, *, site_id="zaobao", site_name="联合早报", timeout=(15, 45)):
    return _scrape_links(
        session,
        page_url="https://www.zaobao.com/realtime",
        selector="a[href*='/news/'], a[href*='/realtime/']",
        site_id=site_id,
        site_name=site_name,
        base_url="https://www.zaobao.com/",
        timeout=timeout,
    )


def fetch_yicai(session, *, site_id="yicai", site_name="第一财经", timeout=(15, 45)):
    return _scrape_links(
        session,
        page_url="https://www.yicai.com/",
        selector="a[href*='/news/']",
        site_id=site_id,
        site_name=site_name,
        base_url="https://www.yicai.com/",
        timeout=timeout,
    )


def fetch_jiemian(session, *, site_id="jiemian", site_name="界面新闻", timeout=(15, 45)):
    return _scrape_links(
        session,
        page_url="https://www.jiemian.com/",
        selector="a[href*='/article/']",
        site_id=site_id,
        site_name=site_name,
        base_url="https://www.jiemian.com/",
        timeout=timeout,
    )


def fetch_36kr_ai(session, *, site_id="kr36ai", site_name="36kr AI", timeout=(15, 45)):
    return _scrape_links(
        session,
        page_url="https://36kr.com/information/AI/",
        selector="a[href*='/p/']",
        site_id=site_id,
        site_name=site_name,
        base_url="https://36kr.com/",
        timeout=timeout,
    )


def fetch_liurun(session, *, site_id="mp_liurun", site_name="刘润", timeout=(15, 45)):
    return _scrape_links(
        session,
        page_url="https://qnmlgb.tech/authors/5ba86a45244d4e61c0c14c03",
        selector="a[href*='/articles/'], a[href*='/p/']",
        min_title_len=4,
        site_id=site_id,
        site_name=site_name,
        base_url="https://qnmlgb.tech",
        timeout=timeout,
    )


# ── JSON API 源 ──


def fetch_toutiao_hot(
    session: requests.Session,
    *,
    site_id: str = "toutiao",
    site_name: str = "头条热榜",
    timeout: tuple[int, int] = (15, 45),
) -> list[NewsItem]:
    """Fetch Toutiao hot board via JSON API."""
    try:
        r = session.get(
            "https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc",
            headers={"Referer": "https://www.toutiao.com/"},
            timeout=timeout,
        )
        r.raise_for_status()
        data = r.json()
        items: list[NewsItem] = []
        for entry in data.get("data", []):
            title = entry.get("Title", "").strip()
            url = entry.get("Url", "").strip()
            if not title or not url:
                continue
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=url))
        return items
    except Exception as e:
        log.debug("fetch failed: %s", e)
        return []


def fetch_sina_roll(
    session: requests.Session,
    *,
    site_id: str = "sina_roll",
    site_name: str = "新浪滚动",
    timeout: tuple[int, int] = (15, 45),
) -> list[NewsItem]:
    """Fetch Sina rolling news via JSON API."""
    try:
        r = session.get(
            "https://feed.mix.sina.com.cn/api/roll/get?pageid=153&lid=2509&k=&num=50&page=1",
            timeout=timeout,
        )
        r.raise_for_status()
        data = r.json()
        items: list[NewsItem] = []
        for entry in data.get("result", {}).get("data", []):
            title = entry.get("title", "").strip()
            url = entry.get("url", "").strip()
            if not title or len(title) < 6 or not url:
                continue
            pub = ""
            if entry.get("ctime"):
                with contextlib.suppress(Exception):
                    pub = datetime.fromtimestamp(int(entry["ctime"]), tz=UTC).isoformat()
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=url, published_at=pub))
        return items
    except Exception as e:
        log.debug("fetch failed: %s", e)
        return []


# ── 新增源 ──


def fetch_xinhua(
    session: requests.Session,
    *,
    site_id: str = "xinhua",
    site_name: str = "新华社",
    timeout: tuple[int, int] = (15, 45),
) -> list[NewsItem]:
    """Fetch Xinhua News Agency via homepage scraping."""
    try:
        r = session.get("http://www.news.cn/", timeout=timeout)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        items: list[NewsItem] = []
        seen_titles: set[str] = set()
        for a in soup.select("a"):
            href = str(a.get("href", ""))
            title = a.get_text(strip=True)
            if "/202" not in href or len(title) < 8:
                continue
            if title in seen_titles:
                continue
            seen_titles.add(title)
            url = href if href.startswith("http") else f"https://www.news.cn{href}"
            items.append(NewsItem(site_id=site_id, site_name=site_name, title=title, url=url))
        return items
    except Exception as e:
        log.debug("fetch failed: %s", e)
        return []


def fetch_weibo_hot(
    session: requests.Session,
    *,
    site_id: str = "weibo",
    site_name: str = "微博热搜",
    timeout: tuple[int, int] = (15, 45),
) -> list[NewsItem]:
    """Fetch Weibo hot search via ajax API."""
    try:
        r = session.get(
            "https://weibo.com/ajax/side/hotSearch",
            headers={"Referer": "https://weibo.com/", "X-Requested-With": "XMLHttpRequest"},
            timeout=timeout,
        )
        r.raise_for_status()
        data = r.json()
        items: list[NewsItem] = []
        for entry in data.get("data", {}).get("realtime", []):
            word = entry.get("word", "").strip()
            if not word or len(word) < 2:
                continue
            url = f"https://s.weibo.com/weibo?q=%23{word}%23"
            # label_name can indicate category (e.g. 热, 新, 沸)
            items.append(
                NewsItem(
                    site_id=site_id,
                    site_name=site_name,
                    title=word,
                    url=url,
                )
            )
        return items
    except Exception as e:
        log.debug("fetch failed: %s", e)
        return []

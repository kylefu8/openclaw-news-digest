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
        self.title = clean_title(self.title)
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


# ── 标题清理 ──
_TITLE_JUNK_PATTERNS = [
    # 第一财经：标题重复 + 时间后缀（"xxx标题xxx标题0120分钟前"）
    re.compile(r'(.{8,})\1[\d]*分钟前$'),
    # 第一财经：尾部数字+时间（"3329分钟前"）
    re.compile(r'\d{1,6}分钟前$'),
    # 新浪：尾部乱码（ETF代码、百分号序列等）
    re.compile(r'[（(]\d{6}[）)]$'),
    # 刘润：前缀乱码 "^__^•日期"
    re.compile(r'^[^\u4e00-\u9fff\w]*\^[_^]+[•·]?\s*\d+\s*/\s*\d+\s*'),
    # 通用：前后空白、多余换行
    re.compile(r'\s+'),
]


def clean_title(title: str) -> str:
    """Clean up common title garbage from various sources."""
    if not title:
        return title
    # 第一财经：重复标题 "AAAA BBBB AAAA BBBB 3329分钟前"
    # Detect repeated half
    t = title.strip()
    # Remove trailing "N分钟前"
    t = re.sub(r'\d{0,6}分钟前$', '', t).strip()
    # Remove trailing "N小时前"  
    t = re.sub(r'\d{0,3}小时前$', '', t).strip()
    # 刘润 prefix: "^__^•2 / 24" or similar
    t = re.sub(r'^[^\u4e00-\u9fffa-zA-Z]*\^[_^•·\s]*[\d\s/]+', '', t).strip()
    # Detect repeated title halves (第一财经 quirk)
    if len(t) >= 16:
        half = len(t) // 2
        # Check if first half ≈ second half
        if t[:half] == t[half:half*2]:
            t = t[:half].strip()
    # Collapse whitespace
    t = re.sub(r'\s+', ' ', t).strip()
    return t

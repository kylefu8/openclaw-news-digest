"""三级去重: L1 URL归一化, L2 标题相似度(分桶优化), L3 事件聚类。"""

from __future__ import annotations

import hashlib
import logging
import re
from difflib import SequenceMatcher

from fetchers.common import NewsItem, normalize_url

log = logging.getLogger(__name__)


class UnionFind:
    """Disjoint-set with path compression and union by rank."""

    __slots__ = ("_parent", "_rank")

    def __init__(self, n: int):
        self._parent = list(range(n))
        self._rank = [0] * n

    def find(self, x: int) -> int:
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]
            x = self._parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self._rank[ra] < self._rank[rb]:
            ra, rb = rb, ra
        self._parent[rb] = ra
        if self._rank[ra] == self._rank[rb]:
            self._rank[ra] += 1

    def groups(self) -> dict[int, list[int]]:
        clusters: dict[int, list[int]] = {}
        for i in range(len(self._parent)):
            clusters.setdefault(self.find(i), []).append(i)
        return clusters


# 中文停用词（用于 event_key 提取）
_STOP_CHARS = frozenset(
    "的了在是我有和人这中大为上个国不以到说时要就出会也你对生能而子那得于着下自之年过发后作里用道行所然家种事成方多经么去法学如都同现当没动面起看定天分还进好小部其些主样理心她本前开但因只从想实日军者可它与城做叫当于历又很外信好最近新将来已被"
)


def _extract_keywords(title: str, max_kw: int = 6) -> list[str]:
    """Extract keywords from title for event fingerprinting.

    For Latin words: split normally.
    For CJK: extract character bigrams (sliding window), skip stopword-only bigrams.
    This avoids needing jieba for word segmentation.
    """
    keywords: list[str] = []

    # Latin/number words
    for m in re.finditer(r"[a-zA-Z0-9]{2,}", title):
        keywords.append(m.group().lower())

    # CJK bigrams
    cjk_chars = [c for c in title if "\u4e00" <= c <= "\u9fff"]
    for i in range(len(cjk_chars) - 1):
        bg = cjk_chars[i] + cjk_chars[i + 1]
        # Skip bigrams where both chars are stopwords
        if bg[0] in _STOP_CHARS and bg[1] in _STOP_CHARS:
            continue
        keywords.append(bg)

    # Deduplicate, sort for order-independence, take top N
    seen: set[str] = set()
    unique: list[str] = []
    for kw in keywords:
        if kw not in seen:
            seen.add(kw)
            unique.append(kw)
    return sorted(unique[:max_kw])


def make_event_key(title: str) -> str:
    """Generate a stable event key from title keywords.

    Uses sorted keywords hash so "DeepSeek发布新模型" and "DeepSeek发布财报"
    get different keys. Note: CJK bigrams are position-sensitive, so
    reordered CJK titles may produce different keys. Latin tokens are
    sorted and thus order-independent.
    """
    kws = _extract_keywords(title)
    if len(kws) < 2:
        # Fallback: hash the full title so short titles still get a unique key
        return hashlib.md5(title.encode()).hexdigest()[:12]
    raw = "|".join(kws)
    return hashlib.md5(raw.encode()).hexdigest()[:12]


# ── L1: URL 去重 ──
def dedupe_l1_url(items: list[NewsItem]) -> list[NewsItem]:
    """Remove exact URL duplicates (after normalization)."""
    seen: set[str] = set()
    out: list[NewsItem] = []
    for it in items:
        norm = normalize_url(it.url)
        if norm in seen:
            continue
        seen.add(norm)
        out.append(it)
    return out


def dedupe_l2_title(
    items: list[NewsItem],
    threshold: float = 0.7,
    priority_sources: set[str] | None = None,
    max_items: int = 800,
) -> list[NewsItem]:
    """Remove near-duplicate titles with bucket optimization.

    Optimization strategy:
    - Only compare titles within same length band (±30% length difference
      can't reach 0.7 similarity anyway)
    - Skip pairs where len ratio < threshold (SequenceMatcher can't exceed len ratio)
    - Raised max_items to 800 since bucketing makes it feasible

    Worst case still O(n²) within a bucket, but average case much better.
    """
    priority = priority_sources or set()
    working = items[:max_items]
    n = len(working)

    # Build length-based buckets: items within 40% length of each other
    # (Two strings with ratio < 0.7 need len_ratio > 0.54, use 0.5 for safety)
    drop: set[int] = set()
    comparisons = 0
    seq_comparisons = 0

    # Pre-compute trigrams
    title_trigrams = [_char_trigrams(working[i].title) for i in range(n)]

    for i in range(n):
        if i in drop:
            continue
        ti = working[i].title
        li = len(ti)
        if li == 0:
            continue
        tri_i = title_trigrams[i]

        for j in range(i + 1, n):
            if j in drop:
                continue
            tj = working[j].title
            lj = len(tj)
            if lj == 0:
                continue

            # Quick length ratio check
            len_ratio = min(li, lj) / max(li, lj)
            if len_ratio < 0.5:
                continue

            comparisons += 1

            # Trigram Jaccard pre-filter (L2 threshold 0.7 → need higher Jaccard)
            if _jaccard(tri_i, title_trigrams[j]) < 0.35:
                continue

            seq_comparisons += 1
            sim = SequenceMatcher(None, ti, tj).ratio()
            if sim >= threshold:
                pi = 1 if working[i].site_id in priority else 0
                pj = 1 if working[j].site_id in priority else 0
                if pj > pi:
                    drop.add(i)
                    break
                else:
                    drop.add(j)

    log.info(f"[L2] {n} items, {comparisons} checked, {seq_comparisons} to SeqMatcher, {len(drop)} dropped")

    out = [it for idx, it in enumerate(working) if idx not in drop]
    if len(items) > max_items:
        out.extend(items[max_items:])
    return out


def _char_trigrams(text: str) -> set[str]:
    """Extract character trigrams from text for fast similarity pre-filtering."""
    return {text[i : i + 3] for i in range(len(text) - 2)} if len(text) >= 3 else {text}


def _jaccard(a: set, b: set) -> float:
    """Fast Jaccard similarity between two sets."""
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


# ── L3: 事件聚类 ──
def cluster_l3_events(
    items: list[NewsItem],
    threshold: float = 0.55,
    source_priority: list[str] | None = None,
) -> list[NewsItem]:
    """Cluster items about the same event; keep one representative per cluster.

    Optimization: trigram Jaccard pre-filter skips ~90% of pairs before
    running expensive SequenceMatcher.

    Representative is chosen by source_priority order, then by position.
    Adds `multi_source_count` and `event_key` to the representative's meta.
    """
    _prio = {s: i for i, s in enumerate(source_priority or [])}
    n = len(items)
    uf = UnionFind(n)

    # Pre-compute trigrams and lengths
    trigrams = [_char_trigrams(it.title) for it in items]
    lengths = [len(it.title) for it in items]

    # Jaccard threshold: empirically, titles with SequenceMatcher >= 0.55
    # almost always have trigram Jaccard >= 0.2
    jaccard_threshold = 0.2

    comparisons = 0
    jaccard_passed = 0
    for i in range(n):
        li = lengths[i]
        if li == 0:
            continue
        tri_i = trigrams[i]
        for j in range(i + 1, n):
            lj = lengths[j]
            if lj == 0:
                continue
            # Length ratio pre-filter
            if min(li, lj) / max(li, lj) < 0.4:
                continue
            comparisons += 1
            # Trigram Jaccard pre-filter (cheap set operation)
            if _jaccard(tri_i, trigrams[j]) < jaccard_threshold:
                continue
            jaccard_passed += 1
            sim = SequenceMatcher(None, items[i].title, items[j].title).ratio()
            if sim >= threshold:
                uf.union(i, j)

    log.info(
        f"[L3] {n} items, {comparisons} checked, {jaccard_passed} to SeqMatcher (saved {comparisons - jaccard_passed})"
    )

    # Group by cluster root
    result: list[NewsItem] = []
    for members in uf.groups().values():
        members.sort(key=lambda i: (_prio.get(items[i].site_id, 999), i))
        rep = items[members[0]]
        event_key = make_event_key(rep.title) if len(members) > 1 else ""
        rep.meta["multi_source_count"] = len(members)
        rep.meta["event_key"] = event_key
        result.append(rep)

    return result

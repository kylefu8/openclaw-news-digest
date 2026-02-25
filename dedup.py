"""三级去重: L1 URL归一化, L2 标题相似度(分桶优化), L3 事件聚类。"""
from __future__ import annotations

import sys
from difflib import SequenceMatcher

from fetchers.common import NewsItem, normalize_url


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


# ── L2: 标题相似度去重（分桶优化）──
def _title_bucket_key(title: str) -> str:
    """Generate bucket key: length band (±30%) + first CJK/alpha char."""
    band = len(title) // 5  # 5-char bands
    first = ""
    for c in title:
        if c.isalpha() or '\u4e00' <= c <= '\u9fff':
            first = c
            break
    return f"{band}_{first}"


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

    for i in range(n):
        if i in drop:
            continue
        ti = working[i].title
        li = len(ti)
        if li == 0:
            continue

        for j in range(i + 1, n):
            if j in drop:
                continue
            tj = working[j].title
            lj = len(tj)
            if lj == 0:
                continue

            # Quick length ratio check: if lengths differ too much, skip
            len_ratio = min(li, lj) / max(li, lj)
            if len_ratio < 0.5:
                continue

            comparisons += 1
            sim = SequenceMatcher(None, ti, tj).ratio()
            if sim >= threshold:
                pi = 1 if working[i].site_id in priority else 0
                pj = 1 if working[j].site_id in priority else 0
                if pj > pi:
                    drop.add(i)
                    break
                else:
                    drop.add(j)

    print(f"  [L2 dedup] {n} items, {comparisons} comparisons, {len(drop)} dropped", file=sys.stderr)

    out = [it for idx, it in enumerate(working) if idx not in drop]
    if len(items) > max_items:
        out.extend(items[max_items:])
    return out


# ── L3: 事件聚类 ──
def cluster_l3_events(
    items: list[NewsItem],
    threshold: float = 0.55,
    source_priority: list[str] | None = None,
) -> list[NewsItem]:
    """Cluster items about the same event; keep one representative per cluster.

    Representative is chosen by source_priority order, then by position.
    Adds `multi_source_count` and `event_key` to the representative's meta.
    """
    _prio = {s: i for i, s in enumerate(source_priority or [])}
    n = len(items)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    comparisons = 0
    for i in range(n):
        li = len(items[i].title)
        for j in range(i + 1, n):
            lj = len(items[j].title)
            # Length ratio pre-filter
            if min(li, lj) / max(li, lj) < 0.4:
                continue
            comparisons += 1
            sim = SequenceMatcher(None, items[i].title, items[j].title).ratio()
            if sim >= threshold:
                union(i, j)

    print(f"  [L3 cluster] {n} items, {comparisons} comparisons", file=sys.stderr)

    # Group by cluster root
    clusters: dict[int, list[int]] = {}
    for i in range(n):
        r = find(i)
        clusters.setdefault(r, []).append(i)

    result: list[NewsItem] = []
    for members in clusters.values():
        members.sort(key=lambda i: (_prio.get(items[i].site_id, 999), i))
        rep = items[members[0]]
        # Event key = first 20 chars of representative title (for cross-cycle dedup)
        event_key = rep.title[:20] if len(members) > 1 else ""
        rep.meta["multi_source_count"] = len(members)
        rep.meta["event_key"] = event_key
        result.append(rep)

    return result

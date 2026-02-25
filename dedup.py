"""三级去重: L1 URL归一化, L2 标题相似度, L3 事件聚类。"""
from __future__ import annotations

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


# ── L2: 标题相似度去重 ──
def dedupe_l2_title(
    items: list[NewsItem],
    threshold: float = 0.7,
    priority_sources: set[str] | None = None,
    max_items: int = 500,
) -> list[NewsItem]:
    """Remove near-duplicate titles. Keep the item from a priority source when possible.

    Uses SequenceMatcher with O(n²) complexity; `max_items` caps the working set.
    """
    priority = priority_sources or set()
    working = items[:max_items]
    drop: set[int] = set()

    for i in range(len(working)):
        if i in drop:
            continue
        for j in range(i + 1, len(working)):
            if j in drop:
                continue
            sim = SequenceMatcher(None, working[i].title, working[j].title).ratio()
            if sim >= threshold:
                # Keep priority source; if both or neither are priority, keep earlier
                pi = 1 if working[i].site_id in priority else 0
                pj = 1 if working[j].site_id in priority else 0
                if pj > pi:
                    drop.add(i)
                    break
                else:
                    drop.add(j)

    out = [it for idx, it in enumerate(working) if idx not in drop]
    # Append any items beyond max_items (not checked, just passed through)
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
    Adds `multi_source_count` to the representative's meta.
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

    for i in range(n):
        for j in range(i + 1, n):
            sim = SequenceMatcher(None, items[i].title, items[j].title).ratio()
            if sim >= threshold:
                union(i, j)

    # Group by cluster root
    clusters: dict[int, list[int]] = {}
    for i in range(n):
        r = find(i)
        clusters.setdefault(r, []).append(i)

    result: list[NewsItem] = []
    for members in clusters.values():
        # Pick best representative
        members.sort(key=lambda i: (_prio.get(items[i].site_id, 999), i))
        rep = items[members[0]]
        rep.meta["multi_source_count"] = len(members)
        result.append(rep)

    return result

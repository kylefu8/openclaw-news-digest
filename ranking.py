"""Importance scoring and tier-based quota selection."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from fetchers.common import NewsItem

log = logging.getLogger(__name__)


def _importance_score(item: NewsItem, cfg: dict) -> float:
    """Calculate importance score for ranking.

    Score = multi_source × 3 + tier_weight × 2 + freshness_score
    """
    multi = item.meta.get("multi_source_count", 1) or 1
    multi_score = multi * 3

    sources_cfg = cfg.get("sources", {})
    src = sources_cfg.get(item.site_id, {})
    tier = src.get("tier", 99)
    tier_weight = {1: 3, 2: 2, 3: 1}.get(tier, 0) * 2

    freshness = 0
    if item.published_at:
        try:
            pub = datetime.fromisoformat(item.published_at)
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=timezone.utc)
            age_hours = (time.time() - pub.timestamp()) / 3600
            if age_hours < 1:
                freshness = 3
            elif age_hours < 6:
                freshness = 2
            elif age_hours < 24:
                freshness = 1
        except Exception:
            pass

    score = multi_score + tier_weight + freshness
    item.meta["importance_score"] = score
    return score


def rank_by_importance(items: list[NewsItem], cfg: dict) -> list[NewsItem]:
    """Sort items by importance score (descending)."""
    for it in items:
        _importance_score(it, cfg)
    items.sort(key=lambda x: x.meta.get("importance_score", 0), reverse=True)
    scored = sum(1 for it in items if it.meta.get("importance_score", 0) > 0)
    top = items[0].meta.get("importance_score", 0) if items else 0
    log.info(f"scored {scored} items, top={top}")
    return items


def quota_select(items: list[NewsItem], cfg: dict, flow: str = "fast") -> list[NewsItem]:
    """Apply tier-based quota selection.

    Items must already be sorted by importance (via rank_by_importance).
    Tiers are filled in order; the last tier with `fill: true` gets remaining budget.
    """
    quota_cfg = cfg.get("quota", {}).get(flow, {})
    max_items = quota_cfg.get("max_items", 10)
    tier_defs = quota_cfg.get("tiers", {})

    sources_cfg = cfg.get("sources", {})
    sid_tier: dict[str, int] = {}
    for sid, src in sources_cfg.items():
        sid_tier[sid] = src.get("tier", 99)

    # Bucket by tier (preserving importance order within each bucket)
    buckets: dict[int, list[NewsItem]] = {}
    for it in items:
        tier = sid_tier.get(it.site_id, 99)
        buckets.setdefault(tier, []).append(it)

    result: list[NewsItem] = []
    for tier_num in sorted(tier_defs.keys(), key=lambda k: int(k)):
        td = tier_defs[tier_num]
        bucket = buckets.get(tier_num, [])
        if td.get("fill"):
            budget = max(0, max_items - len(result))
            result.extend(bucket[:budget])
        else:
            cap = td.get("max", max_items)
            result.extend(bucket[:cap])

    # Backfill if still short
    if len(result) < max_items:
        used_ids = {id(it) for it in result}
        for tier_num in sorted(buckets.keys()):
            for it in buckets[tier_num]:
                if id(it) not in used_ids and len(result) < max_items:
                    result.append(it)
                    used_ids.add(id(it))

    return result[:max_items]

"""Tests for ranking.py: importance scoring and quota selection."""
import pytest
from ranking import rank_by_importance, quota_select, _importance_score
from fetchers.common import NewsItem
from datetime import datetime, timezone


def _item(site_id="test", title="Test", url="https://x.com/1", published_at=None, meta=None):
    it = NewsItem(site_id=site_id, site_name=site_id, title=title, url=url, published_at=published_at)
    if meta:
        it.meta.update(meta)
    return it


_CFG = {
    "sources": {
        "tier1": {"tier": 1, "name": "T1"},
        "tier2": {"tier": 2, "name": "T2"},
        "tier3": {"tier": 3, "name": "T3"},
    },
    "quota": {
        "fast": {
            "max_items": 5,
            "tiers": {1: {"max": 3}, 2: {"max": 2}, 3: {"fill": True}},
        }
    },
}


class TestImportanceScore:
    def test_tier1_higher_than_tier3(self):
        a = _item(site_id="tier1")
        b = _item(site_id="tier3")
        sa = _importance_score(a, _CFG)
        sb = _importance_score(b, _CFG)
        assert sa > sb

    def test_multi_source_boost(self):
        a = _item(site_id="tier3", meta={"multi_source_count": 5})
        b = _item(site_id="tier1", meta={"multi_source_count": 1})
        sa = _importance_score(a, _CFG)
        sb = _importance_score(b, _CFG)
        assert sa > sb  # 5×3=15 vs 1×3+3×2=9

    def test_freshness_bonus(self):
        now = datetime.now(timezone.utc).isoformat()
        a = _item(site_id="tier3", published_at=now)
        b = _item(site_id="tier3", published_at=None)
        sa = _importance_score(a, _CFG)
        sb = _importance_score(b, _CFG)
        assert sa > sb

    def test_unknown_tier(self):
        a = _item(site_id="unknown_source")
        score = _importance_score(a, _CFG)
        assert score >= 3  # at least multi_source × 3 (1×3)


class TestQuotaSelect:
    def test_respects_tier_caps(self):
        items = ([_item(site_id="tier1", url=f"https://x.com/{i}") for i in range(10)]
                 + [_item(site_id="tier2", url=f"https://y.com/{i}") for i in range(5)])
        result = quota_select(items, _CFG, flow="fast")
        tier1_count = sum(1 for it in result if it.site_id == "tier1")
        tier2_count = sum(1 for it in result if it.site_id == "tier2")
        assert tier1_count <= 3
        assert tier2_count <= 2
        assert len(result) <= 5

    def test_fill_tier(self):
        """Tier3 with fill=true should take remaining budget."""
        items = ([_item(site_id="tier1", url=f"https://x.com/{i}") for i in range(2)]
                 + [_item(site_id="tier3", url=f"https://z.com/{i}") for i in range(10)])
        result = quota_select(items, _CFG, flow="fast")
        assert len(result) == 5  # 2 tier1 + 3 tier3 fill

    def test_backfill_when_short(self):
        """If tiers don't fill max_items, backfill from any tier."""
        items = [_item(site_id="tier1", url=f"https://x.com/{i}") for i in range(10)]
        result = quota_select(items, _CFG, flow="fast")
        assert len(result) == 5  # 3 from cap + 2 backfilled

    def test_empty_input(self):
        assert quota_select([], _CFG, flow="fast") == []

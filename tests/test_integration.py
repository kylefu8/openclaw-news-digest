"""Integration tests: full pipeline with mocked HTTP responses."""

from __future__ import annotations

import json

import responses

from collect import format_output, run_pipeline

# ── Fixtures ──

FAKE_HTML_THEPAPER = """
<html><body>
<a href="/newsDetail_forward_001">黄金价格突破历史新高引发市场关注</a>
<a href="/newsDetail_forward_002">上海发布新一轮楼市调控政策</a>
<a href="/newsDetail_forward_003">国务院召开常务会议研究经济形势</a>
<a href="/newsDetail_forward_004">央行宣布降准释放流动性</a>
</body></html>
"""

FAKE_HTML_BBC_CN = """
<html><body>
<a href="/zhongwen/simp/articles/bbc001">黄金价格突破历史新高震动全球</a>
<a href="/zhongwen/simp/articles/bbc002">中国经济数据好于预期</a>
<a href="/zhongwen/simp/articles/bbc003">欧盟宣布新一轮对俄制裁方案</a>
</body></html>
"""

FAKE_HTML_JIEMIAN = """
<html><body>
<a href="/article/j001">A股三大指数集体收涨</a>
<a href="/article/j002">新能源汽车销量再创新高</a>
</body></html>
"""

FAKE_RSS_CLS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>财联社</title>
<item><title>财联社快讯：美元指数跌破104关口</title><link>https://cls.cn/article/001</link></item>
<item><title>财联社快讯：日经指数收涨1.2%</title><link>https://cls.cn/article/002</link></item>
</channel></rss>
"""

FAKE_RSS_BBC_BREAKING = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>BBC</title>
<item><title>Gold hits record high amid global uncertainty</title><link>https://bbc.com/news/001</link></item>
<item><title>EU announces new sanctions package</title><link>https://bbc.com/news/002</link></item>
</channel></rss>
"""

FAKE_TOUTIAO_JSON = {
    "data": [
        {"Title": "央行宣布降准释放长期流动性", "Url": "https://toutiao.com/1"},
        {"Title": "明天全国大部分地区有雨", "Url": "https://toutiao.com/2"},
    ]
}

FAKE_SINA_JSON = {
    "result": {
        "data": [
            {"title": "A股午后持续拉升沪指涨超1%", "url": "https://sina.com/1", "ctime": "1740000000"},
            {"title": "短小", "url": "https://sina.com/2", "ctime": "1740000000"},  # < min_title_len, filtered
        ]
    }
}

# Minimal config using only sources we mock
FAST_TEST_CONFIG = {
    "sources": {
        "thepaper": {
            "name": "澎湃新闻",
            "type": "scraper",
            "module": "fetchers.cn_media",
            "func": "fetch_thepaper",
            "flow": "fast",
            "tier": 1,
        },
        "bbc_cn": {
            "name": "BBC中文",
            "type": "scraper",
            "module": "fetchers.cn_media",
            "func": "fetch_bbc_cn",
            "flow": "fast",
            "tier": 1,
        },
        "jiemian": {
            "name": "界面新闻",
            "type": "scraper",
            "module": "fetchers.cn_media",
            "func": "fetch_jiemian",
            "flow": "fast",
            "tier": 1,
        },
        "cls": {
            "name": "财联社电报",
            "type": "rss",
            "module": "fetchers.rss",
            "func": "fetch_rss",
            "flow": "fast",
            "tier": 1,
            "feed_url": "https://mock-rss.test/cls",
        },
        "bbc_breaking": {
            "name": "BBC Breaking",
            "type": "rss",
            "module": "fetchers.rss",
            "func": "fetch_rss",
            "flow": "fast",
            "tier": 1,
            "feed_url": "https://mock-rss.test/bbc",
        },
        "toutiao": {
            "name": "头条热榜",
            "type": "json_api",
            "module": "fetchers.cn_media",
            "func": "fetch_toutiao_hot",
            "flow": "fast",
            "tier": 3,
        },
        "sina_roll": {
            "name": "新浪滚动",
            "type": "json_api",
            "module": "fetchers.cn_media",
            "func": "fetch_sina_roll",
            "flow": "fast",
            "tier": 3,
        },
    },
    "dedup": {
        "l2_title_similarity": 0.7,
        "l2_max_items": 500,
        "l3_cluster_similarity": 0.55,
        "l2_priority_sources": ["thepaper", "bbc_cn", "jiemian"],
    },
    "quota": {
        "fast": {
            "max_items": 5,
            "tiers": {1: {"max": 4}, 3: {"fill": True}},
        },
    },
    "state": {"ttl_days": 7},
    "fetch": {
        "timeout_connect": 5,
        "timeout_read": 10,
        "socket_timeout": 15,
        "max_workers": 4,
        "user_agent": "test-agent",
    },
}


def _register_mocks():
    """Register all mock HTTP responses."""
    responses.add(responses.GET, "https://www.thepaper.cn/", body=FAKE_HTML_THEPAPER)
    responses.add(responses.GET, "https://www.bbc.com/zhongwen/simp", body=FAKE_HTML_BBC_CN)
    responses.add(responses.GET, "https://www.jiemian.com/", body=FAKE_HTML_JIEMIAN)
    responses.add(responses.GET, "https://mock-rss.test/cls", body=FAKE_RSS_CLS, content_type="application/xml")
    responses.add(
        responses.GET, "https://mock-rss.test/bbc", body=FAKE_RSS_BBC_BREAKING, content_type="application/xml"
    )
    responses.add(responses.GET, "https://www.toutiao.com/hot-event/hot-board/", json=FAKE_TOUTIAO_JSON)
    responses.add(responses.GET, "https://feed.mix.sina.com.cn/api/roll/get", json=FAKE_SINA_JSON)


# ── Tests ──


class TestFullPipeline:
    """End-to-end pipeline tests with mocked HTTP."""

    @responses.activate
    def test_pipeline_produces_output(self, tmp_path):
        _register_mocks()
        result = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        items = result["items"]
        assert len(items) > 0
        assert len(items) <= 5  # quota max_items

    @responses.activate
    def test_pipeline_items_have_required_fields(self, tmp_path):
        _register_mocks()
        result = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        for it in result["items"]:
            assert it.title
            assert it.url
            assert it.site_id
            assert it.item_id
            assert it.meta.get("importance_score", 0) > 0

    @responses.activate
    def test_l2_dedup_merges_similar(self, tmp_path):
        """黄金价格 appears in both thepaper and bbc_cn — should cluster."""
        _register_mocks()
        result = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        gold_items = [it for it in result["items"] if "黄金" in it.title]
        # Should be 0 or 1 (deduplicated/clustered), not 2
        assert len(gold_items) <= 1

    @responses.activate
    def test_cross_cycle_dedup(self, tmp_path):
        """Running pipeline twice — pushed items should be filtered out."""
        _register_mocks()
        r1 = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        count1 = len(r1["items"])
        assert count1 > 0

        # Mark ALL pipeline items (not just selected) as pushed
        # In reality openclaw_digest.py marks the output items
        r1["push_state"].mark_batch(
            [
                {"item_id": it.item_id, "url": it.url, "title": it.title, "event_key": it.meta.get("event_key", "")}
                for it in r1["items"]
            ]
        )

        # Second run — same mock data, pushed items should be gone
        _register_mocks()
        r2 = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        # Some items were filtered (the 5 we pushed), though quota may still fill from remainder
        # Total unique items is ~10, so second run should have fewer NEW items reaching output
        seen_ids = {it.item_id for it in r1["items"]}
        new_in_r2 = [it for it in r2["items"] if it.item_id not in seen_ids]
        # All items in r2 should be new (not re-pushed)
        assert len(new_in_r2) == len(r2["items"])

    @responses.activate
    def test_quota_respects_tier_cap(self, tmp_path):
        _register_mocks()
        result = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        tier1_count = sum(
            1 for it in result["items"] if FAST_TEST_CONFIG["sources"].get(it.site_id, {}).get("tier") == 1
        )
        assert tier1_count <= 4  # tier 1 cap

    @responses.activate
    def test_format_json(self, tmp_path):
        _register_mocks()
        result = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        out_path = str(tmp_path / "output.json")
        text = format_output(result, fmt="json", output_path=out_path)
        data = json.loads(text)
        assert data["flow"] == "fast"
        assert data["total"] == len(result["items"])
        assert isinstance(data["items"], list)

    @responses.activate
    def test_format_text(self, tmp_path):
        _register_mocks()
        result = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        text = format_output(result, fmt="text")
        assert "1." in text  # numbered list
        assert "https://" in text

    @responses.activate
    def test_health_file_created(self, tmp_path):
        _register_mocks()
        run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        health_path = tmp_path / "source_health.json"
        assert health_path.exists()
        health = json.loads(health_path.read_text())
        assert "thepaper" in health

    @responses.activate
    def test_state_file_created(self, tmp_path):
        _register_mocks()
        result = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        # State file is created when items are marked as pushed
        result["push_state"].mark_batch(
            [
                {"item_id": it.item_id, "url": it.url, "title": it.title, "event_key": it.meta.get("event_key", "")}
                for it in result["items"]
            ]
        )
        state_path = tmp_path / ".state.fast.json"
        assert state_path.exists()

    @responses.activate
    def test_alerts_on_source_failure(self, tmp_path):
        """A source that 500s should not crash the pipeline."""
        responses.add(responses.GET, "https://www.thepaper.cn/", status=500)
        responses.add(responses.GET, "https://www.bbc.com/zhongwen/simp", body=FAKE_HTML_BBC_CN)
        responses.add(responses.GET, "https://www.jiemian.com/", body=FAKE_HTML_JIEMIAN)
        responses.add(responses.GET, "https://mock-rss.test/cls", body=FAKE_RSS_CLS, content_type="application/xml")
        responses.add(
            responses.GET, "https://mock-rss.test/bbc", body=FAKE_RSS_BBC_BREAKING, content_type="application/xml"
        )
        responses.add(responses.GET, "https://www.toutiao.com/hot-event/hot-board/", json=FAKE_TOUTIAO_JSON)
        responses.add(responses.GET, "https://feed.mix.sina.com.cn/api/roll/get", json=FAKE_SINA_JSON)

        # Should not raise
        result = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path))
        # Other sources still produce items
        assert len(result["items"]) > 0

    @responses.activate
    def test_max_items_limit(self, tmp_path):
        _register_mocks()
        result = run_pipeline(FAST_TEST_CONFIG, flow="fast", state_dir=str(tmp_path), max_items=2)
        assert len(result["items"]) <= 2

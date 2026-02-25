"""Tests for new sources (xinhua, weibo), push_log, and breaking news detection."""

from __future__ import annotations

import json

import responses

from fetchers.cn_media import fetch_weibo_hot, fetch_xinhua
from push_log import write_push_log

# ── Fake data ──

FAKE_XINHUA_HTML = """
<html><body>
<a href="https://www.news.cn/politics/20260225/abc123/c.html">国务院常务会议研究部署稳增长措施</a>
<a href="https://www.news.cn/world/20260225/def456/c.html">联合国安理会召开紧急会议讨论局势</a>
<a href="/local/20260225/ghi789/c.html">上海发布新一轮楼市调控政策细则</a>
<a href="/short">短</a>
<a href="/no-date-link">这条没有202日期所以不匹配</a>
</body></html>
"""

FAKE_WEIBO_JSON = {
    "ok": 1,
    "data": {
        "realtime": [
            {"word": "春节国内出游5.96亿人次", "rank": 0},
            {"word": "央行降准释放流动性", "rank": 1},
            {"word": "23岁香港女警在警署身亡", "rank": 2},
            {"word": "", "rank": 3},  # empty, should be filtered
            {"word": "x", "rank": 4},  # too short, should be filtered
        ]
    },
}


class TestFetchXinhua:
    @responses.activate
    def test_basic(self):
        responses.add(responses.GET, "http://www.news.cn/", body=FAKE_XINHUA_HTML)
        import requests

        s = requests.Session()
        items = fetch_xinhua(s)
        assert len(items) == 3
        assert items[0].site_id == "xinhua"
        assert items[0].site_name == "新华社"
        assert "国务院" in items[0].title
        # Relative URL should be expanded
        assert items[2].url.startswith("https://www.news.cn/")

    @responses.activate
    def test_dedup_titles(self):
        html = """<html><body>
        <a href="https://www.news.cn/politics/20260225/a1/c.html">重复标题测试这里</a>
        <a href="https://www.news.cn/politics/20260225/a2/c.html">重复标题测试这里</a>
        </body></html>"""
        responses.add(responses.GET, "http://www.news.cn/", body=html)
        import requests

        items = fetch_xinhua(requests.Session())
        assert len(items) == 1

    @responses.activate
    def test_error_returns_empty(self):
        responses.add(responses.GET, "http://www.news.cn/", status=500)
        import requests

        items = fetch_xinhua(requests.Session())
        assert items == []


class TestFetchWeibo:
    @responses.activate
    def test_basic(self):
        responses.add(
            responses.GET,
            "https://weibo.com/ajax/side/hotSearch",
            json=FAKE_WEIBO_JSON,
        )
        import requests

        s = requests.Session()
        items = fetch_weibo_hot(s)
        assert len(items) == 3  # 2 filtered (empty + too short)
        assert items[0].site_id == "weibo"
        assert "5.96亿" in items[0].title
        assert "s.weibo.com" in items[0].url

    @responses.activate
    def test_error_returns_empty(self):
        responses.add(
            responses.GET,
            "https://weibo.com/ajax/side/hotSearch",
            status=403,
        )
        import requests

        items = fetch_weibo_hot(requests.Session())
        assert items == []


class TestPushLog:
    def test_write_creates_file(self, tmp_path):
        path = write_push_log(
            log_dir=tmp_path,
            flow="fast",
            items_pushed=[{"title": "test", "source": "S1", "url": "http://x"}],
            items_deduped=5,
            items_filtered=2,
            items_raw=100,
            alerts=[],
        )
        assert path.exists()
        line = json.loads(path.read_text().strip())
        assert line["flow"] == "fast"
        assert line["raw"] == 100
        assert line["deduped"] == 5
        assert line["pushed"] == 1

    def test_append_mode(self, tmp_path):
        for i in range(3):
            write_push_log(
                log_dir=tmp_path,
                flow="fast",
                items_pushed=[{"title": f"item{i}", "source": "S", "url": "http://x"}],
                items_deduped=0,
                items_filtered=0,
                items_raw=10,
                alerts=[],
            )
        lines = (tmp_path / "push_log.jsonl").read_text().strip().split("\n")
        assert len(lines) == 3

    def test_with_alerts(self, tmp_path):
        write_push_log(
            log_dir=tmp_path,
            flow="deep",
            items_pushed=[],
            items_deduped=0,
            items_filtered=0,
            items_raw=0,
            alerts=[{"msg": "source X down"}],
        )
        line = json.loads((tmp_path / "push_log.jsonl").read_text().strip())
        assert line["alerts"] == ["source X down"]

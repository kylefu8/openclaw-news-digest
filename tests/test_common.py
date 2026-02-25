"""Tests for fetchers/common.py: clean_title, normalize_url, NewsItem."""
import pytest
from fetchers.common import clean_title, normalize_url, NewsItem


# ── clean_title ──

class TestCleanTitle:
    def test_empty(self):
        assert clean_title("") == ""
        assert clean_title(None) is None

    def test_strip_whitespace(self):
        assert clean_title("  hello world  ") == "hello world"

    def test_collapse_whitespace(self):
        assert clean_title("hello   world\tnow") == "hello world now"

    def test_strip_minutes_ago(self):
        assert clean_title("央行降息25个基点3329分钟前") == "央行降息25个基点"

    def test_strip_hours_ago(self):
        assert clean_title("重大消息发布3小时前") == "重大消息发布"

    def test_strip_zero_minutes(self):
        assert clean_title("标题分钟前") == "标题"

    def test_yicai_repeated_title(self):
        """第一财经 quirk: title repeated twice."""
        assert clean_title("央行降息25个基点央行降息25个基点") == "央行降息25个基点"

    def test_yicai_repeated_with_time(self):
        assert clean_title("央行降息25个基点央行降息25个基点3329分钟前") == "央行降息25个基点"

    def test_liurun_prefix(self):
        """刘润 prefix: ^__^•2 / 24"""
        assert clean_title("^__^•2 / 24 真正的标题") == "真正的标题"
        assert clean_title("^_^· 1 / 15 另一个标题") == "另一个标题"

    def test_short_title_no_repeat_detection(self):
        """Titles < 16 chars should not trigger repeat detection."""
        assert clean_title("AABBCCDD") == "AABBCCDD"

    def test_normal_title_unchanged(self):
        assert clean_title("DeepSeek发布V3模型") == "DeepSeek发布V3模型"


# ── normalize_url ──

class TestNormalizeUrl:
    def test_strip_utm(self):
        url = "https://example.com/article?id=1&utm_source=twitter&utm_medium=social"
        assert normalize_url(url) == "https://example.com/article?id=1"

    def test_strip_fragment(self):
        assert normalize_url("https://example.com/page#section") == "https://example.com/page"

    def test_strip_trailing_slash(self):
        assert normalize_url("https://example.com/page/") == "https://example.com/page"

    def test_lowercase_scheme_and_host(self):
        assert normalize_url("HTTPS://Example.COM/Path") == "https://example.com/Path"

    def test_root_path(self):
        assert normalize_url("https://example.com/") == "https://example.com/"
        assert normalize_url("https://example.com") == "https://example.com/"

    def test_strip_spm(self):
        url = "https://www.thepaper.cn/news?spm=abc123"
        assert normalize_url(url) == "https://www.thepaper.cn/news"

    def test_preserve_meaningful_params(self):
        url = "https://example.com/search?q=hello&page=2"
        assert "q=hello" in normalize_url(url)
        assert "page=2" in normalize_url(url)

    def test_invalid_url_passthrough(self):
        assert normalize_url("not a url") == "not a url"


# ── NewsItem ──

class TestNewsItem:
    def test_auto_clean_title(self):
        item = NewsItem(site_id="test", site_name="Test", title="标题3分钟前", url="https://example.com/1")
        assert item.title == "标题"

    def test_auto_item_id(self):
        item = NewsItem(site_id="test", site_name="Test", title="Hello", url="https://example.com/1")
        assert item.item_id  # non-empty
        assert len(item.item_id) == 40  # SHA1 hex

    def test_same_url_same_id(self):
        a = NewsItem(site_id="a", site_name="A", title="T1", url="https://example.com/page/")
        b = NewsItem(site_id="b", site_name="B", title="T2", url="https://example.com/page")
        assert a.item_id == b.item_id  # trailing slash normalized

    def test_default_source(self):
        item = NewsItem(site_id="test", site_name="My Source", title="T", url="https://x.com")
        assert item.source == "My Source"

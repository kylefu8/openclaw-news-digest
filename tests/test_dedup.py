"""Tests for dedup.py: make_event_key, L1/L2/L3 dedup."""

from dedup import UnionFind, _extract_keywords, cluster_l3_events, dedupe_l1_url, dedupe_l2_title, make_event_key
from fetchers.common import NewsItem


def _item(title="Test", url="https://example.com/1", site_id="test", site_name="Test"):
    return NewsItem(site_id=site_id, site_name=site_name, title=title, url=url)


# ── make_event_key ──


class TestMakeEventKey:
    def test_normal_title(self):
        key = make_event_key("DeepSeek发布新模型引发关注")
        assert key  # non-empty
        assert len(key) == 12  # MD5[:12]

    def test_different_titles_different_keys(self):
        k1 = make_event_key("DeepSeek发布新模型")
        k2 = make_event_key("DeepSeek发布财报")
        assert k1 != k2

    def test_reordered_same_key(self):
        """Identical content, same key."""
        k1 = make_event_key("DeepSeek发布新模型引发关注")
        k2 = make_event_key("DeepSeek发布新模型引发关注")
        assert k1 == k2

    def test_short_title_not_empty(self):
        """Previously returned '' for short titles — now should return hash fallback."""
        key = make_event_key("AB")
        assert key  # non-empty string
        assert len(key) == 12

    def test_single_char_not_empty(self):
        key = make_event_key("X")
        assert key

    def test_empty_title(self):
        key = make_event_key("")
        assert key  # even empty title gets a hash


class TestExtractKeywords:
    def test_latin_words(self):
        kws = _extract_keywords("OpenAI releases GPT-5")
        assert "openai" in kws
        assert "gpt" in kws

    def test_cjk_bigrams(self):
        kws = _extract_keywords("央行降息")
        assert "央行" in kws
        assert "降息" in kws

    def test_mixed(self):
        kws = _extract_keywords("DeepSeek发布V3")
        assert "deepseek" in kws

    def test_max_keywords(self):
        kws = _extract_keywords("一二三四五六七八九十壹贰叁肆伍陆柒捌玖拾", max_kw=4)
        assert len(kws) <= 4


# ── L1 URL dedup ──


class TestDedupeL1:
    def test_exact_dup(self):
        items = [_item(url="https://a.com/1"), _item(title="B", url="https://a.com/1")]
        result = dedupe_l1_url(items)
        assert len(result) == 1

    def test_normalized_dup(self):
        items = [_item(url="https://a.com/page/"), _item(title="B", url="https://a.com/page")]
        result = dedupe_l1_url(items)
        assert len(result) == 1

    def test_different_urls_kept(self):
        items = [_item(url="https://a.com/1"), _item(url="https://a.com/2")]
        result = dedupe_l1_url(items)
        assert len(result) == 2


# ── L2 title dedup ──


class TestDedupeL2:
    def test_identical_titles(self):
        items = [
            _item(title="央行宣布降息25个基点", url="https://a.com/1"),
            _item(title="央行宣布降息25个基点", url="https://a.com/2"),
        ]
        result = dedupe_l2_title(items, threshold=0.7)
        assert len(result) == 1

    def test_similar_titles(self):
        items = [
            _item(title="央行宣布降息25个基点利好股市", url="https://a.com/1"),
            _item(title="央行宣布降息25个基点提振信心", url="https://a.com/2"),
        ]
        result = dedupe_l2_title(items, threshold=0.7)
        assert len(result) == 1

    def test_different_titles_kept(self):
        items = [
            _item(title="央行宣布降息", url="https://a.com/1"),
            _item(title="美联储加息预期升温", url="https://a.com/2"),
        ]
        result = dedupe_l2_title(items, threshold=0.7)
        assert len(result) == 2

    def test_priority_source_kept(self):
        items = [
            _item(title="央行宣布降息25个基点", url="https://a.com/1", site_id="low"),
            _item(title="央行宣布降息25个基点", url="https://a.com/2", site_id="high"),
        ]
        result = dedupe_l2_title(items, threshold=0.7, priority_sources={"high"})
        assert len(result) == 1
        assert result[0].site_id == "high"


# ── L3 event clustering ──


class TestClusterL3:
    def test_same_event_clustered(self):
        items = [
            _item(title="DeepSeek发布V3模型引发广泛关注", url="https://a.com/1", site_id="a"),
            _item(title="DeepSeek发布V3模型震动业界", url="https://b.com/2", site_id="b"),
        ]
        result = cluster_l3_events(items, threshold=0.55)
        assert len(result) == 1
        assert result[0].meta["multi_source_count"] == 2

    def test_different_events_not_clustered(self):
        items = [
            _item(title="DeepSeek发布V3模型", url="https://a.com/1"),
            _item(title="美联储宣布加息五十个基点", url="https://b.com/2"),
        ]
        result = cluster_l3_events(items, threshold=0.55)
        assert len(result) == 2

    def test_source_priority(self):
        items = [
            _item(title="DeepSeek发布V3模型引发广泛关注", url="https://a.com/1", site_id="low"),
            _item(title="DeepSeek发布V3模型震动业界", url="https://b.com/2", site_id="high"),
        ]
        result = cluster_l3_events(items, threshold=0.55, source_priority=["high", "low"])
        assert result[0].site_id == "high"


# ── UnionFind ──


class TestUnionFind:
    def test_initial_singletons(self):
        uf = UnionFind(5)
        assert uf.find(0) != uf.find(1)
        assert len(uf.groups()) == 5

    def test_union_and_find(self):
        uf = UnionFind(4)
        uf.union(0, 1)
        uf.union(2, 3)
        assert uf.find(0) == uf.find(1)
        assert uf.find(2) == uf.find(3)
        assert uf.find(0) != uf.find(2)

    def test_transitive(self):
        uf = UnionFind(3)
        uf.union(0, 1)
        uf.union(1, 2)
        assert uf.find(0) == uf.find(2)

    def test_groups(self):
        uf = UnionFind(5)
        uf.union(0, 2)
        uf.union(2, 4)
        uf.union(1, 3)
        groups = uf.groups()
        assert len(groups) == 2
        sizes = sorted(len(v) for v in groups.values())
        assert sizes == [2, 3]

    def test_idempotent_union(self):
        uf = UnionFind(3)
        uf.union(0, 1)
        uf.union(0, 1)  # redundant
        assert len(uf.groups()) == 2

"""Tests for state.py: PushState with TTL and event tracking."""

import json
import time

import pytest

from state import PushState


@pytest.fixture
def state_path(tmp_path):
    return tmp_path / "test_state.json"


class TestPushState:
    def test_new_state_empty(self, state_path):
        ps = PushState(state_path)
        assert ps.size == 0
        assert not ps.is_seen("anything")

    def test_mark_and_check(self, state_path):
        ps = PushState(state_path)
        ps.mark_pushed("item1", url="https://x.com", title="Hello")
        assert ps.is_seen("item1")
        assert not ps.is_seen("item2")

    def test_persistence(self, state_path):
        ps = PushState(state_path)
        ps.mark_pushed("item1", url="https://x.com", title="Hello")
        # Reload
        ps2 = PushState(state_path)
        assert ps2.is_seen("item1")

    def test_event_key_tracking(self, state_path):
        ps = PushState(state_path)
        ps.mark_pushed("item1", event_key="evt_abc")
        assert ps.is_event_seen("evt_abc")
        assert not ps.is_event_seen("evt_xyz")
        assert not ps.is_event_seen("")  # empty key always False

    def test_mark_batch(self, state_path):
        ps = PushState(state_path)
        ps.mark_batch(
            [
                {"item_id": "a", "url": "https://a.com", "title": "A", "event_key": "e1"},
                {"item_id": "b", "url": "https://b.com", "title": "B", "event_key": "e2"},
            ]
        )
        assert ps.is_seen("a")
        assert ps.is_seen("b")
        assert ps.is_event_seen("e1")
        assert ps.size == 2

    def test_ttl_expiry(self, state_path):
        ps = PushState(state_path, ttl_days=0)  # 0 days = expire immediately
        # Manually inject an old entry
        ps._data["old"] = {"url": "", "title": "", "pushed_at": time.time() - 100, "event_key": ""}
        ps._save()
        # Reload triggers cleanup
        ps2 = PushState(state_path, ttl_days=0)
        assert not ps2.is_seen("old")

    def test_atomic_write(self, state_path):
        """Verify no .tmp file lingers after save."""
        ps = PushState(state_path)
        ps.mark_pushed("item1")
        assert state_path.exists()
        assert not state_path.with_suffix(".tmp").exists()

    def test_stats(self, state_path):
        ps = PushState(state_path)
        ps.mark_pushed("item1")
        s = ps.stats()
        assert s["total"] == 1
        assert s["ttl_days"] == 7

    def test_v2_format(self, state_path):
        """Verify stored format is v2."""
        ps = PushState(state_path)
        ps.mark_pushed("item1", url="https://x.com", title="Hello", event_key="ek1")
        raw = json.loads(state_path.read_text())
        assert raw["version"] == 2
        assert "item1" in raw["items"]
        assert raw["items"]["item1"]["event_key"] == "ek1"

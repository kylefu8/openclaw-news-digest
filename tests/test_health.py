"""Tests for health.py: source health tracking and circuit breaker."""
import time

import pytest

from health import (
    CB_COOLDOWN_S,
    CB_THRESHOLD,
    _empty_entry,
    is_circuit_open,
    load_health,
    record_empty,
    record_error,
    record_success,
    save_health,
)


class TestHealthTracking:
    def test_record_success_resets(self):
        h: dict = {}
        record_error(h, "s1", "S1", Exception("boom"))
        record_error(h, "s1", "S1", Exception("boom"))
        record_success(h, "s1", "S1", 10)
        assert h["s1"]["consecutive_errors"] == 0
        assert h["s1"]["last_count"] == 10

    def test_record_error_alert_at_3(self):
        h: dict = {}
        assert record_error(h, "s1", "S1", Exception("x")) is None
        assert record_error(h, "s1", "S1", Exception("x")) is None
        alert = record_error(h, "s1", "S1", Exception("x"))
        assert alert is not None
        assert alert["count"] == 3

    def test_record_empty_alert_at_3(self):
        h: dict = {}
        assert record_empty(h, "s1", "S1") is None
        assert record_empty(h, "s1", "S1") is None
        alert = record_empty(h, "s1", "S1")
        assert alert is not None
        assert "0 条" in alert["msg"]

    def test_persistence(self, tmp_path):
        path = tmp_path / "health.json"
        h: dict = {}
        record_success(h, "s1", "S1", 5)
        save_health(path, h)
        h2 = load_health(path)
        assert h2["s1"]["last_count"] == 5


class TestCircuitBreaker:
    def test_not_open_initially(self):
        h: dict = {}
        assert not is_circuit_open(h, "s1")

    def test_not_open_below_threshold(self):
        h: dict = {}
        for _ in range(CB_THRESHOLD - 1):
            record_error(h, "s1", "S1", Exception("x"))
        assert not is_circuit_open(h, "s1")

    def test_open_at_threshold(self):
        h: dict = {}
        for _ in range(CB_THRESHOLD):
            record_error(h, "s1", "S1", Exception("x"))
        assert is_circuit_open(h, "s1")

    def test_open_with_mixed_failures(self):
        """Empty results also count toward circuit breaker."""
        h: dict = {}
        for _ in range(3):
            record_error(h, "s1", "S1", Exception("x"))
        # Reset errors but add empties
        for _ in range(CB_THRESHOLD):
            record_empty(h, "s1", "S1")
        assert is_circuit_open(h, "s1")

    def test_cooldown_resets(self):
        h: dict = {}
        for _ in range(CB_THRESHOLD):
            record_error(h, "s1", "S1", Exception("x"))
        # Simulate cooldown elapsed
        h["s1"]["circuit_tripped_at"] = time.time() - CB_COOLDOWN_S - 1
        assert not is_circuit_open(h, "s1")

    def test_success_resets_circuit(self):
        h: dict = {}
        for _ in range(CB_THRESHOLD):
            record_error(h, "s1", "S1", Exception("x"))
        assert is_circuit_open(h, "s1")
        record_success(h, "s1", "S1", 10)
        assert not is_circuit_open(h, "s1")

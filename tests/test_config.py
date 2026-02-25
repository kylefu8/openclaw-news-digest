"""Tests for config validation."""

import pytest

from collect import validate_config


class TestValidateConfig:
    def test_missing_sources(self):
        with pytest.raises(ValueError, match="sources"):
            validate_config({})

    def test_missing_module(self):
        with pytest.raises(ValueError, match="module"):
            validate_config({"sources": {"bad": {"func": "f", "name": "N"}}})

    def test_missing_func(self):
        with pytest.raises(ValueError, match="func"):
            validate_config({"sources": {"bad": {"module": "fetchers.rss", "name": "N"}}})

    def test_bad_module(self):
        with pytest.raises(ValueError, match="cannot import"):
            validate_config({"sources": {"bad": {"module": "nonexistent.mod", "func": "f", "name": "N"}}})

    def test_bad_func(self):
        with pytest.raises(ValueError, match="not found"):
            validate_config({"sources": {"bad": {"module": "fetchers.rss", "func": "nonexistent_func", "name": "N"}}})

    def test_valid_config(self):
        cfg = {"sources": {"rss_test": {"module": "fetchers.rss", "func": "fetch_rss", "name": "Test RSS"}}}
        validate_config(cfg)  # should not raise

from __future__ import annotations

import os

import pytest

from engine.util.environ import IEnviron

_KEY = "ENGINE_UTIL_TEST_VAR"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv(_KEY, raising=False)


class TestGet:
    def test_returns_value_when_set(self, monkeypatch):
        monkeypatch.setenv(_KEY, "x")
        assert IEnviron.get(_KEY) == "x"

    def test_returns_none_when_unset(self):
        assert IEnviron.get(_KEY) is None

    def test_returns_default_when_unset(self):
        assert IEnviron.get(_KEY, "fallback") == "fallback"

    def test_value_wins_over_default(self, monkeypatch):
        monkeypatch.setenv(_KEY, "x")
        assert IEnviron.get(_KEY, "fallback") == "x"


class TestRequire:
    def test_true_when_set(self, monkeypatch):
        monkeypatch.setenv(_KEY, "x")
        assert IEnviron.require(_KEY) is True

    def test_false_when_empty(self, monkeypatch):
        monkeypatch.setenv(_KEY, "")
        assert IEnviron.require(_KEY) is False

    def test_strict_raises_when_unset(self):
        with pytest.raises(RuntimeError, match=f"Missing required env var: {_KEY}"):
            IEnviron.require(_KEY)

    def test_non_strict_returns_false_when_unset(self):
        assert IEnviron.require(_KEY, strict=False) is False

    def test_strict_error_has_no_chained_cause(self):
        with pytest.raises(RuntimeError) as _info:
            IEnviron.require(_KEY)
        assert _info.value.__cause__ is None


class TestSet:
    def test_sets_new_variable(self):
        IEnviron.set(_KEY, "x")
        assert os.environ[_KEY] == "x"

    def test_overwrites_by_default(self, monkeypatch):
        monkeypatch.setenv(_KEY, "old")
        IEnviron.set(_KEY, "new")
        assert os.environ[_KEY] == "new"

    def test_overwrite_false_keeps_existing(self, monkeypatch):
        monkeypatch.setenv(_KEY, "old")
        IEnviron.set(_KEY, "new", overwrite=False)
        assert os.environ[_KEY] == "old"

    def test_overwrite_false_sets_when_missing(self):
        IEnviron.set(_KEY, "new", overwrite=False)
        assert os.environ[_KEY] == "new"

    def test_empty_value_counts_as_existing(self, monkeypatch):
        monkeypatch.setenv(_KEY, "")
        IEnviron.set(_KEY, "new", overwrite=False)
        assert os.environ[_KEY] == ""


class TestToMapping:
    def test_contains_current_variables(self, monkeypatch):
        monkeypatch.setenv(_KEY, "x")
        assert IEnviron.to_mapping()[_KEY] == "x"

    def test_is_a_detached_copy(self, monkeypatch):
        monkeypatch.setenv(_KEY, "x")
        _mapping = IEnviron.to_mapping()
        _mapping[_KEY] = "changed"
        _mapping["ENGINE_UTIL_TEST_EXTRA"] = "y"
        assert os.environ[_KEY] == "x"
        assert "ENGINE_UTIL_TEST_EXTRA" not in os.environ

    def test_returns_plain_dict(self):
        assert type(IEnviron.to_mapping()) is dict

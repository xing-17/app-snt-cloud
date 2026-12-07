from __future__ import annotations

import os
from pathlib import Path

import pytest

from engine.util.envfile import IEnvfile


class TestRead:
    def test_missing_file_returns_empty(self, tmp_path: Path):
        assert IEnvfile.read(tmp_path / "none.env") == {}

    def test_reads_key_values(self, tmp_path: Path):
        _file = tmp_path / "a.env"
        _file.write_text("A=1\nB='two words'\n# comment\n\nexport C=3\n")
        assert IEnvfile.read(_file) == {"A": "1", "B": "two words", "C": "3"}

    def test_empty_value_is_kept(self, tmp_path: Path):
        _file = tmp_path / "a.env"
        _file.write_text("A=\n")
        assert IEnvfile.read(_file) == {"A": ""}

    def test_key_without_equals_is_skipped(self, tmp_path: Path):
        _file = tmp_path / "a.env"
        _file.write_text("LONELY\nA=1\n")
        assert IEnvfile.read(_file) == {"A": "1"}

    def test_does_not_interpolate_or_touch_process_env(self, tmp_path: Path, monkeypatch):
        monkeypatch.setenv("SNT_TEST_ENVFILE_BASE", "x")
        monkeypatch.delenv("SNT_TEST_ENVFILE_KEY", raising=False)
        _file = tmp_path / "a.env"
        _file.write_text("SNT_TEST_ENVFILE_KEY=${SNT_TEST_ENVFILE_BASE}/y\n")
        assert IEnvfile.read(_file) == {"SNT_TEST_ENVFILE_KEY": "${SNT_TEST_ENVFILE_BASE}/y"}
        assert "SNT_TEST_ENVFILE_KEY" not in os.environ

    def test_accepts_str_path(self, tmp_path: Path):
        _file = tmp_path / "a.env"
        _file.write_text("A=1\n")
        assert IEnvfile.read(str(_file)) == {"A": "1"}

    def test_directory_raises(self, tmp_path: Path):
        with pytest.raises(IsADirectoryError):
            IEnvfile.read(tmp_path)

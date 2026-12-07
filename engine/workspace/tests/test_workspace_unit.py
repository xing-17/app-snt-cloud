from __future__ import annotations

from pathlib import Path

import pytest

from engine.node._errors import DuplicateError
from engine.node.platform import Platform
from engine.profile._errors import ProfileError
from engine.workspace.workspace import Workspace


def _make_workspace(root: Path) -> Path:
    _home = root / "workspace"
    (_home / "platforms").mkdir(parents=True)
    return _home


def _add_platform(home: Path, dirname: str, code: str) -> Path:
    _dir = home / "platforms" / dirname
    _dir.mkdir(parents=True)
    (_dir / "platform.yml").write_text(
        f"platform:\n  code: {code}\n  name: {dirname}\n",
        encoding="utf-8",
    )
    return _dir


class TestInit:
    def test_resolves_paths(self, tmp_path: Path):
        _home = _make_workspace(tmp_path)
        _workspace = Workspace(_home)
        assert _workspace.homepath == _home.resolve()
        assert _workspace.platforms_path == _home.resolve() / "platforms"

    def test_accepts_str_path(self, tmp_path: Path):
        _home = _make_workspace(tmp_path)
        assert Workspace(str(_home)).homepath == _home.resolve()

    def test_default_home_is_app_root(self):
        _root = Path(__file__).resolve().parents[3]
        assert Workspace.home.resolve() == _root

    def test_empty_path_falls_back_to_default_home(self, monkeypatch, tmp_path: Path):
        _home = _make_workspace(tmp_path)
        monkeypatch.setattr(Workspace, "home", _home)
        assert Workspace().homepath == _home.resolve()

    def test_missing_home_raises(self, tmp_path: Path):
        with pytest.raises(FileNotFoundError, match="Directory not found"):
            Workspace(tmp_path / "nope")

    def test_missing_platforms_dir_raises(self, tmp_path: Path):
        (tmp_path / "workspace").mkdir()
        with pytest.raises(FileNotFoundError, match="platforms"):
            Workspace(tmp_path / "workspace")

    def test_platforms_dir_is_not_created(self, tmp_path: Path):
        (tmp_path / "workspace").mkdir()
        with pytest.raises(FileNotFoundError):
            Workspace(tmp_path / "workspace")
        assert not (tmp_path / "workspace" / "platforms").exists()


class TestPlatforms:
    def test_empty_workspace_has_no_platforms(self, tmp_path: Path):
        assert Workspace(_make_workspace(tmp_path)).platforms == {}

    def test_platforms_keyed_by_code(self, tmp_path: Path):
        _home = _make_workspace(tmp_path)
        _add_platform(_home, "x", "p1")
        _add_platform(_home, "y", "p2")
        _platforms = Workspace(_home).platforms
        assert set(_platforms) == {"p1", "p2"}
        assert all(isinstance(_p, Platform) for _p in _platforms.values())
        assert _platforms["p1"].code == "p1"

    def test_skips_hidden_and_underscore_dirs(self, tmp_path: Path):
        _home = _make_workspace(tmp_path)
        _add_platform(_home, "x", "p1")
        _add_platform(_home, "_draft", "p2")
        _add_platform(_home, ".cache", "p3")
        assert list(Workspace(_home).platforms) == ["p1"]

    def test_ignores_plain_files(self, tmp_path: Path):
        _home = _make_workspace(tmp_path)
        _add_platform(_home, "x", "p1")
        (_home / "platforms" / "README.md").write_text("hi", encoding="utf-8")
        assert list(Workspace(_home).platforms) == ["p1"]

    def test_duplicate_platform_code_raises(self, tmp_path: Path):
        _home = _make_workspace(tmp_path)
        _add_platform(_home, "x", "same")
        _add_platform(_home, "y", "same")
        with pytest.raises(DuplicateError, match="Platform.*same"):
            Workspace(_home)

    def test_invalid_platform_raises(self, tmp_path: Path):
        _home = _make_workspace(tmp_path)
        (_home / "platforms" / "broken").mkdir()
        with pytest.raises(ProfileError, match="File not found"):
            Workspace(_home)

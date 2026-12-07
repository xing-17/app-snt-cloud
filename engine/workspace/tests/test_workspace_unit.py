from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from engine.profile._errors import ProfileError
from engine.workspace import workspace as workspace_module
from engine.workspace._errors import DuplicateError, NotFoundError
from engine.workspace.platform import Platform
from engine.workspace.stackcoord import StackCoord
from engine.workspace.workspace import Workspace


@pytest.fixture
def open_workspace(monkeypatch: pytest.MonkeyPatch) -> Callable[[Path], Workspace]:
    # The app root is derived from this module's `__file__`, so fake it to point at `home`
    def _open(home: Path) -> Workspace:
        monkeypatch.setattr(
            workspace_module,
            "__file__",
            str(home / "engine" / "workspace" / "workspace.py"),
        )
        return Workspace()

    return _open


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


def _add_account(platform_dir: Path, code: str) -> None:
    _dir = platform_dir / "accounts" / code
    _dir.mkdir(parents=True)
    (_dir / "account.yml").write_text(
        f"account:\n  code: {code}\n  account: '123456789012'\n  region: ap-southeast-2\n",
        encoding="utf-8",
    )


def _add_module(platform_dir: Path, code: str) -> None:
    _dir = platform_dir / "modules" / code
    _dir.mkdir(parents=True)
    (_dir / "module.yml").write_text(f"module:\n  code: {code}\n", encoding="utf-8")


class TestInit:
    def test_resolves_paths(self, tmp_path: Path, open_workspace):
        _home = _make_workspace(tmp_path)
        _workspace = open_workspace(_home)
        assert _workspace.homepath == _home.resolve()
        assert _workspace.platforms_path == _home.resolve() / "platforms"

    def test_default_home_is_app_root(self):
        _root = Path(__file__).resolve().parents[3]
        assert Workspace().homepath == _root

    def test_missing_platforms_dir_yields_no_platforms(self, tmp_path: Path, open_workspace):
        (tmp_path / "workspace").mkdir()
        assert open_workspace(tmp_path / "workspace").platforms == []

    def test_platforms_dir_is_not_created(self, tmp_path: Path, open_workspace):
        (tmp_path / "workspace").mkdir()
        open_workspace(tmp_path / "workspace")
        assert not (tmp_path / "workspace" / "platforms").exists()


class TestLoad:
    def test_returns_cached_instance(self):
        Workspace.load.cache_clear()
        assert Workspace.load() is Workspace.load()
        Workspace.load.cache_clear()


class TestPlatforms:
    def test_empty_workspace_has_no_platforms(self, tmp_path: Path, open_workspace):
        assert open_workspace(_make_workspace(tmp_path)).platforms == []

    def test_platform_codes(self, tmp_path: Path, open_workspace):
        _home = _make_workspace(tmp_path)
        _add_platform(_home, "x", "p1")
        _add_platform(_home, "y", "p2")
        assert sorted(open_workspace(_home).platform_codes) == ["p1", "p2"]

    def test_empty_workspace_has_no_platform_codes(self, tmp_path: Path, open_workspace):
        assert open_workspace(_make_workspace(tmp_path)).platform_codes == []

    def test_platforms_loaded(self, tmp_path: Path, open_workspace):
        _home = _make_workspace(tmp_path)
        _add_platform(_home, "x", "p1")
        _add_platform(_home, "y", "p2")
        _workspace = open_workspace(_home)
        assert {_p.code for _p in _workspace.platforms} == {"p1", "p2"}
        assert all(isinstance(_p, Platform) for _p in _workspace.platforms)
        assert _workspace.get_platform("p1").code == "p1"

    def test_skips_hidden_and_underscore_dirs(self, tmp_path: Path, open_workspace):
        _home = _make_workspace(tmp_path)
        _add_platform(_home, "x", "p1")
        _add_platform(_home, "_draft", "p2")
        _add_platform(_home, ".cache", "p3")
        assert [_p.code for _p in open_workspace(_home).platforms] == ["p1"]

    def test_ignores_plain_files(self, tmp_path: Path, open_workspace):
        _home = _make_workspace(tmp_path)
        _add_platform(_home, "x", "p1")
        (_home / "platforms" / "README.md").write_text("hi", encoding="utf-8")
        assert [_p.code for _p in open_workspace(_home).platforms] == ["p1"]

    def test_get_platform_not_found(self, tmp_path: Path, open_workspace):
        _workspace = open_workspace(_make_workspace(tmp_path))
        with pytest.raises(NotFoundError, match="Platform.*'nope'"):
            _workspace.get_platform("nope")

    def test_duplicate_platform_code_raises(self, tmp_path: Path, open_workspace):
        _home = _make_workspace(tmp_path)
        _add_platform(_home, "x", "same")
        _add_platform(_home, "y", "same")
        with pytest.raises(DuplicateError, match="Platform.*same"):
            open_workspace(_home)

    def test_invalid_platform_raises(self, tmp_path: Path, open_workspace):
        _home = _make_workspace(tmp_path)
        (_home / "platforms" / "broken").mkdir()
        with pytest.raises(ProfileError, match="File not found"):
            open_workspace(_home)


class TestStackCoords:
    def test_empty_workspace_has_no_stacks(self, tmp_path: Path, open_workspace):
        _workspace = open_workspace(_make_workspace(tmp_path))
        assert _workspace.stackcoords == []
        assert _workspace.stacknames == []

    def test_collects_stacks_of_all_platforms(self, tmp_path: Path, open_workspace):
        _home = _make_workspace(tmp_path)
        _p1 = _add_platform(_home, "x", "p1")
        _p2 = _add_platform(_home, "y", "p2")
        _add_account(_p1, "a1")
        _add_module(_p1, "m1")
        _add_account(_p2, "a2")
        _add_module(_p2, "m2")
        _workspace = open_workspace(_home)
        assert sorted(_workspace.stacknames) == [
            "p1-a1-m1-stack",
            "p2-a2-m2-stack",
        ]
        assert {_c.platform for _c in _workspace.stackcoords} == {"p1", "p2"}

    def test_find_stackcoord(self, tmp_path: Path, open_workspace):
        _home = _make_workspace(tmp_path)
        _p1 = _add_platform(_home, "x", "p1")
        _add_account(_p1, "a1")
        _add_module(_p1, "m1")
        _coord = open_workspace(_home).find_stackcoord("p1-a1-m1-stack")
        assert _coord == StackCoord(platform="p1", account="a1", module="m1")

    def test_find_stackcoord_not_found(self, tmp_path: Path, open_workspace):
        _workspace = open_workspace(_make_workspace(tmp_path))
        with pytest.raises(NotFoundError, match="Stack.*nope"):
            _workspace.find_stackcoord("nope")

    def test_duplicate_stackname_across_platforms_raises(self, tmp_path: Path, open_workspace):
        # p/a/b-c and p-a/b/c both give `p-a-b-c-stack`
        _home = _make_workspace(tmp_path)
        _p1 = _add_platform(_home, "x", "p")
        _add_account(_p1, "a")
        _add_module(_p1, "b-c")
        _p2 = _add_platform(_home, "y", "p-a")
        _add_account(_p2, "b")
        _add_module(_p2, "c")
        with pytest.raises(DuplicateError, match="Duplicate stack name.*p-a-b-c-stack"):
            open_workspace(_home)

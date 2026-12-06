from __future__ import annotations

from pathlib import Path

import pytest

from kernel.project.node import (
    Account,
    DuplicateError,
    Module,
    NotFoundError,
    Platform,
)
from kernel.project.profile import PlatformProfile, ProfileError


def _make_platform(root: Path, code: str = "snt") -> Path:
    _home = root / "platform"
    _home.mkdir()
    (_home / "platform.yml").write_text(
        f"platform:\n  code: {code}\n  name: snt-cloud\n",
        encoding="utf-8",
    )
    return _home


def _add_account(home: Path, dirname: str, code: str) -> None:
    _dir = home / "accounts" / dirname
    _dir.mkdir(parents=True)
    (_dir / "account.yml").write_text(
        f"account:\n  code: {code}\n  account: '123456789012'\n  region: ap-southeast-2\n",
        encoding="utf-8",
    )


def _add_module(home: Path, dirname: str, code: str) -> None:
    _dir = home / "modules" / dirname
    _dir.mkdir(parents=True)
    (_dir / "module.yml").write_text(
        f"module:\n  code: {code}\n",
        encoding="utf-8",
    )


class TestInit:
    def test_loads_profile(self, tmp_path: Path):
        _platform = Platform(_make_platform(tmp_path))
        assert isinstance(_platform.profile, PlatformProfile)
        assert _platform.kind == "platform"
        assert _platform.code == "snt"

    def test_accepts_str_path(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        assert Platform(str(_home)).homepath == _home.resolve()

    def test_creates_missing_child_dirs(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _platform = Platform(_home)
        assert _platform.accounts_path == _home.resolve() / "accounts"
        assert _platform.modules_path == _home.resolve() / "modules"
        assert _platform.accounts_path.is_dir()
        assert _platform.modules_path.is_dir()

    def test_empty_platform_has_no_children(self, tmp_path: Path):
        _platform = Platform(_make_platform(tmp_path))
        assert _platform.list_accounts() == []
        assert _platform.list_modules() == []

    def test_missing_profile_raises(self, tmp_path: Path):
        (tmp_path / "platform").mkdir()
        with pytest.raises(ProfileError, match="File not found"):
            Platform(tmp_path / "platform")


class TestAccounts:
    def test_list_accounts(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "a1")
        _add_account(_home, "y", "a2")
        _accounts = Platform(_home).list_accounts()
        assert {_a.code for _a in _accounts} == {"a1", "a2"}
        assert all(isinstance(_a, Account) for _a in _accounts)

    def test_get_account(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "a1")
        assert Platform(_home).get_account("a1").code == "a1"

    def test_get_account_not_found(self, tmp_path: Path):
        _platform = Platform(_make_platform(tmp_path))
        with pytest.raises(NotFoundError, match="Account.*'nope'"):
            _platform.get_account("nope")

    def test_duplicate_account_code_raises(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "same")
        _add_account(_home, "y", "same")
        with pytest.raises(DuplicateError, match="Account.*same"):
            Platform(_home)

    def test_skips_underscore_dirs(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "a1")
        (_home / "accounts" / "_draft").mkdir()
        assert [_a.code for _a in Platform(_home).list_accounts()] == ["a1"]


class TestModules:
    def test_list_modules(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "x", "m1")
        _add_module(_home, "y", "m2")
        _modules = Platform(_home).list_modules()
        assert {_m.code for _m in _modules} == {"m1", "m2"}
        assert all(isinstance(_m, Module) for _m in _modules)

    def test_get_module(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "x", "m1")
        assert Platform(_home).get_module("m1").code == "m1"

    def test_get_module_not_found(self, tmp_path: Path):
        _platform = Platform(_make_platform(tmp_path))
        with pytest.raises(NotFoundError, match="Module.*'nope'"):
            _platform.get_module("nope")

    def test_duplicate_module_code_raises(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "x", "same")
        _add_module(_home, "y", "same")
        with pytest.raises(DuplicateError, match="Module.*same"):
            Platform(_home)

    def test_same_code_across_kinds_is_allowed(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "same")
        _add_module(_home, "y", "same")
        _platform = Platform(_home)
        assert _platform.get_account("same").kind == "account"
        assert _platform.get_module("same").kind == "module"

from __future__ import annotations

from pathlib import Path

import pytest

from engine.profile import ProfileError
from engine.workspace._errors import (
    DuplicateError,
    NodeError,
)
from engine.workspace.account import Account

_ACCOUNT_YML = (
    "account:\n"
    "  code: {code}\n"
    "  name: {name}\n"
    "  account: '123456789012'\n"
    "  region: ap-southeast-2\n"
    "  tags:\n"
    "    env: dev\n"
    "  resources:\n"
    "    vpc: v1\n"
)


def _make_account(
    root: Path,
    dirname: str,
    code: str = "a1",
    name: str = "acc",
    env: str | None = None,
) -> Path:
    _home = root / dirname
    _home.mkdir(parents=True)
    (_home / "account.yml").write_text(
        _ACCOUNT_YML.format(code=code, name=name),
        encoding="utf-8",
    )
    if env is not None:
        (_home / "account.env").write_text(env, encoding="utf-8")
    return _home


class TestInit:
    def test_loads_profile(self, tmp_path: Path):
        _node = Account(_make_account(tmp_path, "a"))
        assert _node.kind == "account"
        assert _node.code == "a1"
        assert _node.name == "acc"
        assert _node.profile.region == "ap-southeast-2"

    def test_accepts_str_path(self, tmp_path: Path):
        _node = Account(str(_make_account(tmp_path, "a")))
        assert _node.homepath == (tmp_path / "a").resolve()

    def test_missing_envfile_is_empty(self, tmp_path: Path):
        assert Account(_make_account(tmp_path, "a")).envfile == {}

    def test_reads_envfile(self, tmp_path: Path):
        _node = Account(_make_account(tmp_path, "a", env="K=v\n"))
        assert _node.envfile == {"K": "v"}

    def test_missing_profile_raises(self, tmp_path: Path):
        (tmp_path / "a").mkdir()
        with pytest.raises(ProfileError, match="File not found"):
            Account(tmp_path / "a")

    def test_missing_home_raises(self, tmp_path: Path):
        with pytest.raises(ProfileError):
            Account(tmp_path / "missing")


class TestCopies:
    def test_envfile_is_a_copy(self, tmp_path: Path):
        _node = Account(_make_account(tmp_path, "a", env="K=v\n"))
        _node.envfile["K"] = "changed"
        assert _node.envfile == {"K": "v"}

    def test_tags_is_a_copy(self, tmp_path: Path):
        _node = Account(_make_account(tmp_path, "a"))
        _node.tags["env"] = "prod"
        assert _node.tags == {"env": "dev"}

    def test_resources_is_a_copy(self, tmp_path: Path):
        _node = Account(_make_account(tmp_path, "a"))
        _node.resources["vpc"] = "v2"
        assert _node.resources == {"vpc": "v1"}


class TestCollect:
    def test_keyed_by_code(self, tmp_path: Path):
        _make_account(tmp_path, "x", code="a1")
        _make_account(tmp_path, "y", code="a2")
        _result = Account.collect(tmp_path)
        assert set(_result) == {"a1", "a2"}
        assert all(isinstance(_n, Account) for _n in _result.values())

    def test_empty_dir(self, tmp_path: Path):
        assert Account.collect(tmp_path) == {}

    def test_skips_hidden_and_underscore_dirs(self, tmp_path: Path):
        _make_account(tmp_path, "x", code="a1")
        (tmp_path / ".git").mkdir()
        (tmp_path / "_tmp").mkdir()
        (tmp_path / "__pycache__").mkdir()
        assert set(Account.collect(tmp_path)) == {"a1"}

    def test_ignores_plain_files(self, tmp_path: Path):
        _make_account(tmp_path, "x", code="a1")
        (tmp_path / "note.txt").write_text("x", encoding="utf-8")
        assert set(Account.collect(tmp_path)) == {"a1"}

    def test_duplicate_code_raises(self, tmp_path: Path):
        _make_account(tmp_path, "x", code="same")
        _make_account(tmp_path, "y", code="same")
        with pytest.raises(DuplicateError, match="same") as _info:
            Account.collect(tmp_path)
        assert isinstance(_info.value, NodeError)
        assert str(tmp_path.resolve() / "x") in str(_info.value)
        assert str(tmp_path.resolve() / "y") in str(_info.value)

    def test_broken_child_raises(self, tmp_path: Path):
        (tmp_path / "x").mkdir()
        with pytest.raises(ProfileError):
            Account.collect(tmp_path)

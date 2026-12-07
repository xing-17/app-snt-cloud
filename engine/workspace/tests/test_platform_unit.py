from __future__ import annotations

from pathlib import Path

import pytest

from engine.profile import (
    PlatformProfile,
    ProfileError,
)
from engine.workspace import (
    Account,
    DependencyCycleError,
    Module,
    ModulesGraph,
    Platform,
    StackCoord,
)
from engine.workspace._errors import (
    DuplicateError,
    NotFoundError,
)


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


def _add_module(
    home: Path,
    dirname: str,
    code: str,
    upstreams: tuple[str, ...] = (),
) -> None:
    _dir = home / "modules" / dirname
    _dir.mkdir(parents=True)
    _text = f"module:\n  code: {code}\n"
    if upstreams:
        _text += f"  upstream_modules: [{', '.join(upstreams)}]\n"
    (_dir / "module.yml").write_text(_text, encoding="utf-8")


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
        assert _platform.accounts == []
        assert _platform.modules == []
        assert _platform.account_codes == []
        assert _platform.module_codes == []

    def test_missing_profile_raises(self, tmp_path: Path):
        (tmp_path / "platform").mkdir()
        with pytest.raises(ProfileError, match="File not found"):
            Platform(tmp_path / "platform")


class TestAccounts:
    def test_accounts(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "a1")
        _add_account(_home, "y", "a2")
        _accounts = Platform(_home).accounts
        assert {_a.code for _a in _accounts} == {"a1", "a2"}
        assert all(isinstance(_a, Account) for _a in _accounts)

    def test_accounts_share_instances_with_get_account(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "a1")
        _platform = Platform(_home)
        assert _platform.accounts == [_platform.get_account("a1")]

    def test_account_codes(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "a1")
        _add_account(_home, "y", "a2")
        assert sorted(Platform(_home).account_codes) == ["a1", "a2"]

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
        assert [_a.code for _a in Platform(_home).accounts] == ["a1"]


class TestModules:
    def test_modules(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "x", "m1")
        _add_module(_home, "y", "m2")
        _modules = Platform(_home).modules
        assert {_m.code for _m in _modules} == {"m1", "m2"}
        assert all(isinstance(_m, Module) for _m in _modules)

    def test_modules_share_instances_with_get_module(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "x", "m1")
        _platform = Platform(_home)
        assert _platform.modules == [_platform.get_module("m1")]

    def test_module_codes(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "x", "m1")
        _add_module(_home, "y", "m2")
        assert sorted(Platform(_home).module_codes) == ["m1", "m2"]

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


class TestStackCoords:
    def test_empty_platform_has_no_stacks(self, tmp_path: Path):
        _platform = Platform(_make_platform(tmp_path))
        assert _platform.stackcoords == []
        assert _platform.stacknames == []

    def test_one_stack_per_account_and_module(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "a1")
        _add_account(_home, "y", "a2")
        _add_module(_home, "m", "m1")
        _add_module(_home, "n", "m2")
        _coords = Platform(_home).stackcoords
        assert {(_c.platform, _c.account, _c.module) for _c in _coords} == {
            ("snt", "a1", "m1"),
            ("snt", "a1", "m2"),
            ("snt", "a2", "m1"),
            ("snt", "a2", "m2"),
        }

    def test_keyed_by_stackname(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "a1")
        _add_module(_home, "m", "m1")
        _platform = Platform(_home)
        assert _platform.stacknames == ["snt-a1-m1-stack"]

    def test_get_stackcoord(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "a1")
        _add_module(_home, "m", "m1")
        _coord = Platform(_home).get_stackcoord("snt-a1-m1-stack")
        assert _coord == StackCoord(platform="snt", account="a1", module="m1")

    def test_get_stackcoord_not_found(self, tmp_path: Path):
        _platform = Platform(_make_platform(tmp_path))
        with pytest.raises(NotFoundError, match="Stack.*nope"):
            _platform.get_stackcoord("nope")

    def test_duplicate_stackname_raises(self, tmp_path: Path):
        # account `a-b` + module `c` and account `a` + module `b-c` both give `snt-a-b-c-stack`
        _home = _make_platform(tmp_path)
        _add_account(_home, "x", "a-b")
        _add_account(_home, "y", "a")
        _add_module(_home, "m", "c")
        _add_module(_home, "n", "b-c")
        with pytest.raises(DuplicateError, match="Duplicate stack name.*snt-a-b-c-stack"):
            Platform(_home)


class TestModulesGraph:
    def test_graph_built_from_modules(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "net", "network")
        _add_module(_home, "app", "app", upstreams=("network",))
        _graph = Platform(_home)._modules_graph
        assert isinstance(_graph, ModulesGraph)
        assert [_m.code for _m in _graph.order(["app"])] == ["network", "app"]

    def test_empty_platform_has_empty_graph(self, tmp_path: Path):
        _graph = Platform(_make_platform(tmp_path))._modules_graph
        assert _graph.order([]) == []

    def test_graph_shares_module_instances(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "x", "m1")
        _platform = Platform(_home)
        assert _platform._modules_graph.get("m1") is _platform.get_module("m1")

    def test_unknown_upstream_raises(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "app", "app", upstreams=("ghost",))
        with pytest.raises(NotFoundError, match="'app'.*'ghost'"):
            Platform(_home)

    def test_cycle_raises(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "a", "a", upstreams=("b",))
        _add_module(_home, "b", "b", upstreams=("a",))
        with pytest.raises(DependencyCycleError, match="cycle"):
            Platform(_home)

    def test_destroy_order_is_reversed(self, tmp_path: Path):
        _home = _make_platform(tmp_path)
        _add_module(_home, "net", "network")
        _add_module(_home, "sto", "storage", upstreams=("network",))
        _add_module(_home, "app", "app", upstreams=("storage",))
        _graph = Platform(_home)._modules_graph
        _codes = [_m.code for _m in _graph.order(["network"], reverse=True)]
        assert _codes == ["app", "storage", "network"]

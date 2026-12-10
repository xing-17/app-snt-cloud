from __future__ import annotations

import time
from datetime import timedelta
from pathlib import Path

import pytest

from engine.package.item import (
    BasePackageItem,
    GithubRepo,
    PackageItemKey,
    PackageItemKind,
    PYPICode,
    PYPIWheel,
)
from engine.package.store.store import PackageStore


class _Fetch:
    """Network-free `fetch` shared by every kind; records calls and can be made to fail."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail: bool = False

    def __call__(self, item: BasePackageItem, dest: Path) -> dict:
        self.calls.append(str(item.key))
        (dest / "data.txt").write_text(f"{item.key}|{getattr(item, 'version', None)}")
        if self.fail:
            raise RuntimeError("boom")
        return {"version": getattr(item, "version", None) or "9.9"}


@pytest.fixture
def fetch(monkeypatch: pytest.MonkeyPatch) -> _Fetch:
    _fetch = _Fetch()
    for _cls in (GithubRepo, PYPICode, PYPIWheel):
        monkeypatch.setattr(_cls, "fetch", lambda self, dest: _fetch(self, dest))
    return _fetch


@pytest.fixture
def store(tmp_path: Path, fetch: _Fetch) -> PackageStore:
    return PackageStore(tmp_path / "store")


def _code(name: str = "demo", version: str | None = None) -> PYPICode:
    return PYPICode(name=name, package="demo", version=version)


def _wheel(name: str = "demo-311") -> PYPIWheel:
    return PYPIWheel(name=name, package="demo", py_version="3.11", platform="any")


def _keys(items: list[BasePackageItem]) -> list[str]:
    return [str(_i.key) for _i in items]


def _leftovers(store: PackageStore) -> list[str]:
    return sorted(_p.name for _p in store.path.rglob("*") if _p.name.startswith((".tmp-", ".old-")))


def _metafile(store: PackageStore, key: str) -> Path:
    _kind, _name = key.split("/")
    return store.path / _kind / _name / store.metafile


class TestLoad:
    def test_default_path_is_app_root_store_package(self):
        _root: Path = Path(__file__).resolve().parents[4]
        assert PackageStore.default_path == _root / ".store" / "package"
        assert (_root / "engine").is_dir()

    def test_load_returns_cached_instance(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(PackageStore, "default_path", tmp_path / ".store" / "package")
        PackageStore.load.__func__.cache_clear()
        try:
            _a = PackageStore.load()
            _b = PackageStore.load()
        finally:
            PackageStore.load.__func__.cache_clear()
        assert _a is _b
        assert _a.path == (tmp_path / ".store" / "package").resolve()
        assert _a.path.is_dir()


class TestInit:
    def test_creates_missing_root(self, tmp_path: Path):
        _store = PackageStore(tmp_path / "a" / "b")
        assert _store.path.is_dir()

    def test_accepts_str(self, tmp_path: Path):
        assert PackageStore(str(tmp_path / "s")).path == (tmp_path / "s").resolve()


class TestAdd:
    def test_fetches_and_registers(self, store: PackageStore, fetch: _Fetch):
        _item = _code(version="1.0")
        assert store.add(_item) == _item
        assert fetch.calls == ["pypi_code/demo"]
        assert store.has("pypi_code/demo")
        _content = store.resolve("pypi_code/demo")
        assert (_content / "data.txt").read_text() == "pypi_code/demo|1.0"

    def test_records_description_resolved_and_time(self, store: PackageStore):
        store.add(_code())
        _meta = store.metadata("pypi_code/demo")
        assert _meta.package == _code()
        assert _meta.resolved == {"version": "9.9"}
        assert _meta.fetched_at.utcoffset() == timedelta(0)

    def test_accepts_mapping(self, store: PackageStore):
        _item = store.add({"kind": "PYPI_CODE", "name": "demo", "package": "demo"})
        assert isinstance(_item, PYPICode)
        assert store.has(_item.key)

    @pytest.mark.parametrize(
        "value",
        [{"name": "x", "package": "x"}, {"kind": "nope", "name": "x"}, {"kind": "pypi_code"}],
    )
    def test_invalid_mapping(self, store: PackageStore, value: dict):
        with pytest.raises(ValueError):
            store.add(value)
        assert store.list() == []

    def test_identical_item_is_not_fetched_again(self, store: PackageStore, fetch: _Fetch):
        store.add(_code())
        _again = store.add(_code())
        assert _again == _code()
        assert fetch.calls == ["pypi_code/demo"]

    def test_different_item_under_same_key_is_rejected(self, store: PackageStore, fetch: _Fetch):
        store.add(_code(version="1.0"))
        with pytest.raises(ValueError, match="already exists differently"):
            store.add(_code(version="2.0"))
        assert store.get("pypi_code/demo") == _code(version="1.0")
        assert len(fetch.calls) == 1

    def test_overwrite_replaces(self, store: PackageStore):
        store.add(_code(version="1.0"))
        store.add(_code(version="2.0"), overwrite=True)
        assert store.get("pypi_code/demo") == _code(version="2.0")
        assert (store.resolve("pypi_code/demo") / "data.txt").read_text().endswith("|2.0")
        assert _leftovers(store) == []

    def test_overwrite_of_identical_item_fetches_again(self, store: PackageStore, fetch: _Fetch):
        store.add(_code())
        store.add(_code(), overwrite=True)
        assert len(fetch.calls) == 2

    def test_overwrite_repairs_damaged_metafile(self, store: PackageStore):
        store.add(_code())
        _metafile(store, "pypi_code/demo").write_text("{broken")
        with pytest.raises(ValueError, match="Unreadable metafile"):
            store.add(_code())
        store.add(_code(), overwrite=True)
        assert store.get("pypi_code/demo") == _code()

    def test_failed_fetch_leaves_nothing(self, store: PackageStore, fetch: _Fetch):
        fetch.fail = True
        with pytest.raises(RuntimeError, match="boom"):
            store.add(_code())
        assert not store.has("pypi_code/demo")
        assert store.list() == []
        assert _leftovers(store) == []
        assert not (store.path / "pypi_code" / "demo").exists()

    def test_failed_overwrite_keeps_the_old_item(self, store: PackageStore, fetch: _Fetch):
        store.add(_code(version="1.0"))
        fetch.fail = True
        with pytest.raises(RuntimeError, match="boom"):
            store.add(_code(version="2.0"), overwrite=True)
        assert store.get("pypi_code/demo") == _code(version="1.0")
        assert (store.resolve("pypi_code/demo") / "data.txt").read_text().endswith("|1.0")
        assert _leftovers(store) == []

    def test_failed_swap_restores_the_old_item(
        self, store: PackageStore, monkeypatch: pytest.MonkeyPatch
    ):
        store.add(_code(version="1.0"))
        _rename = Path.rename

        def _failing(self: Path, target):
            if self.name.startswith(".tmp-"):
                raise OSError("disk gone")
            return _rename(self, target)

        with monkeypatch.context() as _ctx:
            _ctx.setattr(Path, "rename", _failing)
            with pytest.raises(OSError, match="disk gone"):
                store.add(_code(version="2.0"), overwrite=True)

        assert store.get("pypi_code/demo") == _code(version="1.0")
        assert (store.resolve("pypi_code/demo") / "data.txt").read_text().endswith("|1.0")
        assert _leftovers(store) == []

    def test_same_name_in_another_kind_is_a_different_item(self, store: PackageStore):
        store.add(_code("x"))
        store.add(_wheel("x"))
        assert store.has("pypi_code/x")
        assert store.has("pypi_wheel/x")


class TestGet:
    def test_by_key_object_and_string(self, store: PackageStore):
        store.add(_code())
        assert store.get(PackageItemKey(kind="pypi_code", name="demo")) == _code()
        assert store.get("pypi_code/demo") == _code()
        assert store.get("pypi_code:demo") == _code()

    def test_missing(self, store: PackageStore):
        with pytest.raises(KeyError):
            store.get("pypi_code/none")
        with pytest.raises(KeyError):
            store.metadata("pypi_code/none")

    def test_returns_the_concrete_class(self, store: PackageStore):
        store.add(_wheel())
        assert isinstance(store.get("pypi_wheel/demo-311"), PYPIWheel)

    def test_unreadable_metafile(self, store: PackageStore):
        store.add(_code())
        _metafile(store, "pypi_code/demo").write_text("not json")
        with pytest.raises(ValueError, match="Unreadable metafile"):
            store.get("pypi_code/demo")

    def test_metafile_of_another_item(self, store: PackageStore):
        store.add(_code("a"))
        _dst = store.path / "pypi_code" / "b"
        _dst.mkdir()
        (_dst / store.metafile).write_text(_metafile(store, "pypi_code/a").read_text())
        with pytest.raises(ValueError, match="describes pypi_code/a"):
            store.get("pypi_code/b")

    @pytest.mark.parametrize(
        "key", ["", "demo", "pypi_code/", "nope/demo", "a/b/c", "pypi_code/../x"]
    )
    def test_invalid_key_string(self, store: PackageStore, key: str):
        with pytest.raises(ValueError):
            store.get(key)

    @pytest.mark.parametrize("key", [None, 1, b"pypi_code/demo"])
    def test_invalid_key_type(self, store: PackageStore, key):
        with pytest.raises(ValueError, match="Invalid package key"):
            store.get(key)


class TestHas:
    def test_has(self, store: PackageStore):
        assert not store.has("pypi_code/demo")
        store.add(_code())
        assert store.has("pypi_code/demo")
        assert store.has(PackageItemKey(kind=PackageItemKind.PYPI_CODE, name="demo"))

    def test_directory_without_metafile_is_not_an_item(self, store: PackageStore):
        (store.path / "pypi_code" / "demo").mkdir(parents=True)
        assert not store.has("pypi_code/demo")

    def test_has_does_not_read_the_metafile(self, store: PackageStore):
        store.add(_code())
        _metafile(store, "pypi_code/demo").write_text("not json")
        assert store.has("pypi_code/demo")


class TestList:
    def test_empty(self, store: PackageStore):
        assert store.list() == []

    def test_all_kinds_ordered_by_kind_then_name(self, store: PackageStore):
        store.add(_code("b"))
        store.add(_wheel("b"))
        store.add(_code("a"))
        assert _keys(store.list()) == ["pypi_wheel/b", "pypi_code/a", "pypi_code/b"]

    def test_filter_by_kind(self, store: PackageStore):
        store.add(_code("a"))
        store.add(_wheel("w"))
        assert _keys(store.list("pypi_wheel")) == ["pypi_wheel/w"]
        assert _keys(store.list(PackageItemKind.PYPI_CODE)) == ["pypi_code/a"]
        assert _keys(store.list("PYPI_CODE")) == ["pypi_code/a"]
        assert store.list("github_repo") == []

    def test_unknown_kind(self, store: PackageStore):
        with pytest.raises(ValueError, match="Unknown package item kind"):
            store.list("nope")

    def test_skips_in_flight_incomplete_and_invalid_entries(self, store: PackageStore):
        store.add(_code("ok"))
        _kind_dir = store.path / "pypi_code"
        (_kind_dir / ".tmp-abc").mkdir()
        (_kind_dir / "no-metafile").mkdir()
        (_kind_dir / "bad name").mkdir()
        (_kind_dir / "a-file").write_text("x")
        assert _keys(store.list()) == ["pypi_code/ok"]

    def test_damaged_item_does_not_hide_the_others(self, store: PackageStore):
        store.add(_code("a"))
        store.add(_code("b"))
        _metafile(store, "pypi_code/a").write_text("{")
        assert _keys(store.list()) == ["pypi_code/b"]

    def test_ignores_unrelated_top_level_entries(self, store: PackageStore):
        (store.path / "stray").mkdir()
        (store.path / "stray.txt").write_text("x")
        store.add(_code())
        assert len(store.list()) == 1


class TestResolve:
    def test_returns_the_content_directory(self, store: PackageStore):
        store.add(_code())
        _path = store.resolve("pypi_code/demo")
        assert _path == store.path / "pypi_code" / "demo" / PackageStore.dirname
        assert _path.is_dir()

    def test_missing(self, store: PackageStore):
        with pytest.raises(KeyError):
            store.resolve("pypi_code/demo")

    def test_unreadable_metafile(self, store: PackageStore):
        store.add(_code())
        _metafile(store, "pypi_code/demo").write_text("{")
        with pytest.raises(ValueError):
            store.resolve("pypi_code/demo")


class TestRemove:
    def test_removes_everything_of_the_item(self, store: PackageStore):
        store.add(_code())
        store.remove("pypi_code/demo")
        assert not store.has("pypi_code/demo")
        assert not (store.path / "pypi_code" / "demo").exists()

    def test_missing(self, store: PackageStore):
        with pytest.raises(KeyError):
            store.remove("pypi_code/demo")

    def test_keeps_the_others(self, store: PackageStore):
        store.add(_code("a"))
        store.add(_code("b"))
        store.remove("pypi_code/a")
        assert _keys(store.list()) == ["pypi_code/b"]

    def test_can_be_added_again(self, store: PackageStore, fetch: _Fetch):
        store.add(_code(version="1.0"))
        store.remove("pypi_code/demo")
        store.add(_code(version="2.0"))
        assert store.get("pypi_code/demo") == _code(version="2.0")
        assert len(fetch.calls) == 2

    def test_removes_a_damaged_item(self, store: PackageStore):
        store.add(_code())
        _metafile(store, "pypi_code/demo").write_text("{")
        store.remove("pypi_code/demo")
        assert not store.has("pypi_code/demo")


class TestPerformance:
    # Bounds are ~20x above measured times; they only catch accidental O(n^2) or per-call I/O blowups
    _count = 300

    @pytest.fixture
    def filled(self, store: PackageStore) -> PackageStore:
        for _i in range(self._count):
            store.add(_code(f"p{_i}"))
        return store

    def test_list_scales_linearly(self, filled: PackageStore):
        _start = time.perf_counter()
        _items = filled.list()
        _elapsed = time.perf_counter() - _start
        assert len(_items) == self._count
        assert _elapsed < 1.0

    def test_lookups_are_cheap(self, filled: PackageStore):
        _start = time.perf_counter()
        for _i in range(self._count):
            _key = f"pypi_code/p{_i}"
            assert filled.has(_key)
            filled.get(_key)
            filled.resolve(_key)
        assert time.perf_counter() - _start < 1.0

    def test_adding_an_existing_item_does_not_fetch(self, filled: PackageStore, fetch: _Fetch):
        _before = len(fetch.calls)
        for _i in range(self._count):
            filled.add(_code(f"p{_i}"))
        assert len(fetch.calls) == _before

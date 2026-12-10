from __future__ import annotations

from pathlib import Path

import pytest

from engine import PackageItemFactory, PackageStore, PYPICode
from engine.package.item.tests._helpers import core_metadata, fake_download, make_targz
from engine.util.pip import IPip

_ITEM = {"kind": "pypi_code", "name": "demo", "package": "demo", "version": "1.2.3"}


def _sdist(version: str = "1.2.3", body: str = "print('hi')") -> bytes:
    return make_targz(
        {
            f"demo-{version}/PKG-INFO": core_metadata("demo", version),
            f"demo-{version}/demo.py": body,
        }
    )


@pytest.fixture
def store(tmp_path: Path) -> PackageStore:
    return PackageStore(tmp_path / "store")


class TestFetchAndStore:
    def test_mapping_to_unpacked_source(self, store: PackageStore, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.2.3.tar.gz": _sdist()}))
        _item = store.add(_ITEM)
        assert isinstance(_item, PYPICode)
        assert store.has("pypi_code/demo")
        assert store.metadata("pypi_code/demo").resolved["filename"] == "demo-1.2.3.tar.gz"
        assert (store.resolve("pypi_code/demo") / "demo.py").read_text() == "print('hi')"

    def test_another_store_on_the_same_path_sees_it(
        self, store: PackageStore, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.2.3.tar.gz": _sdist()}))
        store.add(_ITEM)
        _again = PackageStore(store.path)
        assert _again.list("pypi_code") == [PackageItemFactory.from_mapping(_ITEM)]
        assert _again.get("pypi_code/demo").key == store.get("pypi_code/demo").key

    def test_same_item_is_not_fetched_twice(
        self, store: PackageStore, monkeypatch: pytest.MonkeyPatch
    ):
        _calls: list = []
        monkeypatch.setattr(
            IPip, "download", fake_download({"demo-1.2.3.tar.gz": _sdist()}, _calls)
        )
        store.add(_ITEM)
        store.add(PackageItemFactory.from_mapping(_ITEM))
        assert len(_calls) == 1


class TestReplace:
    def test_different_item_under_the_same_key_needs_overwrite(
        self, store: PackageStore, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.2.3.tar.gz": _sdist()}))
        store.add(_ITEM)
        with pytest.raises(ValueError, match="already exists differently"):
            store.add({**_ITEM, "version": "2.0"})

        monkeypatch.setattr(
            IPip, "download", fake_download({"demo-2.0.tar.gz": _sdist("2.0", "print('v2')")})
        )
        store.add({**_ITEM, "version": "2.0"}, overwrite=True)
        assert store.metadata("pypi_code/demo").resolved["version"] == "2.0"
        assert (store.resolve("pypi_code/demo") / "demo.py").read_text() == "print('v2')"

    def test_failed_fetch_leaves_nothing_behind(
        self, store: PackageStore, monkeypatch: pytest.MonkeyPatch
    ):
        def _broken(*_args, **_kwargs):
            raise RuntimeError("index unreachable")

        monkeypatch.setattr(IPip, "download", _broken)
        with pytest.raises(RuntimeError, match="unreachable"):
            store.add(_ITEM)
        assert not store.has("pypi_code/demo")
        assert list((store.path / "pypi_code").iterdir()) == []

    def test_failed_overwrite_keeps_the_old_item(
        self, store: PackageStore, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.2.3.tar.gz": _sdist()}))
        store.add(_ITEM)

        def _broken(*_args, **_kwargs):
            raise RuntimeError("index unreachable")

        monkeypatch.setattr(IPip, "download", _broken)
        with pytest.raises(RuntimeError):
            store.add({**_ITEM, "version": "2.0"}, overwrite=True)
        assert store.metadata("pypi_code/demo").resolved["version"] == "1.2.3"
        assert (store.resolve("pypi_code/demo") / "demo.py").is_file()


class TestRemove:
    def test_removed_item_is_gone_for_every_store(
        self, store: PackageStore, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.2.3.tar.gz": _sdist()}))
        store.add(_ITEM)
        store.remove("pypi_code/demo")
        assert not PackageStore(store.path).has("pypi_code/demo")
        with pytest.raises(KeyError):
            store.resolve("pypi_code/demo")

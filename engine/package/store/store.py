from __future__ import annotations

import shutil
import tempfile
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any, ClassVar

from engine.package.item import (
    BasePackageItem,
    PackageItemFactory,
    PackageItemKey,
    PackageItemKind,
)
from engine.util.path import IPath
from engine.util.time import ITime

from ._metadata import PackageMetadata


class PackageStore:
    """
    Registry of fetched package items under one root directory.

    Layout: `<path>/<kind>/<name>/` holding the `metafile` and the fetched files
    in `dirname`. An item exists in the store once its fetch has completed, i.e.
    its metafile is present. The store knows nothing about targets: a wheel
    carries its own `py_version` and `platform`, so its name should include them.

    Attributes:
    ----------
        path (Path):
            Root directory

    Args:
    ----------
        path (str | Path):
            Root directory; created when missing

    Methods:
    ----------
        add (BasePackageItem, overwrite: bool = False):
            fetches an item into the store; an identical one already there is
            returned as is, a different one under the same key raises `ValueError`
            `overwrite` allows replacing an existing item with a new one
        get (BasePackageItem):
            the description an item was added with; raises `KeyError` when missing
            and `ValueError` when the metafile is unreadable or belongs elsewhere
        metadata (PackageMetadata):
            the description plus what the fetch resolved; same errors as `get`
        has (bool):
            whether the item was fetched
        list (list[BasePackageItem]):
            fetched items, optionally of one kind
        resolve (Path):
            directory holding the fetched files, no network
        remove (None):
            deletes a fetched item; raises `KeyError` when missing

        load (PackageStore):
            the shared store at `<app root>/.store/package`, cached; the location
            is fixed. Constructing with a path is for tests only

    A key is a `PackageItemKey` or its string form, e.g. `pypi_code/demo`.

    Example:
    ----------
        ```python
        from engine.package.store import PackageStore

        _store = PackageStore.load()

        # Fetch an item; a mapping is built into the item of its `kind`
        _item = _store.add({"kind": "pypi_code", "name": "demo", "package": "requests", "version": "2.32.3"})

        _store.has("pypi_code/demo")  # True
        _store.metadata("pypi_code/demo").resolved["filename"]  # e.g. requests-2.32.3.tar.gz
        _src = _store.resolve("pypi_code/demo")  # directory holding the unpacked source

        # Replace the item with a different one under the same key
        _store.add({"kind": "pypi_code", "name": "demo", "package": "requests"}, overwrite=True)

        _store.list("pypi_code")  # [PYPICode(name="demo", ...)]
        _store.remove("pypi_code/demo")
        ```

    """

    metafile: ClassVar[str] = ".metafile.json"
    dirname: ClassVar[str] = ".package"

    # This file is engine/package/store/store.py, so the app root is three levels above
    default_path: ClassVar[Path] = Path(__file__).resolve().parents[3] / ".store" / "package"

    def __init__(
        self,
        path: str | Path,
    ):
        self.path: Path = IPath.resolve_dir(
            path=path,
            ensure=True,
        )

    @classmethod
    @cache
    def load(cls) -> PackageStore:
        return cls(cls.default_path)

    def add(
        self,
        value: BasePackageItem | Mapping[str, Any],
        overwrite: bool = False,
    ) -> BasePackageItem:
        if isinstance(value, BasePackageItem):
            _item: BasePackageItem = value
        else:
            _item = PackageItemFactory.from_mapping(value)

        if self.has(_item.key):
            # Replacing must work even when the stored metafile is damaged
            if overwrite:
                self._materialize(_item)
                return _item
            _existing: BasePackageItem = self.get(_item.key)
            if _existing != _item:
                _msg: str = f"Package {_item.key} already exists differently"
                raise ValueError(_msg)
            return _existing

        self._materialize(_item)
        return _item

    def get(
        self,
        key: PackageItemKey | str,
    ) -> BasePackageItem:
        return self.metadata(key).package

    def metadata(
        self,
        key: PackageItemKey | str,
    ) -> PackageMetadata:
        _key: PackageItemKey = self._ensure_key(key)
        _file: Path = self._metafile_of(_key)
        if not _file.is_file():
            raise KeyError(str(_key))

        _meta: PackageMetadata = PackageMetadata.read(_file)

        # The directory is addressed by the key
        # so a copied one must not answer for another
        if _meta.package.key != _key:
            _msg: str = f"Metafile {_file} describes {_meta.package.key}"
            raise ValueError(_msg)
        return _meta

    def has(
        self,
        key: PackageItemKey | str,
    ) -> bool:
        _key: PackageItemKey = self._ensure_key(key)
        return self._metafile_of(_key).is_file()

    def list(
        self,
        kind: PackageItemKind | str | None = None,
    ) -> list[BasePackageItem]:
        if kind is None:
            _kinds: list[PackageItemKind] = list(PackageItemKind)
        else:
            _kinds = [PackageItemKind.from_string(kind)]

        _result: list[BasePackageItem] = []
        for _kind in _kinds:
            _dir: Path = self.path / _kind.value
            if not _dir.is_dir():
                continue
            for _child in sorted(_dir.iterdir()):
                # Hidden entries are in-flight `.tmp-*` builds
                if _child.name.startswith("."):
                    continue
                try:
                    _key = PackageItemKey(kind=_kind, name=_child.name)
                except ValueError:
                    continue
                try:
                    _result.append(self.get(_key))
                except KeyError:
                    # No metafile: the directory is not an item
                    continue
                except ValueError:
                    # One damaged item must not hide the others
                    continue
        return _result

    def resolve(
        self,
        key: PackageItemKey | str,
    ) -> Path:
        _key: PackageItemKey = self._ensure_key(key)
        self.metadata(_key)
        return _key.locate(self.path) / self.dirname

    def remove(
        self,
        key: PackageItemKey | str,
    ) -> None:
        _key: PackageItemKey = self._ensure_key(key)
        if not self.has(_key):
            raise KeyError(str(_key))
        shutil.rmtree(_key.locate(self.path))

    def _ensure_key(
        self,
        key: PackageItemKey | str,
    ) -> PackageItemKey:
        if isinstance(key, PackageItemKey):
            return key
        if not isinstance(key, str):
            raise ValueError(f"Invalid package key: {key!r}")
        return PackageItemKey.from_string(key)

    def _metafile_of(
        self,
        key: PackageItemKey,
    ) -> Path:
        return key.locate(self.path) / self.metafile

    def _materialize(
        self,
        item: BasePackageItem,
    ) -> None:
        _path: Path = item.key.locate(self.path)

        # Build beside the target so a failed fetch never leaves a partial directory
        _parent: Path = IPath.resolve_dir(_path.parent, ensure=True)
        _tmp: Path = Path(tempfile.mkdtemp(prefix=".tmp-", dir=_parent))
        _parked: Path | None = None
        _committed: bool = False
        try:
            _content: Path = _tmp / self.dirname
            _content.mkdir()
            _resolved: dict[str, Any] = item.fetch(_content)
            _meta: PackageMetadata = PackageMetadata(
                package=item,
                resolved=_resolved,
                fetched_at=ITime.current_datetime("UTC"),
            )
            _meta.write(_tmp / self.metafile)
            if _path.exists():
                # Park the old one so a failed rename can restore it
                _old: Path = _parent / f".old-{_tmp.name}"
                _path.rename(_old)
                _parked = _old
            _tmp.rename(_path)
            _committed = True
        finally:
            # Clean up temporary and parked directories
            if _parked is not None:
                if _committed:
                    shutil.rmtree(_parked, ignore_errors=True)
                else:
                    _parked.rename(_path)
            shutil.rmtree(_tmp, ignore_errors=True)

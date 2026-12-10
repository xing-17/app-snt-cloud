from __future__ import annotations

import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Literal

from packaging.utils import InvalidSdistFilename, parse_sdist_filename
from packaging.version import Version
from pydantic import Field

from engine.util.path import IPath
from engine.util.pip import IPip

from ._common import BasePackageItem
from ._kind import PackageItemKind
from ._pypi import PYPIVersionField, ensure_distribution, read_core_metadata


class PYPICode(BasePackageItem):
    """
    Source distribution of a PyPI package, unpacked.

    Args:
    ----------
        name (str):
            Unique within its kind
        package (str):
            Distribution name on the index
        version (str | None):
            Exact version; the latest when omitted, and the one fetched is returned by `fetch`

    Methods:
    ----------
        fetch (dict):
            unpacks the source tree into `dest`, without the archive's top-level directory,
            and returns `{"version": ..., "filename": ..., "requires_python": ..., "requires_dist": ...}`;
            name, version and requirements come from the sdist's `PKG-INFO`, falling back to
            the filename for name and version when there is none. Raises `RuntimeError` when
            the archive is not the requested distribution

    Example:
    ----------
        ```python
        from pathlib import Path

        from engine.package.item.pypi_code import PYPICode

        _item = PYPICode(name="requests", package="requests", version="2.32.3")
        _latest = PYPICode(name="requests-latest", package="requests")  # latest version

        # Fetch into an existing empty directory
        _facts = _item.fetch(Path("/tmp/requests"))
        # {"version": "2.32.3", "filename": "requests-2.32.3.tar.gz",
        #  "requires_python": ">=3.8", "requires_dist": ["charset_normalizer<4,>=2", ...]}

        # Build from a mapping, e.g. loaded from a config file
        PYPICode.from_mapping({"kind": "pypi_code", "name": "demo", "package": "requests"})
        ```

    """

    kind: Literal[PackageItemKind.PYPI_CODE] = PackageItemKind.PYPI_CODE

    package: str = Field(
        ...,
        pattern=IPip.package_pattern,
        description="Distribution name on the index",
    )
    version: PYPIVersionField | None = Field(
        None,
        description="Exact version; the latest when omitted",
    )

    def fetch(
        self,
        dest: Path,
    ) -> dict:
        with tempfile.TemporaryDirectory() as _tmp:
            _download: Path = IPath.resolve_dir(
                path=Path(_tmp) / "download",
                ensure=True,
            )
            _archives: list[Path] = IPip.download(
                path=_download,
                package=self.package,
                version=self.version,
                flags=["--no-binary=:all:"],
            )
            if len(_archives) != 1:
                _names: list[str] = [_p.name for _p in _archives]
                _msg: str = f"Expected one sdist for {self.package}, got: {_names}"
                raise RuntimeError(_msg)

            _archive: Path = _archives[0]
            _extract: Path = Path(_tmp) / "extract"
            self._extract(_archive, _extract)

            _tops: list[Path] = list(_extract.iterdir())
            if len(_tops) == 1 and _tops[0].is_dir():
                _top: Path = _tops[0]
            else:
                _top: Path = _extract

            _name, _version, _facts = self._read_identity(_archive, _top)
            ensure_distribution(self.package, self.version, _name, _version)

            for _item in _top.iterdir():
                shutil.move(str(_item), dest / _item.name)

        return {
            "version": str(_version),
            "filename": _archive.name,
            **_facts,
        }

    def _read_identity(
        self,
        archive: Path,
        top: Path,
    ) -> tuple[str, Version, dict]:
        _pkg_info: Path = top / "PKG-INFO"
        if _pkg_info.is_file():
            return read_core_metadata(_pkg_info.read_text(encoding="utf-8"), self.package)

        # Not every sdist ships PKG-INFO; the filename still names the distribution
        try:
            _name, _version = parse_sdist_filename(archive.name)
        except InvalidSdistFilename as _err:
            _msg: str = (
                f"No PKG-INFO in the sdist of {self.package}, unparsable filename {archive.name}"
            )
            raise RuntimeError(_msg) from _err
        return _name, _version, {"requires_python": None, "requires_dist": []}

    def _extract(
        self,
        archive: Path,
        dest: Path,
    ) -> None:
        IPath.resolve_dir(dest, ensure=True)
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as _zip:
                _zip.extractall(dest)  # noqa: S202  # zipfile strips absolute and `..` members
        else:
            with tarfile.open(archive) as _tar:
                _tar.extractall(dest, filter="data")  # noqa: S202  # the data filter blocks traversal

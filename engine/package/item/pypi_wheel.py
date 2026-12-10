from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Literal

from packaging.utils import InvalidWheelFilename, parse_wheel_filename
from packaging.version import Version
from pydantic import Field

from engine.util.pip import IPip

from ._common import BasePackageItem
from ._kind import PackageItemKind
from ._pypi import PYPIVersionField, ensure_distribution, read_core_metadata


class PYPIWheel(BasePackageItem):
    """
    Wheel of a PyPI package for one target interpreter and platform.

    The target is explicit so the result never depends on the machine fetching it.

    Args:
    ----------
        name (str):
            Unique within its kind; should include the target, since the same
            package is a different item for another interpreter or platform
        package (str):
            Distribution name on the index
        version (str | None):
            Exact version; the latest when omitted, and the one fetched is returned by `fetch`
        py_version (str):
            Target Python, e.g. `3.11`
        platform (str):
            Target pip platform tag, e.g. `manylinux2014_x86_64`

    Methods:
    ----------
        fetch (dict):
            writes the single `.whl` file into `dest` and returns
            `{"version": ..., "filename": ..., "requires_python": ..., "requires_dist": ...}`;
            the version comes from the filename, the requirements from the wheel's `METADATA`.
            Raises `RuntimeError` when the wheel is not the requested distribution

    Example:
    ----------
        ```python
        from pathlib import Path

        from engine.package.item.pypi_wheel import PYPIWheel

        # The target is part of the name: the same package differs per interpreter and platform
        _item = PYPIWheel(
            name="numpy-py311-linux",
            package="numpy",
            version="2.1.0",
            py_version="3.11",
            platform="manylinux2014_x86_64",
        )

        # Fetch into an existing empty directory; the wheel is written as a single file
        _facts = _item.fetch(Path("/tmp/numpy"))
        # {"version": "2.1.0", "filename": "numpy-2.1.0-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
        #  "requires_python": ">=3.10", "requires_dist": []}

        # Malformed targets are rejected
        PYPIWheel(name="x", package="numpy", py_version="3", platform="linux")  # ValidationError
        ```

    """

    kind: Literal[PackageItemKind.PYPI_WHEEL] = PackageItemKind.PYPI_WHEEL

    package: str = Field(
        ...,
        pattern=IPip.package_pattern,
        description="Distribution name on the index",
    )
    version: PYPIVersionField | None = Field(
        None,
        description="Exact version; the latest when omitted",
    )
    py_version: str = Field(
        ...,
        pattern=r"^\d+\.\d+$",
        description="Target Python, e.g. '3.11'",
    )
    platform: str = Field(
        ...,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._]*$",
        description="Target pip platform tag, e.g. 'manylinux2014_x86_64'",
    )

    def fetch(
        self,
        dest: Path,
    ) -> dict:
        with tempfile.TemporaryDirectory() as _tmp:
            _files: list[Path] = IPip.download(
                path=_tmp,
                package=self.package,
                version=self.version,
                flags=[
                    "--only-binary=:all:",
                    "--python-version",
                    self.py_version,
                    "--platform",
                    self.platform,
                ],
            )
            if len(_files) != 1:
                _names: list[str] = [_p.name for _p in _files]
                _msg: str = f"Expected one wheel for {self.package}, got: {_names}"
                raise RuntimeError(_msg)

            _wheel: Path = _files[0]
            _name, _version = self._parse_filename(_wheel)
            ensure_distribution(
                package=self.package,
                requested=self.version,
                name=_name,
                version=_version,
            )
            _facts: dict = self._read_facts(_wheel)
            shutil.move(
                src=str(_wheel),
                dst=str(dest / _wheel.name),
            )

        return {
            "version": str(_version),
            "filename": _wheel.name,
            **_facts,
        }

    def _parse_filename(
        self,
        file: Path,
    ) -> tuple[str, Version]:
        try:
            _name, _version, _, _ = parse_wheel_filename(file.name)
        except InvalidWheelFilename as _err:
            _msg: str = f"Failed to resolve wheel name from {file}: {_err}"
            raise RuntimeError(_msg) from _err
        return _name, _version

    def _read_facts(
        self,
        file: Path,
    ) -> dict:
        with zipfile.ZipFile(file) as _zip:
            _paths: list[str] = []
            for _n in _zip.namelist():
                if _n.count("/") == 1 and _n.endswith(".dist-info/METADATA"):
                    _paths.append(_n)

            if len(_paths) != 1:
                _msg: str = f"Expected one METADATA in {file.name}, got: {_paths}"
                raise RuntimeError(_msg)
            _text: str = _zip.read(_paths[0]).decode("utf-8")
        return read_core_metadata(
            text=_text,
            package=self.package,
        )[2]

from __future__ import annotations

import tarfile
import zipfile
from pathlib import Path

# Glue puts a `.zip` of `--extra-py-files` on the path, so `app` must be at its root
PACKAGE: str = "app"
_FIXED_TIME: tuple[int, int, int, int, int, int] = (1980, 1, 1, 0, 0, 0)


def _wanted(name: str) -> bool:
    _parts: list[str] = name.split("/")
    if _parts[0] != PACKAGE or "__pycache__" in _parts or "tests" in _parts:
        return False
    return not name.endswith(".pyc")


def zip_package(
    archive: Path,
    dest: Path,
) -> Path:
    """The `app` package of a source `.tar.gz` as a `.zip`, so the same tree always gives the same bytes."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    _files: dict[str, bytes] = {}
    with tarfile.open(archive, mode="r:gz") as _tar:
        for _member in _tar.getmembers():
            _name: str = _member.name.removeprefix("./")
            if not (_member.isreg() and _wanted(_name)):
                continue
            _file = _tar.extractfile(_member)
            if _file is not None:
                _files[_name] = _file.read()
    if not _files:
        _msg: str = f"No `{PACKAGE}/` package in {archive}"
        raise ValueError(_msg)

    with zipfile.ZipFile(dest, mode="w") as _zip:
        for _name in sorted(_files):
            _info = zipfile.ZipInfo(_name, date_time=_FIXED_TIME)
            _info.compress_type = zipfile.ZIP_DEFLATED
            _info.external_attr = 0o644 << 16
            _zip.writestr(_info, _files[_name])
    return dest

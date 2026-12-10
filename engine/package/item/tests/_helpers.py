from __future__ import annotations

import io
import tarfile
import zipfile
from pathlib import Path


def make_dest(path: Path) -> Path:
    """An empty directory to fetch into, as the store would provide."""
    _dest = path / "dest"
    _dest.mkdir()
    return _dest


def fake_download(files: dict[str, bytes], record: list | None = None):
    """Stand-in for `IPip.download` that writes `files` into `path`."""

    def _download(path, package, version=None, flags=None, timeout=None):
        if record is not None:
            record.append({"package": package, "version": version, "flags": flags})
        _dir = Path(path)
        _dir.mkdir(parents=True, exist_ok=True)
        for _name, _data in files.items():
            (_dir / _name).write_bytes(_data)
        return sorted(_p for _p in _dir.iterdir() if _p.is_file())

    return _download


def make_targz(members: dict[str, str], mode: str = "w:gz") -> bytes:
    _buf = io.BytesIO()
    with tarfile.open(fileobj=_buf, mode=mode) as _tar:
        for _name, _text in members.items():
            _data = _text.encode()
            _info = tarfile.TarInfo(_name)
            _info.size = len(_data)
            _tar.addfile(_info, io.BytesIO(_data))
    return _buf.getvalue()


def make_zip(members: dict[str, str]) -> bytes:
    _buf = io.BytesIO()
    with zipfile.ZipFile(_buf, "w") as _zip:
        for _name, _text in members.items():
            _zip.writestr(_name, _text)
    return _buf.getvalue()


def core_metadata(
    name: str = "demo",
    version: str = "1.0",
    requires_python: str | None = None,
    requires_dist: tuple[str, ...] = (),
) -> str:
    """A `PKG-INFO` or `METADATA` text."""
    _lines = ["Metadata-Version: 2.1", f"Name: {name}", f"Version: {version}"]
    if requires_python is not None:
        _lines.append(f"Requires-Python: {requires_python}")
    _lines.extend(f"Requires-Dist: {_r}" for _r in requires_dist)
    return "\n".join(_lines) + "\n\nlong description\n"


def make_wheel(
    name: str = "demo",
    version: str = "1.0",
    requires_python: str | None = None,
    requires_dist: tuple[str, ...] = (),
) -> bytes:
    _text = core_metadata(name, version, requires_python, requires_dist)
    return make_zip({f"{name}-{version}.dist-info/METADATA": _text})

from __future__ import annotations

import gzip
import hashlib
import tarfile
from dataclasses import dataclass
from pathlib import Path

from engine.package import GithubRepo, PackageStore


@dataclass(frozen=True)
class CodeArchive:
    """The source of one commit packed as a `.tar.gz`; `md5` is of the packed file."""

    repo: str
    sha: str
    path: Path
    md5: str


def pack(
    src: Path,
    dest: Path,
) -> None:
    """Pack `src` into `dest` so the same tree always gives the same bytes."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with (
        dest.open("wb") as _raw,
        gzip.GzipFile(fileobj=_raw, mode="wb", filename="", mtime=0) as _gz,
        tarfile.open(fileobj=_gz, mode="w") as _tar,
    ):
        for _path in sorted(src.rglob("*"), key=lambda _p: _p.relative_to(src).as_posix()):
            _info = _tar.gettarinfo(_path, arcname=_path.relative_to(src).as_posix())
            _info.uid = _info.gid = 0
            _info.uname = _info.gname = ""
            _info.mtime = 0
            if _info.isreg():
                with _path.open("rb") as _file:
                    _tar.addfile(_info, _file)
            else:
                _tar.addfile(_info)


def md5_of(
    path: Path,
) -> str:
    return hashlib.md5(
        path.read_bytes(),
        usedforsecurity=False,
    ).hexdigest()


def fetch_archive(
    url: str,
    ref: str,
) -> CodeArchive:
    """Fetch `ref` of the repository as it is now, never a cached one, and pack it."""
    _name: str = url.removesuffix(".git").rstrip("/").rsplit("/", 1)[-1]
    _store: PackageStore = PackageStore.load()
    _item = _store.add(GithubRepo(name=_name, url=url, ref=ref), overwrite=True)
    _sha: str = _store.metadata(_item.key).resolved["sha"]
    _dest: Path = _store.path.parent / "artifact" / "fortress" / f"{_name}.tar.gz"
    pack(_store.resolve(_item.key), _dest)
    return CodeArchive(repo=_name, sha=_sha, path=_dest, md5=md5_of(_dest))

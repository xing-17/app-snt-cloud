from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path


class IPath:
    """
    Path helpers: expand `~` and resolve to an absolute path.

    `resolve_file` and `resolve_dir` additionally support two opt-in flags,
    `check` and `ensure`; when both are set, `check` runs first and so raises
    before `ensure` can create anything.

    Methods:
    ----------
        is_file (Path):
            whether the resolved path is an existing file
        is_dir (Path):
            whether the resolved path is an existing directory
        resolve_file (Path, check=False, ensure=False):
            resolve a file path; `check=True` raises `FileNotFoundError`
            if it is not an existing file; `ensure=True` touches a missing
            file (the parent directory must already exist)
        resolve_dir (Path, check=False, ensure=False):
            resolve a directory path; `check=True` raises `FileNotFoundError`
            if it is not an existing directory; `ensure=True` creates a
            missing directory with its parents
        list_files (Path, recursive=False):
            sorted files under a directory; empty list if it is not a directory
        list_dirs (Path, recursive=False):
            sorted directories under a directory; empty list if it is not a directory

    """

    @staticmethod
    def is_file(path: str | Path) -> bool:
        return Path(path).expanduser().resolve().is_file()

    @staticmethod
    def is_dir(path: str | Path) -> bool:
        return Path(path).expanduser().resolve().is_dir()

    @staticmethod
    def resolve_file(
        path: str | Path,
        check: bool = False,
        ensure: bool = False,
    ) -> Path:
        _path: Path = Path(path).expanduser().resolve()
        if check and not _path.is_file():
            _msg: str = f"File not found: {_path}"
            raise FileNotFoundError(_msg)
        if ensure and not _path.exists():
            _path.touch()
        return _path

    @staticmethod
    def resolve_dir(
        path: str | Path,
        check: bool = False,
        ensure: bool = False,
    ) -> Path:
        _path: Path = Path(path).expanduser().resolve()
        if check and not _path.is_dir():
            _msg: str = f"Directory not found: {_path}"
            raise FileNotFoundError(_msg)
        if ensure and not _path.exists():
            _path.mkdir(
                parents=True,
                exist_ok=True,
            )
        return _path

    @staticmethod
    def list_files(
        path: str | Path,
        recursive: bool = False,
    ) -> list[Path]:
        _path: Path = IPath.resolve_dir(path)
        if not _path.is_dir():
            return []
        _itr: Iterator[Path] = _path.rglob("*") if recursive else _path.iterdir()
        _results: list[Path] = [p for p in _itr if p.is_file()]
        _results.sort()
        return _results

    @staticmethod
    def list_dirs(
        path: str | Path,
        recursive: bool = False,
    ) -> list[Path]:
        _path: Path = IPath.resolve_dir(path)
        if not _path.is_dir():
            return []
        _itr: Iterator[Path] = _path.rglob("*") if recursive else _path.iterdir()
        _results: list[Path] = [p for p in _itr if p.is_dir()]
        _results.sort()
        return _results

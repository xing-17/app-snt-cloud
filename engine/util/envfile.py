from __future__ import annotations

from pathlib import Path

from dotenv import dotenv_values

from .path import IPath


class IEnvfile:
    """
    Envfile helpers: read a `.env` style file.

    Methods:
    ----------
        read (Path):
            read a `.env` file into a dict; empty dict if the file is missing;
            keys without `=` are dropped, empty values are kept and `${VAR}`
            is not interpolated; raises `IsADirectoryError` if the path is a directory

    """

    @staticmethod
    def read(path: str | Path) -> dict[str, str]:
        _path: Path = IPath.resolve_file(path)
        if IPath.is_dir(_path):
            _msg: str = f"Env file path is a directory: {_path}"
            raise IsADirectoryError(_msg)
        if not IPath.is_file(_path):
            return {}
        _values = dotenv_values(
            dotenv_path=_path,
            interpolate=False,
        )
        _result: dict[str, str] = {}
        for _k, _v in _values.items():
            if _v is not None:
                _result[_k] = _v
        return _result

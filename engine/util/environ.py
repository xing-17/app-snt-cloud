from __future__ import annotations

import os


class IEnviron:
    """
    Environment variable helpers: thin wrappers around `os.environ`.

    Methods:
    ----------
        get (str | None):
            e.g. `IEnviron.get("HOME", "/tmp")`; `default` if the variable is unset
        require (bool):
            e.g. `IEnviron.require("TOKEN")`; True if set and non-empty; when unset,
            raises `RuntimeError` (`strict=True`) or returns False
        set (None):
            e.g. `IEnviron.set("MODE", "dev", overwrite=False)`; changes the whole
            process environment, so prefer a `to_mapping` copy for one child process
        to_mapping (dict[str, str]):
            e.g. `{**IEnviron.to_mapping(), "MODE": "dev"}`; a snapshot copy

    """

    @staticmethod
    def get(
        key: str,
        default: str | None = None,
    ) -> str | None:
        _result: str | None = os.environ.get(key, default)
        if _result is not None:
            _result = _result.strip()
        return _result

    @staticmethod
    def require(
        key: str,
        strict: bool = True,
    ) -> bool:
        try:
            _value: str = os.environ[key]
            return bool(_value)
        except KeyError:
            if strict:
                _msg: str = f"Missing required env var: {key}"
                raise RuntimeError(_msg) from None
            return False

    @staticmethod
    def set(
        key: str,
        value: str,
        overwrite: bool = True,
    ) -> None:
        if overwrite or key not in os.environ:
            os.environ[key] = value

    @staticmethod
    def to_mapping() -> dict[str, str]:
        return dict(os.environ)

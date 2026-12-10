from __future__ import annotations

from enum import StrEnum


class PackageItemKind(StrEnum):
    """
    Package kinds supported by the system.

    Values:
    ----------
        github_repo : str
            GitHub repository package
        pypi_wheel : str
            PyPI wheel package
        pypi_code : str
            PyPI source distribution package

    """

    GITHUB_REPO = "github_repo"
    PYPI_WHEEL = "pypi_wheel"
    PYPI_CODE = "pypi_code"

    @classmethod
    def from_string(
        cls,
        value: PackageItemKind | str,
    ) -> PackageItemKind:
        if isinstance(value, PackageItemKind):
            return value
        if not isinstance(value, str):
            _msg: str = f"Unknown package item kind: {value!r}"
            raise ValueError(_msg)

        try:
            _value = value.lower()
            return cls(_value)
        except ValueError:
            _msg: str = f"Unknown package item kind: {value}"
            raise ValueError(_msg) from None

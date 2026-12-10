from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any

from pydantic import Field, TypeAdapter

from ._common import BasePackageItem
from ._kind import PackageItemKind
from .github_repo import GithubRepo
from .pypi_code import PYPICode
from .pypi_wheel import PYPIWheel

# Usable as a field type, e.g. `list[PackageItemDef]`
# to parse a mixed list of items
PackageItemDef = Annotated[
    GithubRepo | PYPICode | PYPIWheel,
    Field(discriminator="kind"),
]

_ADAPTER: TypeAdapter = TypeAdapter(PackageItemDef)


class PackageItemFactory:
    """
    Entry point for building the concrete package item class from a description.

    Methods:
    ----------
        from_mapping (BasePackageItem):
            e.g. `PackageItemFactory.from_mapping({"kind": "pypi_code", "name": "x", "package": "x"})`;
            `kind` is case-insensitive and picks the class. Raises `ValueError` when
            `kind` is missing or unknown, or when the fields do not fit that class

    """

    @staticmethod
    def from_mapping(data: Mapping[str, Any]) -> BasePackageItem:
        _kind: object = data.get("kind")
        if not isinstance(_kind, str):
            _msg: str = f"Missing package item kind: {_kind!r}"
            raise ValueError(_msg)

        # The discriminator is matched before field validators run
        _parsed_kind = PackageItemKind.from_string(_kind)
        _model: dict[str, Any] = {
            **data,
            "kind": _parsed_kind,
        }
        return _ADAPTER.validate_python(_model)

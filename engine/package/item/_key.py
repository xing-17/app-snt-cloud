from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)

from ._kind import PackageItemKind

_NAME: str = r"\w[\w.-]*"

# `<kind>/<name>` or `<kind>:<name>`;
# a name contains neither separator
_KEY_REGEX: re.Pattern = re.compile(rf"(?P<kind>{_NAME})[/:](?P<name>{_NAME})")

# Shared with the items so both validate names the same way
PackageItemNameField = Annotated[
    str,
    StringConstraints(pattern=rf"^{_NAME}$"),
]
PackageItemKindField = Annotated[
    PackageItemKind,
    BeforeValidator(PackageItemKind.from_string),
]


class PackageItemKey(BaseModel):
    """
    Represents the key of a package item, consisting of its kind and name.

    Attributes:
    ----------
        name (PackageItemNameField):
            The name of the package item
        kind (PackageItemKind):
            The kind of the package item

    Methods:
    ----------
        from_string (PackageItemKey):
            Creates an instance from a string of the form `<kind>/<name>` or `<kind>:<name>`
        value (str):
            Returns the string representation in the form `<kind>/<name>`
        identifier (str):
            Returns the string representation in the form `<kind>:<name>`
        locate (Path):
            Returns the path to the package item under a given base path

    """

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    name: PackageItemNameField = Field(
        ...,
        description="The name of the package item",
    )
    kind: PackageItemKindField = Field(
        ...,
        description="The kind of the package item",
    )

    @classmethod
    def from_string(
        cls,
        value: str,
    ) -> Self:
        _match: re.Match | None = _KEY_REGEX.fullmatch(value)
        if _match is None:
            _msg: str = f"Neither value nor identifier: {value}"
            raise ValueError(_msg)
        return cls(
            name=_match["name"],
            kind=_match["kind"],
        )

    @property
    def value(self) -> str:
        return f"{self.kind.value}/{self.name}"

    @property
    def identifier(self) -> str:
        return f"{self.kind.value}:{self.name}"

    def __str__(self) -> str:
        return self.value

    def locate(
        self,
        path: Path,
    ) -> Path:
        return path / self.kind.value / self.name

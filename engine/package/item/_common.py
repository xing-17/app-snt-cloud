from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

from ._key import PackageItemKey, PackageItemNameField
from ._kind import PackageItemKind


class BasePackageItem(BaseModel):
    """
    Base class for package items.

    Attributes:
    ----------
        name (PackageItemNameField):
            The name of the package item
        kind (PackageItemKind):
            The kind of the package item

    Methods:
    ----------
        from_mapping (BasePackageItem):
            Creates an instance from a mapping
        fetch (dict):
            Fills the existing empty directory `dest` and returns facts learned on the way

    """

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    name: PackageItemNameField = Field(
        ...,
        description="The name of the package item",
    )

    kind: PackageItemKind = Field(
        ...,
        description="The kind of the package item",
    )

    # On the model, as pydantic rejects a before-validator on a discriminator field
    @model_validator(mode="before")
    @classmethod
    def _ensure_kind(cls, data):
        if isinstance(data, dict) and isinstance(data.get("kind"), str):
            return {
                **data,
                "kind": PackageItemKind.from_string(data["kind"]),
            }
        else:
            return data

    @property
    def key(self) -> PackageItemKey:
        return PackageItemKey(
            name=self.name,
            kind=self.kind,
        )

    @classmethod
    def from_mapping(
        cls,
        data: Mapping[str, Any],
    ) -> Self:
        return cls.model_validate(data)

    def fetch(
        self,
        dest: Path,
    ) -> dict:
        """Fill the existing empty directory `dest` and return facts learned on the way, e.g. a commit sha."""
        raise NotImplementedError

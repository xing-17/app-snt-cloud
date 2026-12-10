from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
)

from engine.package.item import PackageItemDef


class PackageMetadata(BaseModel):
    """
    What the store records next to a fetched package item.

    Attributes:
    ----------
        package (PackageItemDef):
            The item as it was added, i.e. the description, not what the fetch resolved
        resolved (dict):
            Facts learned while fetching, e.g. a commit sha or the version actually downloaded
        fetched_at (datetime):
            When the fetch finished, timezone-aware

    Methods:
    ----------
        read (PackageMetadata):
            loads a metafile; any damage, be it bad JSON, bad encoding or fields
            that do not fit, raises `ValueError`
        write (None):
            writes the metafile

    """

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    package: PackageItemDef = Field(
        ...,
        description="The package item as it was added",
    )
    resolved: dict[str, Any] = Field(
        default_factory=dict,
        description="Facts learned while fetching",
    )
    fetched_at: datetime = Field(
        ...,
        description="When the fetch finished",
    )

    @classmethod
    def read(
        cls,
        path: Path,
    ) -> Self:
        try:
            _raw: str = path.read_text(encoding="utf-8")
            return cls.model_validate_json(_raw)
        except ValueError as _err:
            _msg: str = f"Unreadable metafile: {path}"
            raise ValueError(_msg) from _err

    def write(
        self,
        path: Path,
    ) -> None:
        _dumped: str = self.model_dump_json(indent=2)
        path.write_text(
            _dumped,
            encoding="utf-8",
        )

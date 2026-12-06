from __future__ import annotations

from typing import (
    ClassVar,
    Self,
)

from pydantic import (
    Field,
    field_validator,
    model_validator,
)

from ._base import BaseProfile


class ModuleProfile(BaseProfile):
    """
    Settings of one module, a deployable part of a platform.

    Files:
    ----------
    ```
    <home>/platforms/<platform name>/modules/<module name>/module.yml
    <home>/platforms/<platform name>/modules/<module name>/module.env
    <home>/platforms/<platform name>/modules/<module name>/module.py
    ```

    Args:
    ----------
    upstream_modules (list[str]):
        Codes of the modules that must come before this one, default is empty.
        No duplicates, and not the module's own code. Whether they exist and
        whether they form a cycle is checked at platform level, not here.

    """

    kind: ClassVar[str] = "module"

    # [parent]: code(str)
    # [parent]: name(str | None) = None
    # [parent]: alias(str | None) = None
    # [parent]: description(str | None) = None
    # [parent]: resources(Mapping[str, Any]) = {}
    # [parent]: tags(Mapping[str, str]) = {}

    upstream_modules: tuple[str, ...] = Field(
        default=(),
        description="Codes of upstream modules, default is empty",
    )

    @field_validator("upstream_modules")
    @classmethod
    def _check_unique(
        cls,
        v: tuple[str, ...],
    ) -> tuple[str, ...]:
        _dups: list[str] = sorted({c for c in v if v.count(c) > 1})
        if _dups:
            _expr: str = ", ".join(_dups)
            _msg: str = f"upstream_modules has duplicates: {_expr}"
            raise ValueError(_msg)
        return v

    @model_validator(mode="after")
    def _check_not_self(self) -> Self:
        if self.code in self.upstream_modules:
            _msg: str = f"module '{self.code}' cannot depend on itself"
            raise ValueError(_msg)
        return self

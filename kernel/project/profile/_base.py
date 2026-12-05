from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import (
    Any,
    ClassVar,
    Self,
)

import yaml
from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
)

from kernel.util.path import IPath

from ._errors import ProfileError

_JINJA = SandboxedEnvironment(undefined=StrictUndefined)


class BaseProfile(BaseModel):
    """
    Settings read from one `<kind>.yml` file; the shared base of all profiles.

    A profile only describes what the YAML says. It is read-only after loading and
    knows nothing about env files, folders or other objects.

    Attributes:
    ----------
        label (str):
            Text for logs and messages: `<name>(<code>)`, or `<code>` if there is no name

    Args:
    ----------
        code (str):
            Unique identifier, used for lookup
        name (str | None):
            Display name, default is None
        alias (str | None):
            Another name for the object, default is None
        description (str | None):
            Free text, default is None
        resources (Mapping[str, Any]):
            Resources defined by this object, default is empty
        tags (Mapping[str, str]):
            Tags attached to this object, default is empty

    Methods:
    ----------
        from_yaml (Self):
            Load the `<kind>` section of a YAML file. `{{ ... }}` in the file is
            filled in once, using the file's own top-level keys, e.g.
            `"{{ account.name }}-data"`. A value that itself contains `{{ ... }}`
            is not resolved again (no chained references).
            Any failure (missing or unreadable file, bad YAML, bad template,
            missing `<kind>` section, invalid content) raises ProfileError.
        to_mapping (dict):
            Plain dict of all fields.

    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )
    kind: ClassVar[str]  # Subclass override
    provider: ClassVar[str] = "aws"  # Fixed as AWS

    code: str = Field(
        ...,
        description="The unique code of object",
        min_length=1,
    )
    name: str | None = Field(
        default=None,
        description="Display name, default is None",
    )
    alias: str | None = Field(
        default=None,
        description="Object alias, default is None",
    )
    description: str | None = Field(
        default=None,
        description="Object description, default is None",
    )
    resources: Mapping[str, Any] = Field(
        default_factory=dict,
        description="Object resources, default is empty dict",
    )
    tags: Mapping[str, str] = Field(
        default_factory=dict,
        description="Object tags, default is empty dict",
    )

    @property
    def label(self) -> str:
        if self.name is not None:
            return f"{self.name}({self.code})"
        else:
            return f"{self.code}"

    @classmethod
    def from_yaml(
        cls,
        path: str | Path,
    ) -> Self:
        try:
            _path: Path = IPath.resolve_file(
                path=path,
                check=True,
            )
        except FileNotFoundError as e:
            raise ProfileError(str(e)) from e

        # Load the YAML content from the file and render it once in the sandbox
        # ( {{...}} will be resolved against the unrendered top-level data)
        try:
            raw: str = _path.read_text(encoding="utf-8")
            data = yaml.safe_load(raw)
            if isinstance(data, dict):
                data = yaml.safe_load(_JINJA.from_string(raw).render(data))
        except Exception as e:  # any read/render failure is a profile error
            _msg: str = f"Failed to read {_path}: {e}"
            raise ProfileError(_msg) from e

        # Extract the content specific to this kind from the loaded data
        if isinstance(data, dict):
            _content = data.get(cls.kind)
        else:
            _content = None

        # Ensure content is dictionary
        if not isinstance(_content, dict):
            _msg: str = f"{_path} must have a top-level mapping '{cls.kind}'"
            raise ProfileError(_msg)

        # Validate the extracted content against the model schema
        try:
            _obj: Self = cls.model_validate(_content)
        except ValidationError as e:
            _msg: str = f"Invalid {cls.kind} in {_path}: {e}"
            raise ProfileError(_msg) from e

        return _obj

    def to_mapping(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

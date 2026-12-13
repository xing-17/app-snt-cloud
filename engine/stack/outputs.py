from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, MutableMapping
from re import Pattern
from typing import (
    Any,
    ClassVar,
)

import pulumi

from ._errors import StackOutputError


class StackOutputs(MutableMapping[str, Any]):
    """
    Validated outputs of one stack, as `{key: Pulumi input}`; every write is validated.

    Keys are lowercase words joined by `_`, `-` or `/`, e.g. `vpc/main/id`.

    Convention: a key is `<resource name>/<attribute>`, where the resource name is the Pulumi
    resource name `<kind>/<key>` (e.g. `vpc/main`, `bucket/general`, `vpc/main/subnet/public/a`)
    and the attribute is `id`, `arn`, `name`, `cidr` ... Use the same string for both, so an
    output is traceable to its resource. Do not add a service prefix such as `s3/`.

    Values are plain values or Pulumi `Output`s; `None`, empty strings and whole resources
    are rejected.
    Secrets must be passed as `Output.secret(...)`.

    Args:
    ----------
        value (Mapping[str, Any] | None):
            Initial items; raises StackOutputError if invalid

    Methods:
    ----------
        of (StackOutputs):
            e.g. `StackOutputs.of({"vpc/main/id": vpc.id})`
        export (None):
            e.g. `outputs.export()`; `pulumi.export` for each item, or `method`
            when given

    Example:
    ----------
        outputs = StackOutputs.of({"vpc/main/id": vpc.id})
        outputs.export()

    """

    key_pattern: ClassVar[Pattern[str]] = re.compile(r"^[a-z][a-z0-9]*(?:[_/-][a-z0-9]+)*\Z")

    def __init__(
        self,
        value: Mapping[str, Any] | None = None,
    ):
        self._items: dict[str, Any] = {}
        if value is None:
            return
        if not isinstance(value, Mapping):
            _type_repr: str = repr(type(value))
            _msg: str = f"StackOutputs must be a mapping, got {_type_repr}"
            raise StackOutputError(_msg)
        self.update(value)

    @classmethod
    def of(
        cls,
        value: Mapping[str, Any] | None = None,
    ) -> StackOutputs:
        return cls(value or {})

    @staticmethod
    def _check(
        key: Any,
        value: Any,
    ) -> None:
        if not isinstance(key, str):
            _msg: str = f"Output key {key!r} must be a string"
            raise StackOutputError(_msg)
        if not StackOutputs.key_pattern.match(key):
            _msg: str = f"Invalid output key {key!r}: expected format like '*/<value>'"
            raise StackOutputError(_msg)
        if value is None or value == "":
            _msg: str = f"Output '{key}' can not be empty or None"
            raise StackOutputError(_msg)
        if isinstance(value, pulumi.Resource):
            _msg: str = f"Output '{key}' does not accept resource object"
            raise StackOutputError(_msg)

    def export(self) -> None:
        for _key, _value in self._items.items():
            pulumi.export(_key, _value)

    def __getitem__(
        self,
        key: str,
    ) -> Any:
        return self._items[key]

    def __setitem__(
        self,
        key: str,
        value: Any,
    ) -> None:
        self._check(key, value)
        self._items[key] = value

    def __delitem__(
        self,
        key: str,
    ) -> None:
        del self._items[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

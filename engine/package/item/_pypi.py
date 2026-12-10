from __future__ import annotations

from typing import Annotated, Any

from packaging.metadata import Metadata, parse_email
from packaging.specifiers import Specifier
from packaging.utils import canonicalize_name
from packaging.version import Version
from pydantic import AfterValidator, StringConstraints

from engine.util.pip import IPip

# The pattern keeps whitespace and option-like values out;
# `Version` rejects what is not PEP 440
PYPIVersionField = Annotated[
    str,
    StringConstraints(pattern=IPip.version_pattern),
    AfterValidator(IPip.validate_version),
]


def read_core_metadata(
    text: str,
    package: str,
) -> tuple[str, Version, dict[str, Any]]:
    """Name, version and the facts to record from a `PKG-INFO` or `METADATA` text."""
    try:
        _raw, _ = parse_email(text)
        _meta: Metadata = Metadata.from_raw(_raw, validate=False)
        _name: str = str(_meta.name)
        _version: Version = _meta.version
    except ValueError as _err:
        _msg: str = f"Unusable metadata of {package}: {_err}"
        raise RuntimeError(_msg) from _err

    # Requirements stay as written: a third-party typo must not fail the fetch
    return (
        _name,
        _version,
        {
            "requires_python": _raw.get("requires_python"),
            "requires_dist": list(_raw.get("requires_dist", [])),
        },
    )


def ensure_distribution(
    package: str,
    requested: str | None,
    name: str,
    version: Version,
) -> None:
    """Raise `RuntimeError` unless the fetched file is the distribution that was asked for."""
    if canonicalize_name(name) != canonicalize_name(package):
        _msg: str = f"Fetched {name} {version} while {package} was requested"
        raise RuntimeError(_msg)

    # A specifier, not equality, so `1.0` and `1.0.0` agree as they do for pip
    if requested and not Specifier(f"=={requested}").contains(version, prereleases=True):
        _msg: str = f"Fetched {package} {version} while {requested} was requested"
        raise RuntimeError(_msg)

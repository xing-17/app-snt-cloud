from __future__ import annotations

import pytest

from engine.package.item import (
    GithubRepo,
    PackageItemFactory,
    PackageItemKind,
    PYPICode,
    PYPIWheel,
)

_URL = "https://github.com/octo/demo"


class TestFromMapping:
    @pytest.mark.parametrize(
        ("data", "cls"),
        [
            ({"kind": "github_repo", "name": "r", "url": _URL}, GithubRepo),
            ({"kind": "pypi_code", "name": "c", "package": "demo"}, PYPICode),
            (
                {
                    "kind": "pypi_wheel",
                    "name": "w",
                    "package": "demo",
                    "py_version": "3.11",
                    "platform": "win_amd64",
                },
                PYPIWheel,
            ),
        ],
    )
    def test_picks_class_by_kind(self, data, cls):
        assert type(PackageItemFactory.from_mapping(data)) is cls

    def test_kind_is_case_insensitive(self):
        _a = PackageItemFactory.from_mapping({"kind": "PYPI_CODE", "name": "c", "package": "demo"})
        assert _a.kind is PackageItemKind.PYPI_CODE

    def test_accepts_enum_kind(self):
        _a = PackageItemFactory.from_mapping(
            {"kind": PackageItemKind.PYPI_CODE, "name": "c", "package": "demo"},
        )
        assert isinstance(_a, PYPICode)

    def test_roundtrips_dump(self):
        _a = PackageItemFactory.from_mapping(
            {"kind": "github_repo", "name": "r", "url": _URL, "ref": "v1"}
        )
        assert PackageItemFactory.from_mapping(_a.model_dump(mode="json")) == _a

    @pytest.mark.parametrize("kind", [None, 3, "nope", ""])
    def test_invalid_kind(self, kind):
        with pytest.raises(ValueError):
            PackageItemFactory.from_mapping({"kind": kind, "name": "c", "package": "demo"})

    def test_missing_kind(self):
        with pytest.raises(ValueError):
            PackageItemFactory.from_mapping({"name": "c", "package": "demo"})

    def test_fields_of_other_kind_rejected(self):
        with pytest.raises(ValueError):
            PackageItemFactory.from_mapping({"kind": "pypi_code", "name": "c", "url": _URL})

    def test_does_not_mutate_input(self):
        _data = {"kind": "PYPI_CODE", "name": "c", "package": "demo"}
        PackageItemFactory.from_mapping(_data)
        assert _data == {"kind": "PYPI_CODE", "name": "c", "package": "demo"}

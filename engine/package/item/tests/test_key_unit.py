from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from engine.package.item._key import PackageItemKey
from engine.package.item._kind import PackageItemKind


class TestConstruct:
    @pytest.mark.parametrize("name", ["a", "A1", "pkg.v1-2_x", "_x", "名字"])
    def test_valid_name(self, name):
        assert PackageItemKey(name=name, kind="pypi_code").name == name

    @pytest.mark.parametrize(
        "name",
        ["", ".a", "-a", "a/b", "a:b", "../x", "a b", "a\n", "a/", "a\\b"],
    )
    def test_invalid_name(self, name):
        with pytest.raises(ValidationError):
            PackageItemKey(name=name, kind="pypi_code")

    @pytest.mark.parametrize(
        "kind", ["pypi_code", "PYPI_CODE", "Pypi_Code", PackageItemKind.PYPI_CODE]
    )
    def test_kind_spelling(self, kind):
        assert PackageItemKey(name="c", kind=kind).kind is PackageItemKind.PYPI_CODE

    @pytest.mark.parametrize("kind", ["", "nope", "pypi-code"])
    def test_invalid_kind(self, kind):
        with pytest.raises(ValueError):
            PackageItemKey(name="c", kind=kind)

    def test_is_frozen_and_hashable(self):
        _k = PackageItemKey(name="c", kind="pypi_code")
        with pytest.raises(ValidationError):
            _k.name = "d"
        assert {_k: 1}[PackageItemKey(name="c", kind="PYPI_CODE")] == 1


class TestStringForms:
    def test_value_and_identifier(self):
        _k = PackageItemKey(name="c", kind="pypi_code")
        assert _k.value == "pypi_code/c"
        assert _k.identifier == "pypi_code:c"
        assert str(_k) == "pypi_code/c"

    @pytest.mark.parametrize("text", ["pypi_code/c", "pypi_code:c", "PYPI_CODE/c", "PYPI_CODE:c"])
    def test_from_string_both_forms(self, text):
        assert PackageItemKey.from_string(text) == PackageItemKey(name="c", kind="pypi_code")

    @pytest.mark.parametrize("kind", list(PackageItemKind))
    def test_roundtrip_through_both_forms(self, kind):
        _k = PackageItemKey(name="pkg.v1-2_x", kind=kind)
        assert PackageItemKey.from_string(_k.value) == _k
        assert PackageItemKey.from_string(_k.identifier) == _k

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "c",
            "pypi_code",
            "pypi_code/",
            "/c",
            "pypi_code//c",
            "pypi_code/a/b",
            "pypi_code/a:b",
            "pypi_code/c\n",
            "../c",
        ],
    )
    def test_from_string_rejects_malformed(self, text):
        with pytest.raises(ValueError):
            PackageItemKey.from_string(text)

    def test_from_string_unknown_kind(self):
        with pytest.raises(ValueError):
            PackageItemKey.from_string("nope/c")


class TestSerialization:
    def test_dump_roundtrips(self):
        _k = PackageItemKey(name="c", kind="pypi_code")
        assert _k.model_dump() == {"name": "c", "kind": PackageItemKind.PYPI_CODE}
        assert PackageItemKey(**_k.model_dump(mode="json")) == _k


class TestLocate:
    def test_is_root_kind_name(self, tmp_path):
        _k = PackageItemKey(name="c", kind="pypi_code")
        assert _k.locate(tmp_path) == tmp_path / "pypi_code" / "c"

    def test_cannot_escape_root(self, tmp_path):
        with pytest.raises(ValidationError):
            PackageItemKey(name="..", kind="pypi_code")
        _k = PackageItemKey(name="a.b", kind="pypi_code")
        assert _k.locate(tmp_path).parent.parent == tmp_path
        assert isinstance(_k.locate(tmp_path), Path)

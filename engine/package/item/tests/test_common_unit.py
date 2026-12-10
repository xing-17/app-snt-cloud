from __future__ import annotations

from typing import Literal

import pytest
from pydantic import ValidationError

from engine.package.item._common import BasePackageItem
from engine.package.item._key import PackageItemKey
from engine.package.item._kind import PackageItemKind


class _Code(BasePackageItem):
    kind: Literal[PackageItemKind.PYPI_CODE] = PackageItemKind.PYPI_CODE
    package: str


class TestBase:
    @pytest.mark.parametrize("name", ["a", "pkg.v1-2_x", "名字"])
    def test_valid_name(self, name):
        assert BasePackageItem(name=name, kind="pypi_code").name == name

    @pytest.mark.parametrize("name", ["", ".a", "a/b", "../x", "a b", "a\n", "a:b"])
    def test_invalid_name(self, name):
        with pytest.raises(ValidationError):
            BasePackageItem(name=name, kind="pypi_code")

    def test_name_rule_matches_the_key(self):
        for _name in ["a", "a/b", "名字", "a\n", ".a"]:
            try:
                PackageItemKey(name=_name, kind="pypi_code")
                _key_ok = True
            except ValidationError:
                _key_ok = False
            try:
                BasePackageItem(name=_name, kind="pypi_code")
                _item_ok = True
            except ValidationError:
                _item_ok = False
            assert _key_ok == _item_ok, _name

    @pytest.mark.parametrize("kind", ["pypi_code", "PYPI_CODE", PackageItemKind.PYPI_CODE])
    def test_kind_spelling(self, kind):
        assert BasePackageItem(name="c", kind=kind).kind is PackageItemKind.PYPI_CODE

    def test_key(self):
        _a = BasePackageItem(name="c", kind="pypi_code")
        assert _a.key == PackageItemKey(name="c", kind="pypi_code")
        assert str(_a.key) == "pypi_code/c"

    def test_is_frozen(self):
        _a = BasePackageItem(name="c", kind="pypi_code")
        with pytest.raises(ValidationError):
            _a.name = "d"

    def test_unknown_field_rejected(self):
        with pytest.raises(ValidationError):
            BasePackageItem(name="c", kind="pypi_code", extra=1)


class TestRoundTrip:
    def test_dump_has_only_the_description(self):
        _a = _Code(name="c", package="demo")
        assert _a.model_dump(mode="json") == {"name": "c", "kind": "pypi_code", "package": "demo"}

    def test_from_mapping_inverts_dump(self):
        _a = _Code(name="c", package="demo")
        assert _Code.from_mapping(_a.model_dump(mode="json")) == _a

    def test_subclass_keeps_kind_normalization(self):
        assert _Code.from_mapping({"name": "c", "kind": "PYPI_CODE", "package": "demo"}).name == "c"

    def test_subclass_rejects_other_kind(self):
        with pytest.raises(ValidationError):
            _Code.from_mapping({"name": "c", "kind": "github_repo", "package": "demo"})

    def test_kind_may_be_omitted_on_subclass(self):
        assert (
            _Code.from_mapping({"name": "c", "package": "demo"}).kind is PackageItemKind.PYPI_CODE
        )

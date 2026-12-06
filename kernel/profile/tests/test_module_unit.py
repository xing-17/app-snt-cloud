from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from kernel.profile import ModuleProfile, ProfileError


class TestModuleProfile:
    def test_kind(self):
        assert ModuleProfile.kind == "module"

    def test_upstream_modules_defaults_to_empty(self):
        assert ModuleProfile(code="storage").upstream_modules == ()

    def test_upstream_modules_accepts_list(self):
        _obj = ModuleProfile(code="app", upstream_modules=["network", "storage"])
        assert _obj.upstream_modules == ("network", "storage")

    def test_upstream_modules_order_is_kept(self):
        _obj = ModuleProfile(code="app", upstream_modules=["b", "a"])
        assert _obj.upstream_modules == ("b", "a")

    def test_duplicates_raise(self):
        with pytest.raises(ValidationError, match="duplicates: a"):
            ModuleProfile(code="app", upstream_modules=["a", "b", "a"])

    def test_self_dependency_raises(self):
        with pytest.raises(ValidationError, match="cannot depend on itself"):
            ModuleProfile(code="app", upstream_modules=["app"])

    def test_upstream_modules_is_immutable(self):
        _obj = ModuleProfile(code="app", upstream_modules=["a"])
        with pytest.raises(AttributeError):
            _obj.upstream_modules.append("b")  # type: ignore[attr-defined]


class TestModuleProfileYaml:
    def test_from_yaml(self, tmp_path: Path):
        _target = tmp_path / "module.yml"
        _target.write_text(
            "module:\n  code: app\n  upstream_modules:\n    - network\n    - storage\n",
            encoding="utf-8",
        )
        _obj = ModuleProfile.from_yaml(_target)
        assert _obj.upstream_modules == ("network", "storage")

    def test_from_yaml_duplicates_raise_profile_error(self, tmp_path: Path):
        _target = tmp_path / "module.yml"
        _target.write_text(
            "module:\n  code: app\n  upstream_modules: [a, a]\n",
            encoding="utf-8",
        )
        with pytest.raises(ProfileError, match="Invalid module"):
            ModuleProfile.from_yaml(_target)

    def test_from_yaml_self_dependency_raises_profile_error(self, tmp_path: Path):
        _target = tmp_path / "module.yml"
        _target.write_text(
            "module:\n  code: app\n  upstream_modules: [app]\n",
            encoding="utf-8",
        )
        with pytest.raises(ProfileError, match="Invalid module"):
            ModuleProfile.from_yaml(_target)

    def test_to_mapping_dumps_list(self):
        _obj = ModuleProfile(code="app", upstream_modules=["a"])
        assert _obj.to_mapping()["upstream_modules"] == ["a"]

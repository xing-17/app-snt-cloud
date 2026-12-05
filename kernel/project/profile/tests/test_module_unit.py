from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from kernel.project.profile import ModuleProfile, ProfileError


class TestModuleProfile:
    def test_kind(self):
        assert ModuleProfile.kind == "module"

    def test_depends_on_defaults_to_empty(self):
        assert ModuleProfile(code="storage").depends_on == ()

    def test_depends_on_accepts_list(self):
        _obj = ModuleProfile(code="app", depends_on=["network", "storage"])
        assert _obj.depends_on == ("network", "storage")

    def test_depends_on_order_is_kept(self):
        _obj = ModuleProfile(code="app", depends_on=["b", "a"])
        assert _obj.depends_on == ("b", "a")

    def test_duplicates_raise(self):
        with pytest.raises(ValidationError, match="duplicates: a"):
            ModuleProfile(code="app", depends_on=["a", "b", "a"])

    def test_self_dependency_raises(self):
        with pytest.raises(ValidationError, match="cannot depend on itself"):
            ModuleProfile(code="app", depends_on=["app"])

    def test_depends_on_is_immutable(self):
        _obj = ModuleProfile(code="app", depends_on=["a"])
        with pytest.raises(AttributeError):
            _obj.depends_on.append("b")  # type: ignore[attr-defined]


class TestModuleProfileYaml:
    def test_from_yaml(self, tmp_path: Path):
        _target = tmp_path / "module.yml"
        _target.write_text(
            "module:\n  code: app\n  depends_on:\n    - network\n    - storage\n",
            encoding="utf-8",
        )
        _obj = ModuleProfile.from_yaml(_target)
        assert _obj.depends_on == ("network", "storage")

    def test_from_yaml_duplicates_raise_profile_error(self, tmp_path: Path):
        _target = tmp_path / "module.yml"
        _target.write_text(
            "module:\n  code: app\n  depends_on: [a, a]\n",
            encoding="utf-8",
        )
        with pytest.raises(ProfileError, match="Invalid module"):
            ModuleProfile.from_yaml(_target)

    def test_from_yaml_self_dependency_raises_profile_error(self, tmp_path: Path):
        _target = tmp_path / "module.yml"
        _target.write_text(
            "module:\n  code: app\n  depends_on: [app]\n",
            encoding="utf-8",
        )
        with pytest.raises(ProfileError, match="Invalid module"):
            ModuleProfile.from_yaml(_target)

    def test_to_mapping_dumps_list(self):
        _obj = ModuleProfile(code="app", depends_on=["a"])
        assert _obj.to_mapping()["depends_on"] == ["a"]

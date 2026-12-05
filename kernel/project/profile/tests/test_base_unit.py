from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from kernel.project.profile import BaseProfile, PlatformProfile, ProfileError


def _write(tmp_path: Path, text: str, name: str = "platform.yml") -> Path:
    _target = tmp_path / name
    _target.write_text(text, encoding="utf-8")
    return _target


class TestFromYaml:
    def test_loads_kind_section(self, tmp_path: Path):
        _target = _write(
            tmp_path,
            "platform:\n  code: snt\n  name: snt-cloud\n  tags:\n    a: b\n",
        )
        _obj = PlatformProfile.from_yaml(_target)
        assert _obj.code == "snt"
        assert _obj.name == "snt-cloud"
        assert _obj.tags == {"a": "b"}

    def test_accepts_str_path(self, tmp_path: Path):
        _target = _write(tmp_path, "platform:\n  code: snt\n")
        assert PlatformProfile.from_yaml(str(_target)).code == "snt"

    def test_optional_fields_default(self, tmp_path: Path):
        _obj = PlatformProfile.from_yaml(_write(tmp_path, "platform:\n  code: snt\n"))
        assert _obj.name is None
        assert _obj.alias is None
        assert _obj.description is None
        assert _obj.resources == {}
        assert _obj.tags == {}

    def test_renders_self_reference(self, tmp_path: Path):
        _target = _write(
            tmp_path,
            'platform:\n  code: snt\n  name: x\n  alias: "{{ platform.name }}-y"\n',
        )
        assert PlatformProfile.from_yaml(_target).alias == "x-y"

    def test_undefined_template_variable_raises(self, tmp_path: Path):
        _target = _write(tmp_path, 'platform:\n  code: snt\n  alias: "{{ missing.x }}"\n')
        with pytest.raises(ProfileError, match="Failed to read"):
            PlatformProfile.from_yaml(_target)

    def test_missing_file_raises_profile_error(self, tmp_path: Path):
        with pytest.raises(ProfileError, match="File not found"):
            PlatformProfile.from_yaml(tmp_path / "platform.yml")

    def test_directory_raises_profile_error(self, tmp_path: Path):
        with pytest.raises(ProfileError):
            PlatformProfile.from_yaml(tmp_path)

    def test_malformed_yaml_raises(self, tmp_path: Path):
        _target = _write(tmp_path, "platform: [unclosed\n")
        with pytest.raises(ProfileError, match="Failed to read"):
            PlatformProfile.from_yaml(_target)

    def test_top_level_not_mapping_raises(self, tmp_path: Path):
        _target = _write(tmp_path, "- a\n- b\n")
        with pytest.raises(ProfileError, match="top-level mapping 'platform'"):
            PlatformProfile.from_yaml(_target)

    def test_missing_kind_key_raises(self, tmp_path: Path):
        _target = _write(tmp_path, "account:\n  code: snt\n")
        with pytest.raises(ProfileError, match="top-level mapping 'platform'"):
            PlatformProfile.from_yaml(_target)

    def test_kind_section_not_mapping_raises(self, tmp_path: Path):
        _target = _write(tmp_path, "platform: snt\n")
        with pytest.raises(ProfileError, match="top-level mapping 'platform'"):
            PlatformProfile.from_yaml(_target)

    def test_missing_code_raises(self, tmp_path: Path):
        _target = _write(tmp_path, "platform:\n  name: x\n")
        with pytest.raises(ProfileError, match="Invalid platform"):
            PlatformProfile.from_yaml(_target)

    def test_empty_code_raises(self, tmp_path: Path):
        _target = _write(tmp_path, 'platform:\n  code: ""\n')
        with pytest.raises(ProfileError, match="Invalid platform"):
            PlatformProfile.from_yaml(_target)

    def test_unknown_field_raises(self, tmp_path: Path):
        _target = _write(tmp_path, "platform:\n  code: snt\n  provider: aws\n")
        with pytest.raises(ProfileError, match="Invalid platform"):
            PlatformProfile.from_yaml(_target)

    def test_error_chains_cause(self, tmp_path: Path):
        _target = _write(tmp_path, "platform:\n  name: x\n")
        with pytest.raises(ProfileError) as _info:
            PlatformProfile.from_yaml(_target)
        assert isinstance(_info.value.__cause__, ValidationError)


class TestRender:
    def test_chained_reference_is_not_resolved(self, tmp_path: Path):
        _target = _write(
            tmp_path,
            "platform:\n"
            "  code: a\n"
            '  name: "{{ platform.code }}-n"\n'
            '  alias: "{{ platform.name }}-x"\n',
        )
        _obj = PlatformProfile.from_yaml(_target)
        assert _obj.name == "a-n"
        assert _obj.alias == "{{ platform.code }}-n-x"

    def test_sandbox_blocks_dunder_access(self, tmp_path: Path):
        _target = _write(
            tmp_path,
            'platform:\n  code: a\n  alias: "{{ platform.__class__ }}"\n',
        )
        with pytest.raises(ProfileError, match="Failed to read"):
            PlatformProfile.from_yaml(_target)

    def test_runtime_error_is_wrapped(self, tmp_path: Path):
        _target = _write(tmp_path, 'platform:\n  code: a\n  alias: "{{ 1 / 0 }}"\n')
        with pytest.raises(ProfileError, match="Failed to read"):
            PlatformProfile.from_yaml(_target)

    def test_non_utf8_file_is_wrapped(self, tmp_path: Path):
        _target = tmp_path / "platform.yml"
        _target.write_bytes(b"platform:\n  code: \xff\n")
        with pytest.raises(ProfileError, match="Failed to read"):
            PlatformProfile.from_yaml(_target)

    def test_non_string_top_level_key_is_wrapped(self, tmp_path: Path):
        _target = _write(tmp_path, "1: x\nplatform:\n  code: a\n")
        with pytest.raises(ProfileError, match="Failed to read"):
            PlatformProfile.from_yaml(_target)

    def test_comment_with_undefined_name_raises(self, tmp_path: Path):
        _target = _write(tmp_path, "platform:\n  code: a\n  # see {{ nothing }}\n")
        with pytest.raises(ProfileError, match="Failed to read"):
            PlatformProfile.from_yaml(_target)

    def test_raw_block_keeps_literal_braces(self, tmp_path: Path):
        _target = _write(
            tmp_path,
            'platform:\n  code: a\n  alias: "{% raw %}{{ keep }}{% endraw %}"\n',
        )
        assert PlatformProfile.from_yaml(_target).alias == "{{ keep }}"


class TestLabel:
    def test_code_only(self):
        assert PlatformProfile(code="snt").label == "snt"

    def test_name_and_code(self):
        assert PlatformProfile(code="snt", name="snt-cloud").label == "snt-cloud(snt)"


class TestImmutability:
    def test_assignment_raises(self):
        _obj = PlatformProfile(code="snt")
        with pytest.raises(ValidationError):
            _obj.code = "other"


class TestToMapping:
    def test_dump_is_json_compatible(self):
        _obj = PlatformProfile(code="snt", tags={"a": "b"})
        _dump = _obj.to_mapping()
        assert _dump["code"] == "snt"
        assert _dump["tags"] == {"a": "b"}
        assert _dump["name"] is None


class TestClassAttributes:
    def test_provider_is_fixed_aws(self):
        assert BaseProfile.provider == "aws"
        assert PlatformProfile.provider == "aws"

    def test_kind_is_not_a_field(self):
        assert "kind" not in PlatformProfile.model_fields
        assert "provider" not in PlatformProfile.model_fields

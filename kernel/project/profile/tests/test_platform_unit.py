from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from kernel.project.profile import PlatformProfile


class TestPlatformProfile:
    def test_kind(self):
        assert PlatformProfile.kind == "platform"

    def test_only_common_fields(self):
        assert set(PlatformProfile.model_fields) == {
            "code",
            "name",
            "alias",
            "description",
            "resources",
            "tags",
        }

    def test_region_is_not_accepted(self):
        with pytest.raises(ValidationError):
            PlatformProfile(code="snt", region="ap-southeast-2")

    def test_from_yaml(self, tmp_path: Path):
        _target = tmp_path / "platform.yml"
        _target.write_text(
            "platform:\n  code: snt\n  name: snt-cloud\n  alias: x\n  description: d\n",
            encoding="utf-8",
        )
        _obj = PlatformProfile.from_yaml(_target)
        assert (_obj.code, _obj.name, _obj.alias, _obj.description) == (
            "snt",
            "snt-cloud",
            "x",
            "d",
        )

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from engine.bootstrap import BootstrapResult

_FIELDS: dict[str, Any] = {
    "state_bucket": "my-states",
    "backend_url": "s3://my-states?region=ap-southeast-2&awssdk=v2",
    "parent_role_arn": "arn:aws:iam::758600746430:role/MyParent",
}


class TestBootstrapResult:
    def test_valid(self):
        _obj = BootstrapResult(**_FIELDS)
        assert _obj.state_bucket == "my-states"
        assert _obj.backend_url == _FIELDS["backend_url"]
        assert _obj.parent_role_arn == _FIELDS["parent_role_arn"]

    def test_created_flags_default_to_false(self):
        _obj = BootstrapResult(**_FIELDS)
        assert _obj.created_bucket is False
        assert _obj.created_role is False

    def test_created_flags_can_be_set(self):
        _obj = BootstrapResult(**_FIELDS, created_bucket=True, created_role=True)
        assert _obj.created_bucket is True
        assert _obj.created_role is True

    @pytest.mark.parametrize("missing", list(_FIELDS))
    def test_required_fields(self, missing: str):
        _fields = {_k: _v for _k, _v in _FIELDS.items() if _k != missing}
        with pytest.raises(ValidationError):
            BootstrapResult(**_fields)

    def test_unknown_field_is_rejected(self):
        with pytest.raises(ValidationError):
            BootstrapResult(**_FIELDS, unknown="x")

    def test_is_frozen(self):
        _obj = BootstrapResult(**_FIELDS)
        with pytest.raises(ValidationError):
            _obj.created_bucket = True  # type: ignore[misc]

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from kernel.project.profile import AccountProfile, ProfileError


class TestAccountProfile:
    def test_kind(self):
        assert AccountProfile.kind == "account"

    def test_valid(self):
        _obj = AccountProfile(code="prod", account="758600746430", region="ap-southeast-2")
        assert _obj.account == "758600746430"
        assert _obj.region == "ap-southeast-2"

    def test_account_required(self):
        with pytest.raises(ValidationError):
            AccountProfile(code="prod", region="ap-southeast-2")

    def test_region_required(self):
        with pytest.raises(ValidationError):
            AccountProfile(code="prod", account="758600746430")

    @pytest.mark.parametrize("value", ["", "12345678901", "1234567890123", "12345678901a"])
    def test_account_must_be_12_digits(self, value: str):
        with pytest.raises(ValidationError):
            AccountProfile(code="prod", account=value, region="ap-southeast-2")

    @pytest.mark.parametrize("value", ["us-east-1", "ap-southeast-2", "eu-west-3"])
    def test_region_accepts_aws_format(self, value: str):
        _obj = AccountProfile(code="prod", account="758600746430", region=value)
        assert _obj.region == value

    @pytest.mark.parametrize("value", ["", "ap-southeast", "AP-SOUTHEAST-2", "ap_southeast_2"])
    def test_region_rejects_bad_format(self, value: str):
        with pytest.raises(ValidationError):
            AccountProfile(code="prod", account="758600746430", region=value)

    def test_provider_is_not_accepted_in_yaml(self, tmp_path: Path):
        _target = tmp_path / "account.yml"
        _target.write_text(
            "account:\n  code: prod\n  provider: aws\n"
            "  account: '758600746430'\n  region: ap-southeast-2\n",
            encoding="utf-8",
        )
        with pytest.raises(ProfileError, match="Invalid account"):
            AccountProfile.from_yaml(_target)

    def test_from_yaml_with_resource_template(self, tmp_path: Path):
        _target = tmp_path / "account.yml"
        _target.write_text(
            "account:\n"
            "  code: prod\n"
            "  name: snt-cloud-prod\n"
            "  account: '758600746430'\n"
            "  region: ap-southeast-2\n"
            "  resources:\n"
            "    bucket:\n"
            "      data:\n"
            '        name: "{{ account.name }}-data"\n'
            '        region: "{{ account.region }}"\n',
            encoding="utf-8",
        )
        _obj = AccountProfile.from_yaml(_target)
        _data = _obj.resources["bucket"]["data"]
        assert _data["name"] == "snt-cloud-prod-data"
        assert _data["region"] == "ap-southeast-2"

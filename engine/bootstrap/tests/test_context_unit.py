from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from engine.bootstrap import BootstrapContext, BootstrapError
from engine.profile import AccountProfile

ACCOUNT_ID = "758600746430"


def _context(
    platform_code: str = "snt-cloud",
    account_code: str = "prod",
    account: str = ACCOUNT_ID,
    region: str = "ap-southeast-2",
    **bootstrap: str,
) -> BootstrapContext:
    _profile = AccountProfile(
        code=account_code,
        account=account,
        region=region,
        bootstrap=bootstrap,  # type: ignore[arg-type]
    )
    _platform = SimpleNamespace(code=platform_code)
    _account = SimpleNamespace(code=account_code, profile=_profile)
    return BootstrapContext(_platform, _account)  # type: ignore[arg-type]


class TestDefaults:
    def test_account_and_region_come_from_profile(self):
        _ctx = _context()
        assert _ctx.account_id == ACCOUNT_ID
        assert _ctx.region == "ap-southeast-2"

    def test_state_bucket_derived_from_codes(self):
        assert _context().state_bucket == "snt-cloud-prod-pulumi-states"

    def test_parent_role_default(self):
        assert _context().parent_role == "PulumiDeployParentRole"

    def test_parent_role_arn(self):
        assert _context().parent_role_arn == (
            f"arn:aws:iam::{ACCOUNT_ID}:role/PulumiDeployParentRole"
        )

    def test_backend_url(self):
        assert _context().backend_url == (
            "s3://snt-cloud-prod-pulumi-states?region=ap-southeast-2&awssdk=v2"
        )


class TestOverrides:
    def test_state_bucket_and_parent_role(self):
        _ctx = _context(state_bucket="my-states", parent_role="MyParent")
        assert _ctx.state_bucket == "my-states"
        assert _ctx.parent_role == "MyParent"

    def test_only_state_bucket(self):
        _ctx = _context(state_bucket="my-states")
        assert _ctx.state_bucket == "my-states"
        assert _ctx.parent_role == "PulumiDeployParentRole"

    def test_only_parent_role(self):
        _ctx = _context(parent_role="MyParent")
        assert _ctx.state_bucket == "snt-cloud-prod-pulumi-states"
        assert _ctx.parent_role == "MyParent"

    def test_derived_values_follow_overrides(self):
        _ctx = _context(state_bucket="my-states", parent_role="MyParent")
        assert _ctx.parent_role_arn.endswith(":role/MyParent")
        assert _ctx.backend_url.startswith("s3://my-states?")


class TestBucketName:
    @pytest.mark.parametrize("platform_code", ["Snt_Cloud", "snt cloud", "-snt"])
    def test_invalid_derived_name_raises(self, platform_code: str):
        with pytest.raises(BootstrapError, match="not a valid S3 bucket name"):
            _context(platform_code=platform_code)

    def test_derived_name_too_long_raises(self):
        with pytest.raises(BootstrapError, match="not a valid S3 bucket name"):
            _context(platform_code="a" * 60)

    def test_error_names_the_bad_bucket(self):
        with pytest.raises(BootstrapError, match="Snt_Cloud-prod-pulumi-states"):
            _context(platform_code="Snt_Cloud")

    @pytest.mark.parametrize("name", ["abc", "a.b-c", "a" * 63])
    def test_pattern_accepts_valid_names(self, name: str):
        assert BootstrapContext.bucket_pattern.match(name)

    @pytest.mark.parametrize("name", ["ab", "a" * 64, "Abc", "-abc", "abc-", "a_c", ""])
    def test_pattern_rejects_invalid_names(self, name: str):
        assert not BootstrapContext.bucket_pattern.match(name)


class TestFingerprint:
    def test_is_sha256_hex(self):
        assert re.fullmatch(r"[0-9a-f]{64}", _context().fingerprint)

    def test_stable_for_same_inputs(self):
        assert _context().fingerprint == _context().fingerprint

    @pytest.mark.parametrize(
        "other",
        [
            {"parent_role": "Other"},
            {"state_bucket": "my-states"},
            {"region": "us-east-1"},
            {"account": "111111111111"},
        ],
    )
    def test_changes_with_what_bootstrap_creates(self, other: dict[str, str]):
        assert _context().fingerprint != _context(**other).fingerprint

    def test_changes_with_version(self, monkeypatch: pytest.MonkeyPatch):
        _before = _context().fingerprint
        monkeypatch.setattr(BootstrapContext, "version", BootstrapContext.version + 1)
        assert _context().fingerprint != _before

    def test_same_names_from_different_sources_match(self):
        _derived = _context()
        _explicit = _context(
            state_bucket="snt-cloud-prod-pulumi-states",
            parent_role="PulumiDeployParentRole",
        )
        assert _derived.fingerprint == _explicit.fingerprint

from __future__ import annotations

import pytest

from engine import Bootstrap, BootstrapContext, BootstrapError, ProfileError, Workspace

from ._harness import AppTree, FakeAws, client_error

PROD_ID = "111111111111"
DEV_ID = "222222222222"


@pytest.fixture
def snt(app: AppTree) -> AppTree:
    app.add_platform("snt")
    app.add_account("snt", "prod", account=PROD_ID)
    app.add_account("snt", "dev", account=DEV_ID, region="us-east-1")
    app.add_account(
        "snt",
        "ops",
        account="333333333333",
        bootstrap={"state_bucket": "ops-state", "parent_role": "OpsDeployRole"},
    )
    return app


def _context(account: str) -> BootstrapContext:
    _platform = Workspace.load().get_platform("snt")
    return BootstrapContext(_platform, _platform.get_account(account))


def _bootstrap(aws: FakeAws, account: str = "prod") -> Bootstrap:
    return Bootstrap(_context(account), session_factory=aws.session)


class TestFirstRun:
    def test_creates_bucket_and_role_named_from_the_workspace(self, snt: AppTree):
        _aws = FakeAws(PROD_ID)
        _result = _bootstrap(_aws).ensure()
        assert _result.state_bucket == "snt-prod-pulumi-states"
        assert _result.parent_role_arn == f"arn:aws:iam::{PROD_ID}:role/PulumiDeployParentRole"
        assert _result.backend_url == "s3://snt-prod-pulumi-states?region=ap-southeast-2&awssdk=v2"
        assert (_result.created_bucket, _result.created_role) == (True, True)
        assert _aws.regions == ["ap-southeast-2"]

    def test_bucket_is_private_encrypted_and_versioned(self, snt: AppTree):
        _aws = FakeAws(PROD_ID)
        _bootstrap(_aws).ensure()
        _bucket = _aws.buckets["snt-prod-pulumi-states"]
        assert all(_bucket["public_access_block"].values())
        assert _bucket["encryption"]["Rules"][0]["ApplyServerSideEncryptionByDefault"] == {
            "SSEAlgorithm": "AES256"
        }
        assert _bucket["versioning"] == "Enabled"

    def test_role_policies_name_the_state_bucket_and_the_account(self, snt: AppTree):
        _aws = FakeAws(PROD_ID)
        _bootstrap(_aws).ensure()
        _role = _aws.roles["PulumiDeployParentRole"]
        assert _role["trust"]["Statement"][0]["Principal"] == {
            "AWS": f"arn:aws:iam::{PROD_ID}:root"
        }
        _resources = [_s["Resource"] for _s in _role["policies"]["ParentRolePolicy"]["Statement"]]
        assert _resources == [
            "arn:aws:s3:::snt-prod-pulumi-states",
            "arn:aws:s3:::snt-prod-pulumi-states/*",
        ]

    def test_location_constraint_only_outside_us_east_1(self, snt: AppTree):
        _prod, _dev = FakeAws(PROD_ID), FakeAws(DEV_ID)
        _bootstrap(_prod, "prod").ensure()
        _bootstrap(_dev, "dev").ensure()
        assert _prod.buckets["snt-prod-pulumi-states"]["location"] == "ap-southeast-2"
        assert _dev.buckets["snt-dev-pulumi-states"]["location"] is None

    def test_account_file_overrides_the_names(self, snt: AppTree):
        _aws = FakeAws("333333333333")
        _result = _bootstrap(_aws, "ops").ensure()
        assert "ops-state" in _aws.buckets
        assert "OpsDeployRole" in _aws.roles
        assert _result.parent_role_arn.endswith(":role/OpsDeployRole")


class TestRerun:
    def test_second_run_changes_nothing(self, snt: AppTree):
        _aws = FakeAws(PROD_ID)
        _bootstrap(_aws).ensure()
        _aws.writes.clear()
        _result = _bootstrap(_aws).ensure()
        assert (_result.created_bucket, _result.created_role) == (False, False)
        assert _aws.writes == []

    def test_run_that_died_halfway_is_finished(self, snt: AppTree):
        _aws = FakeAws(PROD_ID)
        _aws.fail["put_bucket_encryption"] = client_error("InternalError", "PutBucketEncryption")
        with pytest.raises(BootstrapError, match="prod.*failed"):
            _bootstrap(_aws).ensure()
        assert _aws.roles == {}

        _result = _bootstrap(_aws).ensure()
        _bucket = _aws.buckets["snt-prod-pulumi-states"]
        assert (_result.created_bucket, _result.created_role) == (False, True)
        assert "encryption" in _bucket and _bucket["versioning"] == "Enabled"

    def test_role_without_its_policy_gets_the_policy(self, snt: AppTree):
        _aws = FakeAws(PROD_ID)
        _aws.fail["put_role_policy"] = client_error("InternalError", "PutRolePolicy")
        with pytest.raises(BootstrapError):
            _bootstrap(_aws).ensure()
        assert _aws.roles["PulumiDeployParentRole"]["policies"] == {}

        _result = _bootstrap(_aws).ensure()
        assert _result.created_role is False
        assert "ParentRolePolicy" in _aws.roles["PulumiDeployParentRole"]["policies"]

    def test_drifted_trust_and_permissions_are_restored(self, snt: AppTree):
        _aws = FakeAws(PROD_ID)
        _bootstrap(_aws).ensure()
        _role = _aws.roles["PulumiDeployParentRole"]
        _good = (_role["trust"], _role["policies"]["ParentRolePolicy"])
        _role["trust"] = {"Version": "2012-10-17", "Statement": []}
        _role["policies"]["ParentRolePolicy"] = {"Version": "2012-10-17", "Statement": []}

        _aws.writes.clear()
        _bootstrap(_aws).ensure()
        assert (_role["trust"], _role["policies"]["ParentRolePolicy"]) == _good
        assert sorted(_aws.writes) == ["put_role_policy", "update_assume_role_policy"]


class TestRefusals:
    def test_credentials_of_another_account(self, snt: AppTree):
        _aws = FakeAws(DEV_ID)
        with pytest.raises(BootstrapError, match=f"{DEV_ID}.*{PROD_ID}"):
            _bootstrap(_aws, "prod").ensure()
        assert _aws.writes == []

    def test_bucket_name_taken_by_someone_else(self, snt: AppTree):
        _aws = FakeAws(PROD_ID)
        _aws.foreign_buckets.add("snt-prod-pulumi-states")
        with pytest.raises(BootstrapError, match="403"):
            _bootstrap(_aws).ensure()
        assert _aws.writes == []

    def test_invalid_bucket_name_is_rejected_before_aws_is_touched(self, app: AppTree):
        app.add_platform("snt")
        app.add_account("snt", "prod", account=PROD_ID, bootstrap={"state_bucket": "ab"})
        with pytest.raises(ProfileError, match="state_bucket"):
            Workspace.load()

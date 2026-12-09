from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, NoCredentialsError

from engine.bootstrap import Bootstrap, BootstrapContext, BootstrapError
from engine.bootstrap.bootstrap import _default_session
from engine.profile import AccountProfile

ACCOUNT_ID = "758600746430"


def _error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": code}}, "Op")


def _context(**bootstrap: str) -> BootstrapContext:
    _profile = AccountProfile(
        code="prod",
        account=ACCOUNT_ID,
        region="ap-southeast-2",
        bootstrap=bootstrap,  # type: ignore[arg-type]
    )
    _platform = SimpleNamespace(code="snt-cloud")
    _account = SimpleNamespace(code="prod", profile=_profile)
    return BootstrapContext(_platform, _account)  # type: ignore[arg-type]


class _Client:
    """Records every call; `raises` maps a method to its error, `responses` to its result."""

    def __init__(
        self,
        calls: list[tuple[str, dict[str, Any]]],
        raises: dict[str, Exception],
        responses: dict[str, Any],
    ):
        self._calls = calls
        self._raises = raises
        self._responses = responses

    def __getattr__(self, name: str) -> Any:
        def _call(**kwargs: Any) -> Any:
            self._calls.append((name, kwargs))
            if name in self._raises:
                raise self._raises[name]
            return self._responses.get(name, {})

        return _call


class _Session:
    """By default everything exists and is complete; override with `raises` and `responses`."""

    def __init__(
        self,
        raises: dict[str, Exception] | None = None,
        responses: dict[str, Any] | None = None,
    ):
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.regions: list[str] = []
        self._raises: dict[str, Exception] = raises or {}
        self._responses: dict[str, Any] = {
            "get_caller_identity": {"Account": ACCOUNT_ID},
            "get_bucket_versioning": {"Status": "Enabled"},
            "get_role": {
                "Role": {"AssumeRolePolicyDocument": Bootstrap(_context())._policy("trust")}
            },
            "get_role_policy": {"PolicyDocument": Bootstrap(_context())._policy("permissions")},
            **(responses or {}),
        }

    def factory(self, region: str) -> _Session:
        self.regions.append(region)
        return self

    def client(self, _service: str) -> _Client:
        return _Client(self.calls, self._raises, self._responses)

    def names(self) -> list[str]:
        return [_name for _name, _ in self.calls]

    def kwargs(self, name: str) -> dict[str, Any]:
        return next(_kw for _name, _kw in self.calls if _name == name)


class TestDefaultSession:
    def test_uses_region_name(self, monkeypatch: pytest.MonkeyPatch):
        _seen: dict[str, Any] = {}
        monkeypatch.setattr(boto3, "Session", lambda **kwargs: _seen.update(kwargs) or "session")
        assert _default_session("eu-west-1") == "session"
        assert _seen == {"region_name": "eu-west-1"}

    def test_is_used_when_no_factory_is_given(self, monkeypatch: pytest.MonkeyPatch):
        _session = _Session()
        monkeypatch.setattr(
            boto3, "Session", lambda **kwargs: _session.factory(kwargs["region_name"])
        )
        Bootstrap(_context()).ensure()
        assert _session.regions == ["ap-southeast-2"]


class TestPolicy:
    def test_trust_allows_the_account_root(self):
        _trust = Bootstrap(_context())._policy("trust")
        _statement = _trust["Statement"][0]
        assert _statement["Effect"] == "Allow"
        assert _statement["Action"] == "sts:AssumeRole"
        assert _statement["Principal"] == {"AWS": f"arn:aws:iam::{ACCOUNT_ID}:root"}

    def test_permissions_cover_state_bucket_only(self):
        _policy = Bootstrap(_context())._policy("permissions")
        _resources = [_s["Resource"] for _s in _policy["Statement"]]
        assert _resources == [
            "arn:aws:s3:::snt-cloud-prod-pulumi-states",
            "arn:aws:s3:::snt-cloud-prod-pulumi-states/*",
        ]

    def test_policy_is_json_serialisable(self):
        json.dumps(Bootstrap(_context())._policy("permissions"))

    def _with_file(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str) -> Bootstrap:
        _target = tmp_path / "policy.yml"
        _target.write_text(text, encoding="utf-8")
        monkeypatch.setattr(Bootstrap, "policy_file", _target)
        return Bootstrap(_context())

    def test_missing_section_raises(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
        _bootstrap = self._with_file(monkeypatch, tmp_path, "trust:\n  Version: x\n")
        with pytest.raises(BootstrapError, match="top-level mapping 'permissions'"):
            _bootstrap._policy("permissions")

    def test_section_must_be_a_mapping(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
        _bootstrap = self._with_file(monkeypatch, tmp_path, "trust:\n  - a\n")
        with pytest.raises(BootstrapError, match="top-level mapping 'trust'"):
            _bootstrap._policy("trust")

    def test_file_must_be_a_mapping(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
        _bootstrap = self._with_file(monkeypatch, tmp_path, "- a\n- b\n")
        with pytest.raises(BootstrapError, match="policy.yml"):
            _bootstrap._policy("trust")

    def test_template_values_are_filled(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
        _bootstrap = self._with_file(
            monkeypatch,
            tmp_path,
            'trust:\n  r: "{{ region }}"\n  a: "{{ account_id }}"\n  b: "{{ state_bucket }}"\n',
        )
        assert _bootstrap._policy("trust") == {
            "r": "ap-southeast-2",
            "a": ACCOUNT_ID,
            "b": "snt-cloud-prod-pulumi-states",
        }


class TestEnsure:
    def _bootstrap(self, session: _Session, **bootstrap: str) -> Bootstrap:
        return Bootstrap(_context(**bootstrap), session_factory=session.factory)

    def test_creates_bucket_and_role(self):
        _session = _Session(
            raises={
                "head_bucket": _error("404"),
                "get_role": _error("NoSuchEntity"),
                "get_role_policy": _error("NoSuchEntity"),
            },
            responses={"get_bucket_versioning": {}},
        )
        _result = self._bootstrap(_session).ensure()

        assert _result.created_bucket is True
        assert _result.created_role is True
        assert _session.regions == ["ap-southeast-2"]
        assert _session.kwargs("create_bucket")["CreateBucketConfiguration"] == {
            "LocationConstraint": "ap-southeast-2"
        }
        assert _session.kwargs("create_role")["RoleName"] == "PulumiDeployParentRole"
        assert _session.kwargs("put_role_policy")["PolicyName"] == "ParentRolePolicy"
        assert _session.kwargs("put_bucket_versioning")["VersioningConfiguration"] == {
            "Status": "Enabled"
        }
        assert all(
            _session.kwargs("put_public_access_block")["PublicAccessBlockConfiguration"].values()
        )

    def test_us_east_1_has_no_location_constraint(self):
        _session = _Session(
            raises={"head_bucket": _error("404")},
            responses={"get_bucket_versioning": {}},
        )
        _ctx = _context()
        _ctx.region = "us-east-1"
        Bootstrap(_ctx, session_factory=_session.factory).ensure()
        assert "CreateBucketConfiguration" not in _session.kwargs("create_bucket")

    def test_complete_setup_only_reads(self):
        _session = _Session()
        _result = self._bootstrap(_session).ensure()

        assert _result.created_bucket is False
        assert _result.created_role is False
        assert _session.names() == [
            "get_caller_identity",
            "head_bucket",
            "get_bucket_versioning",
            "get_role",
            "get_role_policy",
        ]

    def test_unfinished_bucket_is_completed_versioning_last(self):
        _session = _Session(responses={"get_bucket_versioning": {}})
        _result = self._bootstrap(_session).ensure()

        assert _result.created_bucket is False
        _names = _session.names()
        assert "create_bucket" not in _names
        assert _names.index("put_public_access_block") < _names.index("put_bucket_versioning")
        assert _names.index("put_bucket_encryption") < _names.index("put_bucket_versioning")

    def test_role_without_policy_gets_policy(self):
        _session = _Session(raises={"get_role_policy": _error("NoSuchEntity")})
        _result = self._bootstrap(_session).ensure()

        assert _result.created_role is False
        assert "create_role" not in _session.names()
        assert "put_role_policy" in _session.names()

    def test_changed_policy_is_replaced(self):
        _session = _Session(
            responses={"get_role_policy": {"PolicyDocument": {"Version": "x", "Statement": []}}}
        )
        self._bootstrap(_session).ensure()
        _put = json.loads(_session.kwargs("put_role_policy")["PolicyDocument"])
        assert _put == Bootstrap(_context())._policy("permissions")

    def test_changed_trust_is_replaced(self):
        _session = _Session(
            responses={"get_role": {"Role": {"AssumeRolePolicyDocument": {"Version": "x"}}}}
        )
        self._bootstrap(_session).ensure()
        _put = json.loads(_session.kwargs("update_assume_role_policy")["PolicyDocument"])
        assert _put == Bootstrap(_context())._policy("trust")

    def test_created_role_gets_trust_from_yaml(self):
        _session = _Session(raises={"get_role": _error("NoSuchEntity")})
        self._bootstrap(_session).ensure()
        _trust = json.loads(_session.kwargs("create_role")["AssumeRolePolicyDocument"])
        assert _trust["Statement"][0]["Principal"] == {"AWS": f"arn:aws:iam::{ACCOUNT_ID}:root"}
        assert "update_assume_role_policy" not in _session.names()

    def test_policy_is_filled_from_yaml(self):
        _policy = Bootstrap(_context(state_bucket="my-states"))._policy("permissions")
        _resources = [_s["Resource"] for _s in _policy["Statement"]]
        assert _resources == ["arn:aws:s3:::my-states", "arn:aws:s3:::my-states/*"]

    def test_names_come_from_settings(self):
        _session = _Session()
        self._bootstrap(_session, state_bucket="my-states", parent_role="MyParent").ensure()
        assert _session.kwargs("head_bucket")["Bucket"] == "my-states"
        assert _session.kwargs("get_role")["RoleName"] == "MyParent"

    def test_failure_is_wrapped(self):
        _session = _Session(
            raises={"put_bucket_versioning": _error("AccessDenied")},
            responses={"get_bucket_versioning": {}},
        )
        with pytest.raises(BootstrapError, match="AccessDenied"):
            self._bootstrap(_session).ensure()

    def test_wrong_account_is_rejected_before_any_change(self):
        _session = _Session()
        _bootstrap = self._bootstrap(_session)
        _bootstrap.context.account_id = "111111111111"
        with pytest.raises(BootstrapError, match="Credentials belong to account"):
            _bootstrap.ensure()
        assert _session.names() == ["get_caller_identity"]

    def test_bucket_taken_by_another_account(self):
        _session = _Session(raises={"head_bucket": _error("403")})
        with pytest.raises(BootstrapError, match="403"):
            self._bootstrap(_session).ensure()
        assert "create_bucket" not in _session.names()

    def test_lost_create_race_counts_as_existing(self):
        _session = _Session(
            raises={
                "head_bucket": _error("404"),
                "create_bucket": _error("BucketAlreadyOwnedByYou"),
                "get_role": _error("NoSuchEntity"),
                "create_role": _error("EntityAlreadyExists"),
            }
        )
        _result = self._bootstrap(_session).ensure()
        assert _result.created_bucket is False
        assert _result.created_role is False

    def test_result_describes_the_account(self):
        _result = self._bootstrap(
            _Session(), state_bucket="my-states", parent_role="MyParent"
        ).ensure()
        assert _result.state_bucket == "my-states"
        assert _result.backend_url == "s3://my-states?region=ap-southeast-2&awssdk=v2"
        assert _result.parent_role_arn == f"arn:aws:iam::{ACCOUNT_ID}:role/MyParent"

    def test_complete_setup_makes_no_changes(self):
        _session = _Session()
        self._bootstrap(_session).ensure()
        _writes = [_n for _n in _session.names() if _n.startswith(("create_", "put_", "update_"))]
        assert _writes == []

    @pytest.mark.parametrize("code", ["404", "NoSuchBucket", "NotFound"])
    def test_missing_bucket_codes_create_the_bucket(self, code: str):
        _session = _Session(
            raises={"head_bucket": _error(code)},
            responses={"get_bucket_versioning": {}},
        )
        _result = self._bootstrap(_session).ensure()
        assert _result.created_bucket is True
        assert "create_bucket" in _session.names()

    def test_new_bucket_is_secured_before_versioning(self):
        _session = _Session(
            raises={"head_bucket": _error("404")},
            responses={"get_bucket_versioning": {}},
        )
        self._bootstrap(_session).ensure()
        _names = _session.names()
        assert _names.index("create_bucket") < _names.index("put_public_access_block")
        assert _names.index("put_public_access_block") < _names.index("put_bucket_versioning")
        _rules = _session.kwargs("put_bucket_encryption")["ServerSideEncryptionConfiguration"][
            "Rules"
        ]
        assert _rules[0]["ApplyServerSideEncryptionByDefault"] == {"SSEAlgorithm": "AES256"}

    def test_create_bucket_failure_is_wrapped(self):
        _session = _Session(
            raises={"head_bucket": _error("404"), "create_bucket": _error("AccessDenied")},
        )
        with pytest.raises(BootstrapError, match="AccessDenied"):
            self._bootstrap(_session).ensure()
        assert "put_bucket_versioning" not in _session.names()

    def test_new_role_gets_trust_and_policy(self):
        _session = _Session(
            raises={"get_role": _error("NoSuchEntity"), "get_role_policy": _error("NoSuchEntity")},
        )
        _result = self._bootstrap(_session).ensure()
        assert _result.created_role is True
        _names = _session.names()
        assert _names.index("create_role") < _names.index("put_role_policy")

    def test_matching_trust_is_not_updated(self):
        _session = _Session()
        self._bootstrap(_session).ensure()
        assert "update_assume_role_policy" not in _session.names()
        assert "put_role_policy" not in _session.names()

    @pytest.mark.parametrize(
        "name", ["get_role", "create_role", "get_role_policy", "put_role_policy"]
    )
    def test_iam_failure_is_wrapped(self, name: str):
        _raises = {name: _error("AccessDenied")}
        if name == "create_role":
            _raises["get_role"] = _error("NoSuchEntity")
        if name == "put_role_policy":
            _raises["get_role_policy"] = _error("NoSuchEntity")
        with pytest.raises(BootstrapError, match="AccessDenied"):
            self._bootstrap(_Session(raises=_raises)).ensure()

    def test_failure_names_the_account(self):
        _session = _Session(raises={"head_bucket": _error("403")})
        with pytest.raises(BootstrapError, match="account 'prod'"):
            self._bootstrap(_session).ensure()

    def test_failure_keeps_the_cause(self):
        _session = _Session(raises={"head_bucket": _error("403")})
        with pytest.raises(BootstrapError) as _info:
            self._bootstrap(_session).ensure()
        assert isinstance(_info.value.__cause__, ClientError)

    def test_missing_credentials_are_wrapped(self):
        _session = _Session(raises={"get_caller_identity": NoCredentialsError()})
        with pytest.raises(BootstrapError, match="credentials"):
            self._bootstrap(_session).ensure()

    def test_wrong_account_error_names_both_accounts(self):
        _session = _Session(responses={"get_caller_identity": {"Account": "111111111111"}})
        with pytest.raises(BootstrapError, match=f"111111111111.*{ACCOUNT_ID}"):
            self._bootstrap(_session).ensure()

    def test_lost_role_race_still_attaches_policy(self):
        _session = _Session(
            raises={
                "get_role": _error("NoSuchEntity"),
                "create_role": _error("EntityAlreadyExists"),
            },
            responses={"get_role_policy": {"PolicyDocument": {}}},
        )
        _result = self._bootstrap(_session).ensure()
        assert _result.created_role is False
        assert "put_role_policy" in _session.names()

    def test_error_code_without_error_payload(self):
        assert Bootstrap._error_code(ClientError({}, "Op")) == ""

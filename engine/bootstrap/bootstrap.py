from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import boto3
import yaml
from botocore.exceptions import BotoCoreError, ClientError
from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from ._errors import BootstrapError
from .context import BootstrapContext
from .result import BootstrapResult

type SessionFactory = Callable[[str], Any]

_MISSING_BUCKET_CODES: frozenset[str] = frozenset({"404", "NoSuchBucket", "NotFound"})
_JINJA = SandboxedEnvironment(undefined=StrictUndefined)


def _default_session(region: str) -> boto3.Session:
    return boto3.Session(region_name=region)


class Bootstrap:
    """
    Account-level bootstrap: the Pulumi state bucket and the parent role.

    `ensure` is idempotent and asks AWS every time: it only reads when the bucket and role
    are already set up, and creates or completes whatever is missing. Run it before
    `pulumi login`, since the state bucket must exist first.

    Credentials come from the default boto3 chain (e.g. `AWS_PROFILE`); the caller must be
    allowed to manage S3 buckets and IAM roles in the account, and must be in that account.

    The bucket is private, versioned and encrypted. Who may assume the parent role and what
    it may do are both in `parent-role-policy.yml`; an existing role whose trust or attached
    policy differs from it is updated. Other settings of a bucket or role that already exist
    and are complete are not touched.

    Args:
    ----------
        context (BootstrapContext):
            Account being bootstrapped
        session_factory (SessionFactory | None):
            Builds the boto3 session, default is `boto3.Session`

    Methods:
    ----------
        ensure (BootstrapResult):
            e.g. `Bootstrap(context).ensure()`;
            raises BootstrapError on any AWS failure or a wrong account

    """

    policy_name: str = "ParentRolePolicy"
    policy_file: Path = Path(__file__).with_name("parent-role-policy.yml")

    def __init__(
        self,
        context: BootstrapContext,
        session_factory: SessionFactory | None = None,
    ) -> None:
        self.context: BootstrapContext = context
        self._session_factory: SessionFactory = session_factory or _default_session

    def ensure(self) -> BootstrapResult:
        _context: BootstrapContext = self.context
        try:
            _session: Any = self._session_factory(_context.region)
            self._check_account(_session.client("sts"))
            _created_bucket: bool = self._ensure_bucket(_session.client("s3"))
            _created_role: bool = self._ensure_parent_role(_session.client("iam"))
        except (ClientError, BotoCoreError) as e:
            _msg: str = f"Bootstrap of account '{_context.account.code}' failed: {e}"
            raise BootstrapError(_msg) from e

        return BootstrapResult(
            state_bucket=_context.state_bucket,
            backend_url=_context.backend_url,
            parent_role_arn=_context.parent_role_arn,
            created_bucket=_created_bucket,
            created_role=_created_role,
        )

    def _check_account(
        self,
        sts: Any,
    ) -> None:
        # Guards against bootstrapping the wrong account with a stray profile
        _actual: str = sts.get_caller_identity()["Account"]
        _expected: str = self.context.account_id
        if _actual != _expected:
            _msg: str = (
                f"Credentials belong to account {_actual}, "
                f"but '{self.context.account.code}' is {_expected}"
            )
            raise BootstrapError(_msg)

    @staticmethod
    def _error_code(error: ClientError) -> str:
        return str(error.response.get("Error", {}).get("Code", ""))

    def _ensure_bucket(
        self,
        s3: Any,
    ) -> bool:
        _state_bucket: str = self.context.state_bucket
        _created: bool = False
        try:
            s3.head_bucket(Bucket=_state_bucket)
        except ClientError as e:
            if self._error_code(e) not in _MISSING_BUCKET_CODES:
                # e.g. 403: the name is taken by another account
                raise
            _created = self._create_bucket(s3)

        # Versioning is applied last,
        # so anything but "Enabled" means a run that died halfway
        if s3.get_bucket_versioning(Bucket=_state_bucket).get("Status") != "Enabled":
            self._secure_bucket(s3)
        return _created

    def _secure_bucket(
        self,
        s3: Any,
    ) -> None:
        _state_bucket: str = self.context.state_bucket
        s3.put_public_access_block(
            Bucket=_state_bucket,
            PublicAccessBlockConfiguration={
                "BlockPublicAcls": True,
                "IgnorePublicAcls": True,
                "BlockPublicPolicy": True,
                "RestrictPublicBuckets": True,
            },
        )
        s3.put_bucket_encryption(
            Bucket=_state_bucket,
            ServerSideEncryptionConfiguration={
                "Rules": [
                    {
                        "ApplyServerSideEncryptionByDefault": {
                            "SSEAlgorithm": "AES256",
                        },
                    },
                ],
            },
        )
        s3.put_bucket_versioning(
            Bucket=_state_bucket,
            VersioningConfiguration={"Status": "Enabled"},
        )

    def _create_bucket(
        self,
        s3: Any,
    ) -> bool:
        _region: str = self.context.region
        _kwargs: dict[str, Any] = {"Bucket": self.context.state_bucket}
        # us-east-1 is the only region that rejects a LocationConstraint
        if _region != "us-east-1":
            _kwargs["CreateBucketConfiguration"] = {"LocationConstraint": _region}
        try:
            s3.create_bucket(**_kwargs)
        except ClientError as e:
            if self._error_code(e) == "BucketAlreadyOwnedByYou":
                return False
            raise
        return True

    def _policy(
        self,
        section: str,
    ) -> dict[str, Any]:
        _context: BootstrapContext = self.context
        _raw: str = self.policy_file.read_text(encoding="utf-8")
        _rendered: str = _JINJA.from_string(_raw).render(
            state_bucket=_context.state_bucket,
            account_id=_context.account_id,
            region=_context.region,
        )
        _data: Any = yaml.safe_load(_rendered)
        _policy: Any = _data.get(section) if isinstance(_data, dict) else None
        if not isinstance(_policy, dict):
            _msg: str = f"{self.policy_file.name} must have a top-level mapping '{section}'"
            raise BootstrapError(_msg)
        return _policy

    def _ensure_parent_role(
        self,
        iam: Any,
    ) -> bool:
        _role_name: str = self.context.parent_role
        _role_created: bool = False
        _trust: dict[str, Any] = self._policy("trust")
        try:
            _role: Any = iam.get_role(RoleName=_role_name)["Role"]
        except ClientError as e:
            if self._error_code(e) != "NoSuchEntity":
                raise
            _role_created = self._create_role(iam, _trust)
        else:
            if _role["AssumeRolePolicyDocument"] != _trust:
                iam.update_assume_role_policy(
                    RoleName=_role_name,
                    PolicyDocument=json.dumps(_trust),
                )

        # Checked apart from the role,
        # so a run that died after creating it is finished
        _wanted: dict[str, Any] = self._policy("permissions")
        try:
            _attached: Any = iam.get_role_policy(
                RoleName=_role_name,
                PolicyName=self.policy_name,
            )["PolicyDocument"]
        except ClientError as e:
            if self._error_code(e) != "NoSuchEntity":
                raise
            _attached = None
        if _attached != _wanted:
            iam.put_role_policy(
                RoleName=_role_name,
                PolicyName=self.policy_name,
                PolicyDocument=json.dumps(_wanted),
            )
        return _role_created

    def _create_role(
        self,
        iam: Any,
        trust: dict[str, Any],
    ) -> bool:
        try:
            iam.create_role(
                RoleName=self.context.parent_role,
                AssumeRolePolicyDocument=json.dumps(trust),
                Description="Parent role of Pulumi deployments",
            )
        except ClientError as e:
            if self._error_code(e) == "EntityAlreadyExists":
                return False
            raise
        return True

from __future__ import annotations

import hashlib
import json
import re
from re import Pattern
from typing import Any, ClassVar

from engine.workspace import Account, Platform

from ._errors import BootstrapError


class BootstrapContext:
    """
    What bootstrapping one account of a platform needs, read-only.

    Args:
    ----------
        platform (Platform), account (Account):
            Source objects, never mutated

    Attributes:
    ----------
        account_id (str):
            AWS account id
        region (str):
            AWS region
        state_bucket (str):
            `account.yml` `bootstrap.state_bucket`, else `<platform code>-<account code>-pulumi-states`
        parent_role (str):
            `account.yml` `bootstrap.parent_role`, else `PulumiDeployParentRole`
        parent_role_arn (str):
            ARN of the parent role
        backend_url (str):
            Pulumi backend URL of the state bucket, for `pulumi login`
        fingerprint (str):
            Hash of everything bootstrap creates; changes when any of it does

    Raises:
    ----------
        BootstrapError:
            The derived state bucket name is not a valid S3 bucket name

    """

    default_parent_role: ClassVar[str] = "PulumiDeployParentRole"
    bucket_pattern: ClassVar[Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
    # Bump when bootstrap starts creating something new, so cached skips are dropped
    version: ClassVar[int] = 1

    def __init__(
        self,
        platform: Platform,
        account: Account,
    ) -> None:
        self.platform: Platform = platform
        self.account: Account = account
        _setting = account.profile.bootstrap

        self.account_id: str = account.profile.account
        self.region: str = account.profile.region
        self.state_bucket: str = self._resolve_state_bucket(_setting)
        self.parent_role: str = _setting.parent_role or self.default_parent_role
        if not self.bucket_pattern.match(self.state_bucket):
            _msg: str = (
                f"State bucket name '{self.state_bucket}' is not a valid S3 bucket name; "
                f"set `bootstrap.state_bucket` in the account yml file"
            )
            raise BootstrapError(_msg)

    def _resolve_state_bucket(
        self,
        setting: Any,
    ) -> str:
        if not getattr(setting, "state_bucket", None):
            _pcode: str = self.platform.code
            _acode: str = self.account.code
            _bucket: str = f"{_pcode}-{_acode}-pulumi-states"
        else:
            _bucket: str = setting.state_bucket
        return _bucket

    @property
    def parent_role_arn(self) -> str:
        return f"arn:aws:iam::{self.account_id}:role/{self.parent_role}"

    @property
    def backend_url(self) -> str:
        return f"s3://{self.state_bucket}?region={self.region}&awssdk=v2"

    @property
    def fingerprint(self) -> str:
        _payload: str = json.dumps(
            {
                "version": self.version,
                "account_id": self.account_id,
                "region": self.region,
                "state_bucket": self.state_bucket,
                "parent_role": self.parent_role,
            },
            sort_keys=True,
        )
        _encoded: bytes = _payload.encode("utf-8")
        _hash: str = hashlib.sha256(_encoded).hexdigest()
        return _hash

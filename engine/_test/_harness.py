from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pulumi
import pytest
import yaml
from botocore.exceptions import ClientError

from engine.stack.testing import StackMocks, _ensure_event_loop
from engine.workspace import StackCoord


class AppTree:
    """
    An app root on disk, built from codes; every directory is named after its code.

    """

    def __init__(self, home: Path) -> None:
        self.home: Path = home
        (home / "platforms").mkdir(parents=True)

    def platform_dir(self, platform: str) -> Path:
        return self.home / "platforms" / platform

    def add_platform(
        self,
        code: str,
        env: Mapping[str, str] | None = None,
        **fields: Any,
    ) -> Path:
        return self._write(self.platform_dir(code), "platform", {"code": code, **fields}, env)

    def add_account(
        self,
        platform: str,
        code: str,
        account: str = "111111111111",
        region: str = "ap-southeast-2",
        env: Mapping[str, str] | None = None,
        **fields: Any,
    ) -> Path:
        return self._write(
            self.platform_dir(platform) / "accounts" / code,
            "account",
            {"code": code, "account": account, "region": region, **fields},
            env,
        )

    def add_module(
        self,
        platform: str,
        code: str,
        upstream: tuple[str, ...] = (),
        env: Mapping[str, str] | None = None,
        **fields: Any,
    ) -> Path:
        if upstream:
            fields["upstream_modules"] = list(upstream)
        return self._write(
            self.platform_dir(platform) / "modules" / code,
            "module",
            {"code": code, **fields},
            env,
        )

    @staticmethod
    def _write(
        directory: Path,
        kind: str,
        content: dict[str, Any],
        env: Mapping[str, str] | None,
    ) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{kind}.yml").write_text(yaml.safe_dump({kind: content}), encoding="utf-8")
        if env:
            _lines: str = "".join(f"{_k}={_v}\n" for _k, _v in env.items())
            (directory / f"{kind}.env").write_text(_lines, encoding="utf-8")
        return directory


class PulumiHarness:
    """
    The Pulumi engine mocked for one stack at a time, for programs built from files on disk.

    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.mocks: StackMocks = StackMocks()
        self.exported: dict[str, Any] = {}
        monkeypatch.setattr(pulumi, "export", self.exported.__setitem__)

    def start(
        self,
        coord: StackCoord,
        stack_references: Mapping[str, Mapping[str, Any]] | None = None,
        project: str | None = None,
    ) -> StackMocks:
        # Each stack starts from a clean engine, as Pulumi runs one stack per process
        pulumi.runtime.settings.reset_options()
        _ensure_event_loop()
        self.exported.clear()
        self.mocks = StackMocks(
            stack_references={_k: dict(_v) for _k, _v in (stack_references or {}).items()},
        )
        pulumi.runtime.set_mocks(
            self.mocks,
            project=project or coord.project,
            stack=coord.stackname,
            preview=False,
        )
        return self.mocks

    def run(self, program: Callable[[], Any]) -> Any:
        _result: list[Any] = []

        @pulumi.runtime.test
        def _run() -> None:
            _result.append(program())

        _run()
        return _result[0]

    def resolve(self, value: Any) -> Any:
        _result: list[Any] = []

        @pulumi.runtime.test
        def _run() -> pulumi.Output[None]:
            return pulumi.Output.from_input(value).apply(_result.append)

        _run()
        return _result[0]

    def exports(self) -> dict[str, Any]:
        return {_k: self.resolve(_v) for _k, _v in self.exported.items()}

    def stop(self) -> None:
        pulumi.runtime.settings.reset_options()


def client_error(code: str, operation: str = "Op") -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": code}}, operation)


class FakeAws:
    """
    In-memory STS, S3 and IAM, as much as `Bootstrap` uses.

    `writes` lists every call that changes state; `fail` maps a method to an error raised
    the next time it is called, once.

    """

    def __init__(self, account_id: str) -> None:
        self.account_id: str = account_id
        self.buckets: dict[str, dict[str, Any]] = {}
        self.roles: dict[str, dict[str, Any]] = {}
        self.foreign_buckets: set[str] = set()
        self.writes: list[str] = []
        self.regions: list[str] = []
        self.fail: dict[str, Exception] = {}

    def session(self, region: str) -> FakeAws:
        self.regions.append(region)
        return self

    def client(self, _service: str) -> FakeAws:
        return self

    def _write(self, method: str) -> None:
        if method in self.fail:
            raise self.fail.pop(method)
        self.writes.append(method)

    # STS
    def get_caller_identity(self) -> dict[str, str]:
        return {"Account": self.account_id}

    # S3
    def head_bucket(self, Bucket: str) -> dict:
        if Bucket in self.foreign_buckets:
            raise client_error("403", "HeadBucket")
        if Bucket not in self.buckets:
            raise client_error("404", "HeadBucket")
        return {}

    def create_bucket(self, Bucket: str, **kwargs: Any) -> dict:
        self._write("create_bucket")
        self.buckets[Bucket] = {
            "location": kwargs.get("CreateBucketConfiguration", {}).get("LocationConstraint"),
        }
        return {}

    def put_public_access_block(self, Bucket: str, PublicAccessBlockConfiguration: dict) -> None:
        self._write("put_public_access_block")
        self.buckets[Bucket]["public_access_block"] = PublicAccessBlockConfiguration

    def put_bucket_encryption(self, Bucket: str, ServerSideEncryptionConfiguration: dict) -> None:
        self._write("put_bucket_encryption")
        self.buckets[Bucket]["encryption"] = ServerSideEncryptionConfiguration

    def put_bucket_versioning(self, Bucket: str, VersioningConfiguration: dict) -> None:
        self._write("put_bucket_versioning")
        self.buckets[Bucket]["versioning"] = VersioningConfiguration["Status"]

    def get_bucket_versioning(self, Bucket: str) -> dict:
        _status = self.buckets[Bucket].get("versioning")
        return {"Status": _status} if _status else {}

    # IAM
    def get_role(self, RoleName: str) -> dict:
        if RoleName not in self.roles:
            raise client_error("NoSuchEntity", "GetRole")
        return {"Role": {"AssumeRolePolicyDocument": self.roles[RoleName]["trust"]}}

    def create_role(self, RoleName: str, AssumeRolePolicyDocument: str, **_: Any) -> dict:
        self._write("create_role")
        self.roles[RoleName] = {"trust": json.loads(AssumeRolePolicyDocument), "policies": {}}
        return {}

    def update_assume_role_policy(self, RoleName: str, PolicyDocument: str) -> None:
        self._write("update_assume_role_policy")
        self.roles[RoleName]["trust"] = json.loads(PolicyDocument)

    def get_role_policy(self, RoleName: str, PolicyName: str) -> dict:
        _policies: dict = self.roles[RoleName]["policies"]
        if PolicyName not in _policies:
            raise client_error("NoSuchEntity", "GetRolePolicy")
        return {"PolicyDocument": _policies[PolicyName]}

    def put_role_policy(self, RoleName: str, PolicyName: str, PolicyDocument: str) -> None:
        self._write("put_role_policy")
        self.roles[RoleName]["policies"][PolicyName] = json.loads(PolicyDocument)

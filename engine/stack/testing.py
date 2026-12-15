from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

import pulumi
import pytest

from .context import StackContext
from .framework import StackFramework

_owned_loop: asyncio.AbstractEventLoop | None = None


def _ensure_event_loop() -> None:
    # One loop for all engines: closing one drops coroutines Pulumi still has pending.
    # Owned here because `get_event_loop()` is deprecated when none is current.
    global _owned_loop
    if _owned_loop is None or _owned_loop.is_closed():
        _owned_loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_owned_loop)


@dataclass(frozen=True)
class RecordedResource:
    """
    One resource registered with the mocked Pulumi engine.

    """

    type: str
    name: str
    inputs: dict[str, Any]
    id: str | None = None


@dataclass
class StackMocks(pulumi.runtime.Mocks):
    """
    Pulumi mocks that record every resource and echo its inputs back as outputs.

    `stack_references` maps a qualified stack name to the outputs its `StackReference` yields.

    """

    stack_references: dict[str, dict[str, Any]] = field(default_factory=dict)
    recorded: list[RecordedResource] = field(default_factory=list)

    def new_resource(
        self,
        args: pulumi.runtime.MockResourceArgs,
    ) -> tuple[str | None, dict]:
        _id: str = f"{args.name}_id"
        _state: dict[str, Any] = dict(args.inputs)
        if args.typ == "pulumi:pulumi:StackReference":
            _stackname: str = args.inputs["name"]
            _state["outputs"] = self.stack_references.get(_stackname, {})
        if args.typ == "random:index/randomBytes:RandomBytes":
            _state["hex"] = args.name.encode().hex()
        if args.typ == "aws:s3/bucket:Bucket":
            _state["arn"] = f"arn:aws:s3:::{args.inputs['bucket']}"
        _recorded: RecordedResource = RecordedResource(
            type=args.typ,
            name=args.name,
            inputs=dict(args.inputs),
            id=_id,
        )
        self.recorded.append(_recorded)
        return _id, _state

    def call(
        self,
        args: pulumi.runtime.MockCallArgs,
    ) -> tuple[dict, list[tuple[str, str]] | None]:
        # Pulumi iterates the failures,
        # so `None` breaks any invoke such as `ssm.get_parameter`
        return {}, []


class StackTestCase:
    """
    Base of a module's stack tests: a real `StackContext` and the Pulumi engine mocked.

    Subclass it as `class TestStack(StackTestCase)`, set the class attributes you need, then
    `self.build(Stack)` and assert on `self.resources_of(...)` / `self.resolve(...)`.

    Attributes:
    ----------
        platform, account, module (str):
            Codes of the stack coordinate
        account_id, region (str):
            What the stack's AWS provider is pinned to
        resources, tags (dict):
            Module layer of the context's `resources` and `tags`
        upstream_modules (tuple[str, ...]):
            Modules the stack may call `upstream()` on
        stack_references (dict[str, dict]):
            Outputs of upstream stacks, keyed by qualified stack name
        dotenv (dict[str, str]):
            Module layer of the context's env

    Methods:
    ----------
        make_context (StackContext):
            A context from the class attributes; keywords override them
        build (StackFramework):
            Builds the stack under the mocked engine and waits for every resource to register
        resolve (Any):
            The plain value of a Pulumi output (or a dict/list holding some)
        resources_of (list[RecordedResource]):
            Registered resources, optionally of one Pulumi type
        resource (RecordedResource):
            The one resource of that name, raises LookupError otherwise

    Example:
    ----------
        ```python
        from engine.stack.testing import StackTestCase
        from storage.module import Stack  # the module's concrete stack


        class TestStorageStack(StackTestCase):
            # Coordinate and config of the stack under test
            module = "storage"
            resources = {"bucket": {"data": {"name": "prod-data"}}}
            tags = {"env": "prod"}

            def test_creates_data_bucket(self):
                self.build(Stack)
                _bucket = self.resource("bucket/data", "aws:s3/bucket:Bucket")
                assert _bucket.inputs["bucket"] == "prod-data"
                assert _bucket.inputs["tags"]["Name"] == "prod-data"

            def test_exports_bucket_name(self):
                _stack = self.build(Stack)
                # Outputs are Pulumi values; `resolve` turns them into plain ones
                assert self.resolve(_stack.outputs["data_bucket_name"]) == "prod-data"

            def test_other_region(self):
                # Override part of the context for a single test
                _context = self.make_context(region="us-east-1")
                self.build(Stack, context=_context)
                assert self.resource("aws").inputs["region"] == "us-east-1"


        class TestStackWithUpstream(StackTestCase):
            # Only declared modules can be used with `stack.upstream(...)`
            module = "compute"
            upstream_modules = ("network",)
            # Outputs of the upstream stack, keyed by its qualified stack name
            stack_references = {
                "organization/network/snt-prod-network-stack": {"vpc/main/id": "vpc-1"},
            }

            def test_reads_vpc_id(self):
                _stack = self.build(Stack)
                assert self.resolve(_stack.outputs["vpc_id"]) == "vpc-1"
        ```

    Notes:
    ----------
        - Run with plain `pytest`; the engine mock is set up and reset around every test
        - Recorded resources hold only type, name and inputs; options such as `protect`
          are not visible, check them on the resource object itself
        - Provider inputs are JSON-encoded strings, e.g. `json.loads(inputs["allowedAccountIds"])`

    """

    platform: ClassVar[str] = "snt"
    account: ClassVar[str] = "prod"
    account_name: ClassVar[str] = "snt-cloud-prod"
    module: ClassVar[str] = "storage"
    account_id: ClassVar[str] = "123456789012"
    region: ClassVar[str] = "ap-southeast-2"
    resources: ClassVar[dict[str, Any]] = {}
    tags: ClassVar[dict[str, str]] = {}
    upstream_modules: ClassVar[tuple[str, ...]] = ()
    stack_references: ClassVar[dict[str, dict[str, Any]]] = {}
    dotenv: ClassVar[dict[str, str]] = {}

    @pytest.fixture(autouse=True)
    def _engine(
        self,
        tmp_path: Path,
    ) -> Iterator[None]:
        self.homepath: Path = tmp_path
        self.context: StackContext = self.make_context()
        self.mocks: StackMocks = StackMocks(stack_references=self._stack_refs())

        # Another test may have closed the loop;
        # Pulumi needs a current one
        _ensure_event_loop()
        pulumi.runtime.set_mocks(
            self.mocks,
            project=self.context.project,
            stack=self.context.stackname,
            preview=False,
        )
        yield
        pulumi.runtime.settings.reset_options()

    def _stack_refs(self) -> dict[str, dict[str, Any]]:
        _result: dict[str, dict[str, Any]] = {}
        for k, v in self.stack_references.items():
            _result[k] = dict(v)
        return _result

    def make_context(self, **overrides: Any) -> StackContext:
        _opts: dict[str, Any] = {
            "platform": self.platform,
            "account": self.account,
            "account_name": self.account_name,
            "module": self.module,
            "account_id": self.account_id,
            "region": self.region,
            "resources": self.resources,
            "tags": self.tags,
            "upstream_modules": self.upstream_modules,
            "dotenv": self.dotenv,
            **overrides,
        }
        _empty = {"resources": {}, "tags": {}, "envfile": {}}
        return StackContext(
            platform=SimpleNamespace(
                code=_opts["platform"],
                name=_opts["platform"],
                **_empty,
            ),  # type: ignore[arg-type]
            account=SimpleNamespace(  # type: ignore[arg-type]
                code=_opts["account"],
                name=_opts["account_name"],
                profile=SimpleNamespace(
                    account=_opts["account_id"],
                    region=_opts["region"],
                ),
                **_empty,
            ),
            module=SimpleNamespace(  # type: ignore[arg-type]
                code=_opts["module"],
                homepath=getattr(self, "homepath", Path.cwd()),
                profile=SimpleNamespace(
                    upstream_modules=tuple(_opts["upstream_modules"]),
                ),
                resources=_opts["resources"],
                tags=_opts["tags"],
                envfile=_opts["dotenv"],
            ),
        )

    def build(
        self,
        stack_class: type[StackFramework],
        context: StackContext | None = None,
    ) -> StackFramework:
        _context: StackContext = context or self.context
        _built: list[StackFramework] = []

        @pulumi.runtime.test
        def _run() -> None:
            _built.append(stack_class(_context))

        _run()
        return _built[0]

    def resolve(self, value: Any) -> Any:
        _resolved: list[Any] = []

        @pulumi.runtime.test
        def _run() -> pulumi.Output[None]:
            return pulumi.Output.from_input(value).apply(_resolved.append)

        _run()
        return _resolved[0]

    def resources_of(
        self,
        type: str | None = None,
    ) -> list[RecordedResource]:
        _result: list[RecordedResource] = []
        for _r in self.mocks.recorded:
            if type is None or _r.type == type:
                _result.append(_r)
        return _result

    def resource(
        self,
        name: str,
        type: str | None = None,
    ) -> RecordedResource:
        _found: list[RecordedResource] = []
        for _r in self.resources_of(type):
            if _r.name == name:
                _found.append(_r)
        if len(_found) != 1:
            _msg: str = f"Expected one resource named '{name}', found {len(_found)}"
            raise LookupError(_msg)
        return _found[0]

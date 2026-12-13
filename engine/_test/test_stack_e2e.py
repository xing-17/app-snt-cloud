from __future__ import annotations

import json
import os
from typing import Any

import pytest
from pulumi_aws.ec2 import Vpc
from pulumi_aws.s3 import Bucket

from engine import (
    ModulesGraph,
    NotFoundError,
    StackComponent,
    StackContext,
    StackCoord,
    StackFramework,
    StackOutputError,
    StackProgram,
    Workspace,
)

from ._harness import AppTree, PulumiHarness


class BucketUnit(StackComponent):
    def __init__(self, stack: StackFramework, name: str = "bucket") -> None:
        super().__init__(stack, name)
        _conf: dict = self.context.get_resources(["bucket", "data"])
        self.data = Bucket(
            "bucket/data",
            bucket=_conf["name"],
            tags={"Name": _conf["name"]},
            opts=self.opts(protect=True),
        )
        self.outputs["data_bucket_name"] = self.data.bucket
        self.done()


class NetworkStack(StackFramework):
    def __init__(self, context: StackContext) -> None:
        super().__init__(context)
        self.vpc = Vpc(
            "vpc/main",
            cidr_block=self.context.get_resources(["vpc", "main", "cidr"]),
            opts=self.opts(),
        )
        self.outputs["vpc/main/id"] = self.vpc.id


class StorageStack(StackFramework):
    def __init__(self, context: StackContext) -> None:
        super().__init__(context)
        self.bucket_unit = BucketUnit(self)
        self.outputs["vpc_id"] = self.upstream("network").require("vpc/main/id")


class ClashingStack(StackFramework):
    def __init__(self, context: StackContext) -> None:
        super().__init__(context)
        self.outputs["data_bucket_name"] = "taken"
        BucketUnit(self)


class UndeclaredUpstreamStack(StackFramework):
    def __init__(self, context: StackContext) -> None:
        super().__init__(context)
        self.upstream("network")


STACKS: dict[str, type[StackFramework]] = {
    "network": NetworkStack,
    "storage": StorageStack,
}


@pytest.fixture
def snt(app: AppTree) -> AppTree:
    app.add_platform(
        "snt",
        resources={
            "vpc": {"main": {"cidr": "10.0.0.0/16"}},
            "bucket": {"data": {"name": "snt-data"}},
        },
        tags={"team": "platform"},
    )
    app.add_account(
        "snt",
        "prod",
        account="111111111111",
        resources={"bucket": {"data": {"name": "snt-prod-data"}}},
        tags={"env": "prod"},
    )
    app.add_account("snt", "dev", account="222222222222", region="us-east-1", tags={"env": "dev"})
    app.add_module("snt", "network", env={"NETWORK_MODE": "n"})
    app.add_module("snt", "storage", upstream=("network",), env={"STORAGE_MODE": "s"})
    app.add_module("snt", "lonely")
    return app


def _run_stack(engine: PulumiHarness, account: str, module: str, upstream: dict | None = None):
    # What `pulumi up` does: select the stack, then run the module's program
    _coord = StackCoord(platform="snt", account=account, module=module)
    _references = {
        StackCoord("snt", account, _up).qualified_stackname: _outputs
        for _up, _outputs in (upstream or {}).items()
    }
    engine.start(_coord, stack_references=_references)
    return engine.run(StackProgram(STACKS[module]).run)


def _deploy(engine: PulumiHarness, account: str, modules: list[str]) -> dict[str, dict[str, Any]]:
    # Each module's exports feed the stacks that declare it upstream
    _exports: dict[str, dict[str, Any]] = {}
    _graph = ModulesGraph(Workspace.load().get_platform("snt").modules)
    for _module in _graph.order(modules):
        _upstream = {_m.code: _exports[_m.code] for _m in _graph.upstreams(_module.code)}
        _run_stack(engine, account, _module.code, _upstream)
        _exports[_module.code] = engine.exports()
    return _exports


class TestDeploy:
    def test_modules_deploy_in_order_and_pass_outputs_downstream(
        self, snt: AppTree, pulumi_engine: PulumiHarness
    ):
        _exports = _deploy(pulumi_engine, "prod", ["storage"])
        assert list(_exports) == ["network", "storage"]
        assert _exports["network"] == {"vpc/main/id": "vpc/main_id"}
        assert _exports["storage"] == {
            "data_bucket_name": "snt-prod-data",
            "vpc_id": "vpc/main_id",
        }

    def test_the_same_module_differs_per_account(self, snt: AppTree, pulumi_engine: PulumiHarness):
        _prod = _deploy(pulumi_engine, "prod", ["storage"])["storage"]
        _dev = _deploy(pulumi_engine, "dev", ["storage"])["storage"]
        assert _prod["data_bucket_name"] == "snt-prod-data"
        assert _dev["data_bucket_name"] == "snt-data"

    def test_provider_is_pinned_to_the_account_and_region(
        self, snt: AppTree, pulumi_engine: PulumiHarness
    ):
        _run_stack(pulumi_engine, "dev", "network")
        _provider = pulumi_engine.mocks.recorded[0]
        assert (_provider.type, _provider.name) == ("pulumi:providers:aws", "aws")
        assert _provider.inputs["region"] == "us-east-1"
        assert _provider.inputs["allowedAccountIds"] == '["222222222222"]'

    def test_layered_tags_are_provider_default_tags(
        self, snt: AppTree, pulumi_engine: PulumiHarness
    ):
        _deploy(pulumi_engine, "prod", ["storage"])
        _recorded = pulumi_engine.mocks.recorded
        _bucket = next(_r.inputs for _r in _recorded if _r.type == "aws:s3/bucket:Bucket")
        _provider = next(_r.inputs for _r in _recorded if _r.name == "aws")
        assert _bucket["tags"] == {"Name": "snt-prod-data"}
        assert json.loads(_provider["defaultTags"])["tags"] == {
            "team": "platform",
            "env": "prod",
        }

    def test_component_is_registered_under_the_platform_and_module(
        self, snt: AppTree, pulumi_engine: PulumiHarness
    ):
        _deploy(pulumi_engine, "prod", ["storage"])
        _types = {_r.type for _r in pulumi_engine.mocks.recorded}
        assert "snt:storage:BucketUnit" in _types

    def test_dotenv_of_the_module_is_injected(
        self, snt: AppTree, pulumi_engine: PulumiHarness, monkeypatch: pytest.MonkeyPatch
    ):
        # Set first so the injected values are undone at teardown
        monkeypatch.setenv("STORAGE_MODE", "before")
        monkeypatch.setenv("NETWORK_MODE", "before")
        _deploy(pulumi_engine, "prod", ["storage"])
        assert os.environ["STORAGE_MODE"] == "s"
        assert os.environ["NETWORK_MODE"] == "n"


class TestSelectedStack:
    def test_unknown_stack_name(self, snt: AppTree, pulumi_engine: PulumiHarness):
        pulumi_engine.start(StackCoord("snt", "staging", "network"))
        with pytest.raises(NotFoundError, match="snt-staging-network-stack"):
            pulumi_engine.run(StackProgram(NetworkStack).run)

    def test_project_must_be_the_module(self, snt: AppTree, pulumi_engine: PulumiHarness):
        pulumi_engine.start(StackCoord("snt", "prod", "network"), project="storage")
        with pytest.raises(NotFoundError, match="project 'network'"):
            pulumi_engine.run(StackProgram(NetworkStack).run)

    def test_explicit_context_skips_the_lookup(self, snt: AppTree, pulumi_engine: PulumiHarness):
        _context = StackContext.from_workspace("snt", "prod", "network")
        pulumi_engine.start(_context.stackcoord)
        pulumi_engine.run(StackProgram(NetworkStack, _context).run)
        assert pulumi_engine.exports() == {"vpc/main/id": "vpc/main_id"}


class TestStackErrors:
    def test_upstream_must_be_declared(self, snt: AppTree, pulumi_engine: PulumiHarness):
        pulumi_engine.start(StackCoord("snt", "prod", "lonely"))
        with pytest.raises(NotFoundError, match="lonely.*network"):
            pulumi_engine.run(StackProgram(UndeclaredUpstreamStack).run)

    def test_component_output_may_not_clash_with_the_stack(
        self, snt: AppTree, pulumi_engine: PulumiHarness
    ):
        _coord = StackCoord("snt", "prod", "storage")
        pulumi_engine.start(_coord)
        with pytest.raises(StackOutputError, match="data_bucket_name"):
            pulumi_engine.run(StackProgram(ClashingStack).run)
        assert pulumi_engine.exported == {}

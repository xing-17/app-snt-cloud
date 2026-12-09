from __future__ import annotations

import json

import pytest
from pulumi_aws.s3 import Bucket

from engine.stack import StackComponent, StackContext, StackFramework
from engine.stack.testing import StackTestCase


class _BucketUnit(StackComponent):
    def __init__(self, stack: StackFramework) -> None:
        super().__init__(stack, "bucket")
        _conf: dict = self.context.get_resources(["bucket", "data"])
        self.data = Bucket(
            "bucket/data",
            bucket=_conf["name"],
            tags=self.context.get_tags({"Name": _conf["name"]}),
            opts=self.opts(),
        )
        self.outputs["data_bucket_name"] = self.data.bucket
        self.done()


class _Stack(StackFramework):
    def __init__(self, context: StackContext) -> None:
        super().__init__(context)
        self.unit = _BucketUnit(self)


class _UpstreamStack(StackFramework):
    def __init__(self, context: StackContext) -> None:
        super().__init__(context)
        self.outputs["vpc_id"] = self.upstream("network").require("vpc/main/id")


class TestContext(StackTestCase):
    resources = {"bucket": {"data": {"name": "prod-data"}}}
    tags = {"env": "prod"}
    upstream_modules = ("network",)

    def test_coordinate_comes_from_class_attributes(self):
        assert self.context.stackname == "snt-prod-storage-stack"
        assert self.context.account_id == "123456789012"
        assert self.context.region == "ap-southeast-2"

    def test_layers_are_real(self):
        assert self.context.get_resources(["bucket", "data", "name"]) == "prod-data"
        assert self.context.get_tags({"x": "1"}) == {"env": "prod", "x": "1"}

    def test_make_context_overrides_win(self):
        _context = self.make_context(region="us-east-1", module="network")
        assert _context.region == "us-east-1"
        assert _context.stackname == "snt-prod-network-stack"

    def test_upstream_modules_are_declared(self):
        assert self.context.upstream_stackcoord("network").module == "network"


class TestBuild(StackTestCase):
    resources = {"bucket": {"data": {"name": "prod-data"}}}
    tags = {"env": "prod"}

    def test_returns_the_stack(self):
        _stack = self.build(_Stack)
        assert isinstance(_stack, _Stack)
        assert _stack.context is self.context

    def test_records_the_resources(self):
        self.build(_Stack)
        _bucket = self.resource("bucket/data", "aws:s3/bucket:Bucket")
        assert _bucket.inputs["bucket"] == "prod-data"
        assert _bucket.inputs["tags"] == {"env": "prod", "Name": "prod-data"}

    def test_records_the_provider(self):
        self.build(_Stack)
        _provider = self.resource("aws")
        assert _provider.inputs["region"] == "ap-southeast-2"
        # Provider inputs are JSON-encoded by Pulumi
        assert json.loads(_provider.inputs["allowedAccountIds"]) == ["123456789012"]

    def test_resources_of_filters_by_type(self):
        self.build(_Stack)
        assert [_r.name for _r in self.resources_of("aws:s3/bucket:Bucket")] == ["bucket/data"]
        assert len(self.resources_of()) > 1

    def test_resource_must_be_unique(self):
        self.build(_Stack)
        with pytest.raises(LookupError):
            self.resource("missing")

    def test_resolves_outputs(self):
        _stack = self.build(_Stack)
        assert self.resolve(_stack.outputs["data_bucket_name"]) == "prod-data"
        assert self.resolve(dict(_stack.outputs)) == {"data_bucket_name": "prod-data"}

    def test_mocks_do_not_leak_between_tests(self):
        assert self.resources_of() == []


class TestUpstream(StackTestCase):
    upstream_modules = ("network",)
    stack_references = {
        "organization/network/snt-prod-network-stack": {"vpc/main/id": "vpc-1"},
    }

    def test_reads_upstream_outputs(self):
        _stack = self.build(_UpstreamStack)
        assert self.resolve(_stack.outputs["vpc_id"]) == "vpc-1"

    def test_reference_is_recorded(self):
        self.build(_UpstreamStack)
        _ref = self.resource("upstream/network", "pulumi:pulumi:StackReference")
        assert _ref.inputs["name"] == "organization/network/snt-prod-network-stack"

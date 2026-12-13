from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pulumi
import pytest

from engine.stack import framework as framework_module
from engine.stack.framework import StackFramework
from engine.stack.outputs import StackOutputs
from engine.workspace import NotFoundError


class _FakeProvider:
    instances: list[_FakeProvider] = []

    def __init__(self, name: str, **kwargs: Any) -> None:
        self.name = name
        self.kwargs = kwargs
        _FakeProvider.instances.append(self)


class _FakeUpstream:
    instances: list[_FakeUpstream] = []

    def __init__(self, module: str, stackname: str) -> None:
        self.module = module
        self.stackname = stackname
        _FakeUpstream.instances.append(self)


class _FakeContext:
    stackname = "snt-prod-storage-stack"
    region = "ap-southeast-2"
    account_id = "123456789012"

    def __init__(self, upstream_modules: tuple[str, ...] = ("network",)) -> None:
        self._upstream_modules = upstream_modules

    def get_tags(self) -> dict[str, str]:
        return {"platform_code": "snt", "account_code": "prod"}

    def upstream_stackcoord(self, module: str) -> Any:
        if module not in self._upstream_modules:
            raise NotFoundError(f"'{module}' is not an upstream module")
        return SimpleNamespace(qualified_stackname=f"organization/{module}/snt-prod-{module}-stack")


@pytest.fixture(autouse=True)
def fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    _FakeProvider.instances = []
    _FakeUpstream.instances = []
    monkeypatch.setattr(framework_module.aws, "Provider", _FakeProvider)
    monkeypatch.setattr(framework_module, "StackUpstream", _FakeUpstream)


@pytest.fixture
def stack() -> StackFramework:
    return StackFramework(_FakeContext())  # type: ignore[arg-type]


class TestInit:
    def test_keeps_context(self):
        _context = _FakeContext()
        assert StackFramework(_context).context is _context  # type: ignore[arg-type]

    def test_name_is_stackname(self, stack: StackFramework):
        assert stack.name == "snt-prod-storage-stack"

    def test_outputs_start_empty(self, stack: StackFramework):
        assert isinstance(stack.outputs, StackOutputs)
        assert len(stack.outputs) == 0

    def test_outputs_are_not_shared_between_stacks(self):
        _a = StackFramework(_FakeContext())  # type: ignore[arg-type]
        _b = StackFramework(_FakeContext())  # type: ignore[arg-type]
        _a.outputs["bucket"] = "b1"
        assert "bucket" not in _b.outputs

    def test_creates_one_provider_for_account_and_region(self, stack: StackFramework):
        assert len(_FakeProvider.instances) == 1
        _provider = _FakeProvider.instances[0]
        assert stack.provider is _provider
        assert _provider.name == "aws"
        _kwargs = dict(_provider.kwargs)
        _default_tags = _kwargs.pop("default_tags")
        assert _kwargs == {
            "region": "ap-southeast-2",
            "allowed_account_ids": ["123456789012"],
        }
        assert _default_tags.tags == {"platform_code": "snt", "account_code": "prod"}


class TestOpts:
    def test_carries_the_stack_provider(self, stack: StackFramework):
        assert stack.opts().provider is stack.provider

    def test_adds_keywords(self, stack: StackFramework):
        _opts = stack.opts(protect=True)
        assert _opts.protect is True
        assert _opts.provider is stack.provider

    def test_keywords_win_over_the_provider(self, stack: StackFramework):
        _other = _FakeProvider("other")
        assert stack.opts(provider=_other).provider is _other  # type: ignore[arg-type]

    def test_returns_resource_options(self, stack: StackFramework):
        assert isinstance(stack.opts(), pulumi.ResourceOptions)


class TestUpstream:
    def test_builds_upstream_from_the_stackcoord(self, stack: StackFramework):
        _upstream = stack.upstream("network")
        assert _upstream.module == "network"
        assert _upstream.stackname == "organization/network/snt-prod-network-stack"

    def test_is_cached_per_module(self, stack: StackFramework):
        assert stack.upstream("network") is stack.upstream("network")
        assert len(_FakeUpstream.instances) == 1

    def test_different_modules_get_different_upstreams(self):
        _stack = StackFramework(_FakeContext(("network", "storage")))  # type: ignore[arg-type]
        assert _stack.upstream("network") is not _stack.upstream("storage")
        assert len(_FakeUpstream.instances) == 2

    def test_undeclared_module_raises(self, stack: StackFramework):
        with pytest.raises(NotFoundError):
            stack.upstream("compute")

    def test_undeclared_module_is_not_cached(self, stack: StackFramework):
        with pytest.raises(NotFoundError):
            stack.upstream("compute")
        assert _FakeUpstream.instances == []


class TestExport:
    def test_exports_every_output(self, stack: StackFramework, monkeypatch: pytest.MonkeyPatch):
        _exported: dict[str, Any] = {}
        monkeypatch.setattr(pulumi, "export", _exported.__setitem__)
        stack.outputs["bucket"] = "b1"
        stack.outputs["vpc/main/id"] = "vpc-1"
        stack.export()
        assert _exported == {"bucket": "b1", "vpc/main/id": "vpc-1"}

    def test_exports_nothing_when_empty(
        self, stack: StackFramework, monkeypatch: pytest.MonkeyPatch
    ):
        _exported: dict[str, Any] = {}
        monkeypatch.setattr(pulumi, "export", _exported.__setitem__)
        stack.export()
        assert _exported == {}

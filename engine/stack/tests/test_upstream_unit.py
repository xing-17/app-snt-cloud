from __future__ import annotations

from typing import Any

import pytest

from engine.stack import upstream as upstream_module
from engine.stack.upstream import StackUpstream


class _FakeReference:
    instances: list[_FakeReference] = []

    def __init__(self, name: str, stack_name: str | None = None) -> None:
        self.name = name
        self.stack_name = stack_name
        self.calls: list[tuple[str, str]] = []
        _FakeReference.instances.append(self)

    def get_output(self, key: str) -> Any:
        self.calls.append(("get", key))
        return f"get:{key}"

    def require_output(self, key: str) -> Any:
        self.calls.append(("require", key))
        return f"require:{key}"


@pytest.fixture(autouse=True)
def fake_reference(monkeypatch: pytest.MonkeyPatch) -> type[_FakeReference]:
    _FakeReference.instances = []
    monkeypatch.setattr(upstream_module.pulumi, "StackReference", _FakeReference)
    return _FakeReference


@pytest.fixture
def upstream() -> StackUpstream:
    return StackUpstream("network", "organization/network/snt-prod-network-stack")


class TestInit:
    def test_keeps_arguments(self, upstream: StackUpstream):
        assert upstream.module == "network"
        assert upstream.stackname == "organization/network/snt-prod-network-stack"

    def test_creates_one_reference(
        self, upstream: StackUpstream, fake_reference: type[_FakeReference]
    ):
        assert len(fake_reference.instances) == 1
        assert upstream._reference is fake_reference.instances[0]

    def test_reference_is_named_after_module(
        self, upstream: StackUpstream, fake_reference: type[_FakeReference]
    ):
        assert fake_reference.instances[0].name == "upstream/network"

    def test_reference_points_at_the_stack(
        self, upstream: StackUpstream, fake_reference: type[_FakeReference]
    ):
        assert (
            fake_reference.instances[0].stack_name == "organization/network/snt-prod-network-stack"
        )

    def test_different_modules_get_different_reference_names(
        self, fake_reference: type[_FakeReference]
    ):
        StackUpstream("network", "organization/network/a")
        StackUpstream("storage", "organization/storage/b")
        assert [_r.name for _r in fake_reference.instances] == [
            "upstream/network",
            "upstream/storage",
        ]


class TestGet:
    def test_reads_through_get_output(
        self, upstream: StackUpstream, fake_reference: type[_FakeReference]
    ):
        assert upstream.get("vpc/main/id") == "get:vpc/main/id"
        assert fake_reference.instances[0].calls == [("get", "vpc/main/id")]


class TestRequire:
    def test_reads_through_require_output(
        self, upstream: StackUpstream, fake_reference: type[_FakeReference]
    ):
        assert upstream.require("vpc/main/id") == "require:vpc/main/id"
        assert fake_reference.instances[0].calls == [("require", "vpc/main/id")]

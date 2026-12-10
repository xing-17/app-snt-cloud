from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pulumi
import pytest

from engine.stack._errors import StackOutputError
from engine.stack.component import StackComponent
from engine.stack.outputs import StackOutputs


class _FakeStack:
    def __init__(self) -> None:
        self.provider = object()
        self.context = SimpleNamespace(
            stackcoord=SimpleNamespace(platform="snt", module="storage"),
        )
        self.outputs: StackOutputs = StackOutputs({"existing": "e1"})

    def opts(self, **kwargs: Any) -> pulumi.ResourceOptions:
        return pulumi.ResourceOptions.merge(
            pulumi.ResourceOptions(provider=self.provider),  # type: ignore[arg-type]
            pulumi.ResourceOptions(**kwargs),
        )


class Bucket(StackComponent):
    pass


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    # Pulumi needs a running engine to register resources, so the base class is stubbed
    _record: dict[str, Any] = {"registered": []}

    def _init(self, t, name, props=None, opts=None, remote=False):
        _record["init"] = {"token": t, "name": name, "props": props, "opts": opts}

    def _register(self, outputs=None):
        _record["registered"].append(outputs)

    monkeypatch.setattr(pulumi.ComponentResource, "__init__", _init)
    monkeypatch.setattr(pulumi.ComponentResource, "register_outputs", _register)
    return _record


@pytest.fixture
def stack() -> _FakeStack:
    return _FakeStack()


class TestInit:
    def test_keeps_stack_context_and_name(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        assert _component.stack is stack
        assert _component.context is stack.context
        assert _component.name == "data"

    def test_outputs_start_empty(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        assert isinstance(_component.outputs, StackOutputs)
        assert len(_component.outputs) == 0

    def test_default_token_is_platform_module_class(self, recorded, stack: _FakeStack):
        Bucket(stack, "data")  # type: ignore[arg-type]
        assert recorded["init"]["token"] == "snt:storage:Bucket"  # noqa: S105

    def test_explicit_token_wins(self, recorded, stack: _FakeStack):
        Bucket(stack, "data", token="custom:module:Thing")  # type: ignore[arg-type]  # noqa: S106
        assert recorded["init"]["token"] == "custom:module:Thing"  # noqa: S105

    def test_registers_under_the_name_without_props(self, recorded, stack: _FakeStack):
        Bucket(stack, "data")  # type: ignore[arg-type]
        assert recorded["init"]["name"] == "data"
        assert recorded["init"]["props"] is None

    def test_inherits_stack_opts(self, recorded, stack: _FakeStack):
        Bucket(stack, "data")  # type: ignore[arg-type]
        assert recorded["init"]["opts"].provider is stack.provider

    def test_layers_given_opts_over_stack_opts(self, recorded, stack: _FakeStack):
        Bucket(stack, "data", opts=pulumi.ResourceOptions(protect=True))  # type: ignore[arg-type]
        _opts = recorded["init"]["opts"]
        assert _opts.protect is True
        assert _opts.provider is stack.provider


class TestResolveToken:
    def test_value_is_returned_as_is(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        assert _component._resolve_token(value="a:b:C") == "a:b:C"

    def test_value_wins_over_context(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        assert _component._resolve_token(value="a:b:C", context=stack.context) == "a:b:C"  # type: ignore[arg-type]

    def test_builds_from_context_and_class_name(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        assert _component._resolve_token(context=stack.context) == "snt:storage:Bucket"  # type: ignore[arg-type]

    def test_needs_value_or_context(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="Token value cannot be None"):
            _component._resolve_token()


class TestOpts:
    def test_is_parented_to_the_component(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        assert _component.opts().parent is _component

    def test_adds_keywords(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        _opts = _component.opts(protect=True)
        assert _opts.protect is True
        assert _opts.parent is _component

    def test_keywords_win_over_the_parent(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        _other = Bucket(stack, "other")  # type: ignore[arg-type]
        assert _component.opts(parent=_other).parent is _other


class TestDone:
    def test_registers_the_outputs(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        _component.outputs["bucket/data/id"] = "b1"
        _component.done()
        assert recorded["registered"] == [{"bucket/data/id": "b1"}]

    def test_adds_outputs_to_the_stack(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        _component.outputs["bucket/data/id"] = "b1"
        _component.done()
        assert dict(stack.outputs) == {"existing": "e1", "bucket/data/id": "b1"}

    def test_empty_outputs_leave_the_stack_untouched(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        _component.done()
        assert recorded["registered"] == [{}]
        assert dict(stack.outputs) == {"existing": "e1"}

    def test_components_do_not_share_outputs(self, recorded, stack: _FakeStack):
        _a = Bucket(stack, "a")  # type: ignore[arg-type]
        _b = Bucket(stack, "b")  # type: ignore[arg-type]
        _a.outputs["only/a"] = "1"
        assert "only/a" not in _b.outputs

    def test_duplicate_key_raises(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        _component.outputs["existing"] = "other"
        with pytest.raises(StackOutputError, match="Duplicate key existing"):
            _component.done()

    def test_duplicate_key_is_not_registered_or_merged(self, recorded, stack: _FakeStack):
        _component = Bucket(stack, "data")  # type: ignore[arg-type]
        _component.outputs["new/key"] = "n1"
        _component.outputs["existing"] = "other"
        with pytest.raises(StackOutputError):
            _component.done()
        assert recorded["registered"] == []
        assert dict(stack.outputs) == {"existing": "e1"}

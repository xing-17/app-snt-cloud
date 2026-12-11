from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pulumi
import pytest

from engine.stack._errors import StackError, StackOutputError
from engine.stack.outputs import StackOutputs


class _FakeResource(pulumi.Resource):
    def __init__(self) -> None:  # skip the engine registration
        pass


@pytest.fixture(autouse=True)
def event_loop() -> Iterator[asyncio.AbstractEventLoop]:
    # `pulumi.Output` creates futures, which need a current loop
    _loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_loop)
    yield _loop
    # Output tasks that no test awaited must finish before closing, else their coroutines leak
    _pending = asyncio.all_tasks(_loop)
    _loop.run_until_complete(asyncio.gather(*_pending, return_exceptions=True))
    asyncio.set_event_loop(None)
    _loop.close()


@pytest.fixture
def exported(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    _exported: list[tuple[str, Any]] = []
    monkeypatch.setattr(pulumi, "export", lambda key, value: _exported.append((key, value)))
    return _exported


class TestInit:
    def test_defaults_to_empty(self):
        assert len(StackOutputs()) == 0

    def test_none_is_empty(self):
        assert dict(StackOutputs(None)) == {}

    def test_loads_initial_items(self):
        _outputs = StackOutputs({"vpc/main/id": "vpc-1", "region": "ap-southeast-2"})
        assert dict(_outputs) == {"vpc/main/id": "vpc-1", "region": "ap-southeast-2"}

    def test_non_mapping_raises(self):
        with pytest.raises(StackOutputError, match="must be a mapping"):
            StackOutputs([("a", 1)])  # type: ignore[arg-type]

    def test_invalid_item_raises(self):
        with pytest.raises(StackOutputError, match="Invalid output key"):
            StackOutputs({"Bad": 1})

    def test_error_is_a_stack_error_and_value_error(self):
        with pytest.raises(StackError):
            StackOutputs({"a": None})
        with pytest.raises(ValueError):  # noqa: PT011
            StackOutputs({"a": None})


class TestOf:
    def test_builds_from_mapping(self):
        _outputs = StackOutputs.of({"a": 1})
        assert isinstance(_outputs, StackOutputs)
        assert dict(_outputs) == {"a": 1}

    def test_none_is_empty(self):
        assert dict(StackOutputs.of()) == {}

    def test_validates(self):
        with pytest.raises(StackOutputError):
            StackOutputs.of({"a b": 1})


class TestKeyValidation:
    @pytest.mark.parametrize(
        "key",
        ["a", "vpc", "vpc1", "vpc_id", "vpc-id", "vpc/main/id", "a1/b2-c3_d4", "a/b/c/d"],
    )
    def test_valid_keys(self, key: str):
        _outputs = StackOutputs()
        _outputs[key] = "v"
        assert _outputs[key] == "v"

    @pytest.mark.parametrize(
        "key",
        [
            "",
            "Vpc",
            "vpc/Main",
            "1vpc",
            "_vpc",
            "/vpc",
            "vpc/",
            "vpc//id",
            "vpc__id",
            "vpc-/id",
            "vpc id",
            "vpc.id",
            "vpc\n",
        ],
    )
    def test_invalid_keys(self, key: str):
        with pytest.raises(StackOutputError, match="Invalid output key"):
            StackOutputs()[key] = "v"

    @pytest.mark.parametrize("key", [None, 1, b"a", ("a",)])
    def test_non_string_key_raises(self, key: Any):
        with pytest.raises(StackOutputError, match="must be a string"):
            StackOutputs()[key] = "v"


class TestValueValidation:
    @pytest.mark.parametrize("value", ["v", 0, False, 1.5, [], {}, ["a"], {"k": "v"}])
    def test_accepts_plain_values(self, value: Any):
        _outputs = StackOutputs()
        _outputs["key"] = value
        assert _outputs["key"] == value

    def test_none_raises(self):
        with pytest.raises(StackOutputError, match="'key' can not be empty or None"):
            StackOutputs()["key"] = None

    def test_empty_string_raises(self):
        with pytest.raises(StackOutputError, match="'key' can not be empty or None"):
            StackOutputs()["key"] = ""

    def test_resource_raises(self):
        with pytest.raises(StackOutputError, match="does not accept resource object"):
            StackOutputs()["key"] = _FakeResource()

    def test_pulumi_output_is_accepted(self):
        _output = pulumi.Output.from_input("v")
        _outputs = StackOutputs()
        _outputs["key"] = _output
        assert _outputs["key"] is _output

    def test_secret_output_is_accepted(self):
        _secret = pulumi.Output.secret("v")
        _outputs = StackOutputs({"key": _secret})
        assert _outputs["key"] is _secret

    def test_invalid_write_keeps_previous_value(self):
        _outputs = StackOutputs({"key": "old"})
        with pytest.raises(StackOutputError):
            _outputs["key"] = None
        assert _outputs["key"] == "old"

    def test_invalid_write_adds_nothing(self):
        _outputs = StackOutputs()
        with pytest.raises(StackOutputError):
            _outputs["Bad"] = "v"
        assert len(_outputs) == 0


class TestMapping:
    def test_getitem(self):
        assert StackOutputs({"a": 1})["a"] == 1

    def test_missing_key_raises(self):
        with pytest.raises(KeyError):
            StackOutputs()["a"]

    def test_overwrite(self):
        _outputs = StackOutputs({"a": 1})
        _outputs["a"] = 2
        assert _outputs["a"] == 2
        assert len(_outputs) == 1

    def test_delitem(self):
        _outputs = StackOutputs({"a": 1, "b": 2})
        del _outputs["a"]
        assert dict(_outputs) == {"b": 2}

    def test_delitem_missing_raises(self):
        with pytest.raises(KeyError):
            del StackOutputs()["a"]

    def test_iter_keeps_insertion_order(self):
        _outputs = StackOutputs({"c": 1, "a": 2, "b": 3})
        assert list(_outputs) == ["c", "a", "b"]

    def test_len(self):
        assert len(StackOutputs({"a": 1, "b": 2})) == 2

    def test_contains(self):
        _outputs = StackOutputs({"a": 1})
        assert "a" in _outputs
        assert "b" not in _outputs

    def test_update_validates(self):
        _outputs = StackOutputs()
        with pytest.raises(StackOutputError):
            _outputs.update({"a": 1, "b": None})
        assert "b" not in _outputs

    def test_setdefault_validates(self):
        with pytest.raises(StackOutputError):
            StackOutputs().setdefault("a", None)

    def test_pop(self):
        _outputs = StackOutputs({"a": 1})
        assert _outputs.pop("a") == 1
        assert len(_outputs) == 0

    def test_instances_do_not_share_items(self):
        _first = StackOutputs()
        _first["a"] = 1
        assert len(StackOutputs()) == 0


class TestExport:
    def test_exports_each_item_in_order(self, exported: list[tuple[str, Any]]):
        StackOutputs({"vpc/main/id": "vpc-1", "region": "ap-southeast-2"}).export()
        assert exported == [("vpc/main/id", "vpc-1"), ("region", "ap-southeast-2")]

    def test_exports_nothing_when_empty(self, exported: list[tuple[str, Any]]):
        StackOutputs().export()
        assert exported == []

    def test_passes_output_through_unchanged(self, exported: list[tuple[str, Any]]):
        _secret = pulumi.Output.secret("v")
        StackOutputs({"key": _secret}).export()
        assert exported[0][1] is _secret

    def test_exports_current_items(self, exported: list[tuple[str, Any]]):
        _outputs = StackOutputs({"a": 1, "b": 2})
        del _outputs["a"]
        _outputs["c"] = 3
        _outputs.export()
        assert exported == [("b", 2), ("c", 3)]

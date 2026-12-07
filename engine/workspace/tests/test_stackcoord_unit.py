from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from engine.workspace import StackCoord


def _coord() -> StackCoord:
    return StackCoord(platform="snt", account="prod", module="storage")


class TestNames:
    def test_project_is_module(self):
        assert _coord().project == "storage"

    def test_stackname(self):
        assert _coord().stackname == "snt-prod-storage-stack"

    def test_qualified_stackname(self):
        assert _coord().qualified_stackname == "organization/storage/snt-prod-storage-stack"

    def test_codes_with_dash_are_not_split(self):
        _coord = StackCoord(platform="snt-cloud", account="a-b", module="m-1")
        assert _coord.stackname == "snt-cloud-a-b-m-1-stack"


class TestValue:
    def test_equality_and_hash(self):
        assert _coord() == _coord()
        assert len({_coord(), _coord()}) == 1

    def test_is_frozen(self):
        with pytest.raises(FrozenInstanceError):
            _coord().module = "other"  # type: ignore[misc]

    def test_with_module_keeps_platform_and_account(self):
        _other = _coord().with_module("network")
        assert _other == StackCoord(platform="snt", account="prod", module="network")
        assert _other.stackname == "snt-prod-network-stack"

    def test_with_module_does_not_change_original(self):
        _original = _coord()
        _original.with_module("network")
        assert _original.module == "storage"

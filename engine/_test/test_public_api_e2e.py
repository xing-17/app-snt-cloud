from __future__ import annotations

import importlib

import pytest

import engine

_SUBPACKAGES = ("bootstrap", "package", "profile", "pulumi", "stack", "util", "workspace")


def test_all_has_no_duplicates():
    assert len(engine.__all__) == len(set(engine.__all__))


@pytest.mark.parametrize("name", engine.__all__)
def test_every_exported_name_resolves(name: str):
    assert getattr(engine, name) is not None


@pytest.mark.parametrize("name", engine.__all__)
def test_name_is_the_one_of_its_subpackage(name: str):
    _obj = getattr(engine, name)
    _owners = [
        _pkg
        for _pkg in _SUBPACKAGES
        if getattr(importlib.import_module(f"engine.{_pkg}"), name, None) is _obj
    ]
    assert len(_owners) == 1


def test_every_public_subpackage_class_is_exported():
    _missing: list[str] = []
    for _pkg in _SUBPACKAGES:
        _module = importlib.import_module(f"engine.{_pkg}")
        for _name in getattr(_module, "__all__", []):
            if _name not in engine.__all__:
                _missing.append(f"{_pkg}.{_name}")
    assert _missing == []

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from engine.workspace import workspace as workspace_module
from engine.workspace.workspace import Workspace

from ._harness import AppTree, PulumiHarness


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[AppTree]:
    # The app root is derived from `workspace.py`'s `__file__`, so `Workspace()` and
    # `Workspace.load()` both read the tree below instead of the real app
    _home: Path = tmp_path / "app"
    _home.mkdir()
    monkeypatch.setattr(
        workspace_module,
        "__file__",
        str(_home / "engine" / "workspace" / "workspace.py"),
    )
    Workspace.load.cache_clear()
    yield AppTree(_home)
    Workspace.load.cache_clear()


@pytest.fixture
def pulumi_engine(monkeypatch: pytest.MonkeyPatch) -> Iterator[PulumiHarness]:
    _harness = PulumiHarness(monkeypatch)
    yield _harness
    _harness.stop()

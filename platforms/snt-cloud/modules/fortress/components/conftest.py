from pathlib import Path

import pytest

from fortress.components.code.release import ReleaseUnit

# Every node a test stack may have
_NODES: tuple[str, ...] = ("one", "two", "bare", "snt", "home", "far")


@pytest.fixture(autouse=True)
def _instances(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Minimal setting files and a scratch target, so tests never touch the real folders."""
    _source: Path = tmp_path / "setting"
    for _node in _NODES:
        (_source / _node).mkdir(parents=True)
        (_source / _node / "system.yaml").write_text("alias: test\n")
        (_source / _node / "services.yaml").write_text("machine:\n  enabled: true\n")
    monkeypatch.setattr(ReleaseUnit, "source_dir", _source)
    monkeypatch.setattr(ReleaseUnit, "target_dir", tmp_path / "code")

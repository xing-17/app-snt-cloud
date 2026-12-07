from __future__ import annotations

from pathlib import Path

from engine.profile import ModuleProfile
from engine.workspace import Module


def _make_module(root: Path, dirname: str, text: str) -> Path:
    _home = root / dirname
    _home.mkdir(parents=True)
    (_home / "module.yml").write_text(text, encoding="utf-8")
    return _home


class TestModule:
    def test_kind(self):
        assert Module.profile_class is ModuleProfile

    def test_profile_is_module_profile(self, tmp_path: Path):
        _home = _make_module(
            tmp_path,
            "m",
            "module:\n  code: net\n  upstream_modules: [base]\n",
        )
        _node = Module(_home)
        assert isinstance(_node.profile, ModuleProfile)
        assert _node.profile.upstream_modules == ("base",)

    def test_endpoint_path(self, tmp_path: Path):
        _home = _make_module(tmp_path, "m", "module:\n  code: net\n")
        assert Module(_home).endpoint == _home.resolve() / "module.py"

    def test_endpoint_file_is_not_required(self, tmp_path: Path):
        _node = Module(_make_module(tmp_path, "m", "module:\n  code: net\n"))
        assert not _node.endpoint.exists()

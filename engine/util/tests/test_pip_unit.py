from __future__ import annotations

import pytest

from engine.util.pip import IPip


class TestValidateVersion:
    @pytest.mark.parametrize("version", ["1", "1.0.0", "1.0rc1", "1!2.0", "1.0+local", "1.0.post1"])
    def test_valid(self, version):
        assert IPip.validate_version(version) == version

    @pytest.mark.parametrize(
        "version", ["", "-1", "--pre", "1 0", "1;x", "1.0\n", " 1.0", "1.0_1", "1.0..", "abc"]
    )
    def test_invalid(self, version):
        with pytest.raises(ValueError, match="Invalid version"):
            IPip.validate_version(version)


class TestResolveSpecification:
    def test_pinned(self):
        assert IPip.resolve_specification("requests", "2.31.0") == "requests==2.31.0"

    def test_latest(self):
        assert IPip.resolve_specification("requests") == "requests"
        assert IPip.resolve_specification("requests", "") == "requests"

    def test_empty_package(self):
        with pytest.raises(ValueError, match="must not be empty"):
            IPip.resolve_specification("")

    @pytest.mark.parametrize("package", ["-r", "x y", "x==1", "../x", "x\n"])
    def test_invalid_package(self, package):
        with pytest.raises(ValueError, match="Invalid package"):
            IPip.resolve_specification(package)

    @pytest.mark.parametrize("version", ["--pre", "1.0..", "1 0"])
    def test_invalid_version(self, version):
        with pytest.raises(ValueError, match="Invalid version"):
            IPip.resolve_specification("x", version)

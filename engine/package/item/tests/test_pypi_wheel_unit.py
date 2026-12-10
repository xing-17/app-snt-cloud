from __future__ import annotations

from pathlib import Path

import pytest
from packaging.utils import InvalidWheelFilename
from packaging.version import Version
from pydantic import ValidationError

from engine.package.item import PackageItemKey, PackageItemKind, PYPIWheel
from engine.util.pip import IPip

from ._helpers import fake_download, make_dest, make_wheel, make_zip


def _wheel(**kwargs) -> PYPIWheel:
    kwargs.setdefault("package", "demo")
    kwargs.setdefault("py_version", "3.11")
    kwargs.setdefault("platform", "manylinux2014_x86_64")
    return PYPIWheel(name="w", **kwargs)


class TestValidation:
    def test_defaults(self):
        _w = _wheel()
        assert _w.kind is PackageItemKind.PYPI_WHEEL
        assert _w.version is None

    @pytest.mark.parametrize("py_version", ["3.11", "3.9", "2.7", "3.100"])
    def test_valid_py_version(self, py_version):
        assert _wheel(py_version=py_version).py_version == py_version

    @pytest.mark.parametrize(
        "py_version", ["", "3", "3.11.2", "py311", "3.x", "-3.11", "3.11\n", "3. 11"]
    )
    def test_invalid_py_version(self, py_version):
        with pytest.raises(ValidationError):
            _wheel(py_version=py_version)

    @pytest.mark.parametrize(
        "platform",
        ["any", "manylinux2014_x86_64", "macosx_11_0_arm64", "win_amd64", "linux.x86_64", "A1"],
    )
    def test_valid_platform(self, platform):
        assert _wheel(platform=platform).platform == platform

    @pytest.mark.parametrize(
        "platform", ["", "-x", "--index-url=e", "_x", ".x", "a b", "a;b", "a-b", "a\n"]
    )
    def test_invalid_platform(self, platform):
        with pytest.raises(ValidationError):
            _wheel(platform=platform)

    @pytest.mark.parametrize("package", ["", "-r", "x y", "x==1", "../x"])
    def test_invalid_package(self, package):
        with pytest.raises(ValidationError):
            _wheel(package=package)

    @pytest.mark.parametrize(
        "version", ["", "-1", "1 0", "1;x", "1.0_1", "1.0..", "abc", "1.0\n", " 1.0"]
    )
    def test_invalid_version(self, version):
        with pytest.raises(ValidationError):
            _wheel(version=version)

    def test_required_fields(self):
        with pytest.raises(ValidationError):
            PYPIWheel(name="w", package="x", py_version="3.11")
        with pytest.raises(ValidationError):
            PYPIWheel(name="w", package="x", platform="any")


class TestRoundTrip:
    def test_key(self):
        assert _wheel().key == PackageItemKey(name="w", kind="pypi_wheel")

    def test_dump_has_only_the_description(self):
        assert _wheel(version="1.0").model_dump(mode="json") == {
            "name": "w",
            "kind": "pypi_wheel",
            "package": "demo",
            "version": "1.0",
            "py_version": "3.11",
            "platform": "manylinux2014_x86_64",
        }

    def test_from_mapping_inverts_dump(self):
        _w = _wheel(version="1.0")
        assert PYPIWheel.from_mapping(_w.model_dump(mode="json")) == _w

    def test_same_package_for_another_target_is_a_different_description(self):
        assert _wheel(py_version="3.9") != _wheel(py_version="3.11")


class TestFetch:
    def test_success(self, tmp_path, monkeypatch):
        _rec: list = []
        _name = "demo-1.2.3-cp311-cp311-manylinux2014_x86_64.whl"
        _data = make_wheel(version="1.2.3", requires_python=">=3.9", requires_dist=("a>=1", "b"))
        monkeypatch.setattr(IPip, "download", fake_download({_name: _data}, _rec))
        _dest = make_dest(tmp_path)
        _resolved = _wheel(version="1.2.3").fetch(_dest)
        assert [_p.name for _p in _dest.iterdir()] == [_name]
        assert (_dest / _name).read_bytes() == _data
        assert _resolved == {
            "version": "1.2.3",
            "filename": _name,
            "requires_python": ">=3.9",
            "requires_dist": ["a>=1", "b"],
        }
        assert _rec == [
            {
                "package": "demo",
                "version": "1.2.3",
                "flags": [
                    "--only-binary=:all:",
                    "--python-version",
                    "3.11",
                    "--platform",
                    "manylinux2014_x86_64",
                ],
            }
        ]

    def test_latest_version_taken_from_filename(self, tmp_path, monkeypatch):
        _files = {"demo-9.9.9-py3-none-any.whl": make_wheel(version="9.9.9")}
        monkeypatch.setattr(IPip, "download", fake_download(_files))
        _resolved = _wheel().fetch(make_dest(tmp_path))
        assert _resolved["version"] == "9.9.9"
        assert _resolved["requires_python"] is None
        assert _resolved["requires_dist"] == []

    def test_name_is_compared_normalized(self, tmp_path, monkeypatch):
        _files = {"My_Pkg-1.0-py3-none-any.whl": make_wheel("My_Pkg")}
        monkeypatch.setattr(IPip, "download", fake_download(_files))
        assert _wheel(package="my.pkg").fetch(make_dest(tmp_path))["version"] == "1.0"

    def test_other_distribution_is_rejected(self, tmp_path, monkeypatch):
        _files = {"other-1.0-py3-none-any.whl": make_wheel("other")}
        monkeypatch.setattr(IPip, "download", fake_download(_files))
        with pytest.raises(RuntimeError, match="Fetched other 1.0 while demo was requested"):
            _wheel().fetch(make_dest(tmp_path))

    def test_other_version_is_rejected(self, tmp_path, monkeypatch):
        _files = {"demo-2.0-py3-none-any.whl": make_wheel(version="2.0")}
        monkeypatch.setattr(IPip, "download", fake_download(_files))
        _dest = make_dest(tmp_path)
        with pytest.raises(RuntimeError, match="Fetched demo 2.0 while 1.0 was requested"):
            _wheel(version="1.0").fetch(_dest)
        assert list(_dest.iterdir()) == []

    def test_equivalent_version_spelling_is_accepted(self, tmp_path, monkeypatch):
        _files = {"demo-1.0-py3-none-any.whl": make_wheel(version="1.0")}
        monkeypatch.setattr(IPip, "download", fake_download(_files))
        assert _wheel(version="1.0.0").fetch(make_dest(tmp_path))["version"] == "1.0"

    def test_missing_metadata(self, tmp_path, monkeypatch):
        _files = {"demo-1.0-py3-none-any.whl": make_zip({"demo/__init__.py": ""})}
        monkeypatch.setattr(IPip, "download", fake_download(_files))
        with pytest.raises(RuntimeError, match="Expected one METADATA"):
            _wheel().fetch(make_dest(tmp_path))

    def test_unusable_metadata(self, tmp_path, monkeypatch):
        _files = {"demo-1.0-py3-none-any.whl": make_zip({"demo-1.0.dist-info/METADATA": "junk"})}
        monkeypatch.setattr(IPip, "download", fake_download(_files))
        with pytest.raises(RuntimeError, match="Unusable metadata of demo"):
            _wheel().fetch(make_dest(tmp_path))

    def test_malformed_requirement_does_not_fail_the_fetch(self, tmp_path, monkeypatch):
        _files = {"demo-1.0-py3-none-any.whl": make_wheel(requires_dist=("!!!",))}
        monkeypatch.setattr(IPip, "download", fake_download(_files))
        _resolved = _wheel().fetch(make_dest(tmp_path))
        assert _resolved["requires_dist"] == ["!!!"]

    def test_no_wheel(self, tmp_path, monkeypatch):
        monkeypatch.setattr(IPip, "download", fake_download({}))
        with pytest.raises(RuntimeError, match=r"Expected one wheel for demo, got: \[\]"):
            _wheel().fetch(make_dest(tmp_path))

    def test_multiple_wheels(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            IPip,
            "download",
            fake_download({"d-1-py3-none-any.whl": b"", "d-2-py3-none-any.whl": b""}),
        )
        with pytest.raises(RuntimeError, match="Expected one wheel"):
            _wheel().fetch(make_dest(tmp_path))

    def test_unparsable_wheel_name(self, tmp_path, monkeypatch):
        monkeypatch.setattr(IPip, "download", fake_download({"weird.whl": b""}))
        with pytest.raises(RuntimeError, match="Failed to resolve wheel name") as _info:
            _wheel().fetch(make_dest(tmp_path))
        assert isinstance(_info.value.__cause__, InvalidWheelFilename)

    def test_parse_filename(self):
        _w = _wheel()
        assert _w._parse_filename(Path("a-1.0-py3-none-any.whl")) == ("a", Version("1.0"))
        _local = _w._parse_filename(Path("/x/y/a-2!3.0+l-py3-none-any.whl"))
        assert _local == ("a", Version("2!3.0+l"))

    def test_parse_filename_with_build_tag_and_underscored_name(self):
        _name = "my_pkg-1.0-1-cp311-cp311-manylinux2014_x86_64.whl"
        assert _wheel()._parse_filename(Path(_name)) == ("my-pkg", Version("1.0"))

    def test_pip_failure_propagates(self, tmp_path, monkeypatch):
        def _download(**kwargs):
            raise RuntimeError("pip download failed")

        monkeypatch.setattr(IPip, "download", staticmethod(_download))
        with pytest.raises(RuntimeError, match="pip download failed"):
            _wheel().fetch(make_dest(tmp_path))

from __future__ import annotations

import tarfile

import pytest
from pydantic import ValidationError

from engine.package.item import PackageItemKey, PackageItemKind, PYPICode
from engine.util.pip import IPip

from ._helpers import core_metadata, fake_download, make_dest, make_targz, make_zip

_NO_REQUIRES = {"requires_python": None, "requires_dist": []}


def _code(**kwargs) -> PYPICode:
    kwargs.setdefault("package", "demo")
    return PYPICode(name="c", **kwargs)


def _pkg_info(version: str, name: str = "demo", **kwargs) -> str:
    return core_metadata(name, version, **kwargs)


class TestValidation:
    def test_defaults(self):
        _c = _code()
        assert _c.kind is PackageItemKind.PYPI_CODE
        assert _c.version is None

    @pytest.mark.parametrize("package", ["a", "six", "zope.interface", "a-b_c", "pkg2"])
    def test_valid_package(self, package):
        assert _code(package=package).package == package

    @pytest.mark.parametrize(
        "package", ["", "-r", ".x", "x-", "x y", "x;y", "x==1", "../x", "https://e/x", "x\n"]
    )
    def test_invalid_package(self, package):
        with pytest.raises(ValidationError):
            _code(package=package)

    @pytest.mark.parametrize("version", ["1", "1.0.0", "1.0rc1", "1!2.0", "1.0+local"])
    def test_valid_version(self, version):
        assert _code(version=version).version == version

    @pytest.mark.parametrize(
        "version", ["", "-1", "--pre", "1 0", "1;x", "1.0\n", " 1.0", "1.0_1", "1.0..", "abc"]
    )
    def test_invalid_version(self, version):
        with pytest.raises(ValidationError):
            _code(version=version)

    def test_package_required(self):
        with pytest.raises(ValidationError):
            PYPICode(name="c")


class TestRoundTrip:
    def test_key(self):
        assert _code().key == PackageItemKey(name="c", kind="pypi_code")

    def test_dump_has_only_the_description(self):
        assert _code(version="1.0").model_dump(mode="json") == {
            "name": "c",
            "kind": "pypi_code",
            "package": "demo",
            "version": "1.0",
        }

    def test_from_mapping_inverts_dump(self):
        _c = _code(version="1.0")
        assert PYPICode.from_mapping(_c.model_dump(mode="json")) == _c

    def test_kind_spelling_in_mapping(self):
        _c = PYPICode.from_mapping({"name": "c", "kind": "PYPI_CODE", "package": "demo"})
        assert _c.kind is PackageItemKind.PYPI_CODE


class TestFetch:
    def test_targz_with_top_dir_is_flattened(self, tmp_path, monkeypatch):
        _archive = make_targz(
            {
                "demo-1.2.3/setup.py": "S",
                "demo-1.2.3/demo/__init__.py": "I",
                "demo-1.2.3/PKG-INFO": _pkg_info("1.2.3"),
            }
        )
        _rec: list = []
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.2.3.tar.gz": _archive}, _rec))
        _dest = make_dest(tmp_path)
        _resolved = _code(version="1.2.3").fetch(_dest)
        assert (_dest / "setup.py").read_text() == "S"
        assert (_dest / "demo" / "__init__.py").read_text() == "I"
        assert not (_dest / "demo-1.2.3").exists()
        assert _rec == [{"package": "demo", "version": "1.2.3", "flags": ["--no-binary=:all:"]}]
        assert _resolved == {"version": "1.2.3", "filename": "demo-1.2.3.tar.gz", **_NO_REQUIRES}

    def test_zip_with_top_dir(self, tmp_path, monkeypatch):
        _archive = make_zip(
            {
                "demo-0.1/setup.py": "S",
                "demo-0.1/pkg/m.py": "M",
                "demo-0.1/PKG-INFO": _pkg_info("0.1"),
            }
        )
        monkeypatch.setattr(IPip, "download", fake_download({"demo-0.1.zip": _archive}))
        _dest = make_dest(tmp_path)
        _resolved = _code().fetch(_dest)
        assert (_dest / "setup.py").read_text() == "S"
        assert (_dest / "pkg" / "m.py").read_text() == "M"
        assert _resolved == {"version": "0.1", "filename": "demo-0.1.zip", **_NO_REQUIRES}

    def test_archive_without_single_top_dir_is_kept_as_is(self, tmp_path, monkeypatch):
        _archive = make_targz({"a.txt": "A", "b.txt": "B", "PKG-INFO": _pkg_info("2.0")})
        monkeypatch.setattr(IPip, "download", fake_download({"demo-2.0.tar.gz": _archive}))
        _dest = make_dest(tmp_path)
        _code().fetch(_dest)
        assert sorted(_p.name for _p in _dest.iterdir()) == ["PKG-INFO", "a.txt", "b.txt"]

    def test_single_top_level_file_is_kept(self, tmp_path, monkeypatch):
        _archive = make_targz({"PKG-INFO": _pkg_info("2.0")})
        monkeypatch.setattr(IPip, "download", fake_download({"demo-2.0.tar.gz": _archive}))
        _dest = make_dest(tmp_path)
        _code().fetch(_dest)
        assert (_dest / "PKG-INFO").read_text() == _pkg_info("2.0")

    def test_version_parsed_from_hyphenated_name(self, tmp_path, monkeypatch):
        _archive = make_targz(
            {"my-pkg-3.4/x": "x", "my-pkg-3.4/PKG-INFO": _pkg_info("3.4", name="my-pkg")}
        )
        monkeypatch.setattr(IPip, "download", fake_download({"my-pkg-3.4.tar.gz": _archive}))
        _resolved = _code(package="my-pkg").fetch(make_dest(tmp_path))
        assert _resolved["version"] == "3.4"

    def test_version_comes_from_metadata_not_filename(self, tmp_path, monkeypatch):
        _archive = make_targz({"d-1.0/PKG-INFO": _pkg_info("1.0.post1")})
        monkeypatch.setattr(IPip, "download", fake_download({"d-1.0.tar.gz": _archive}))
        _resolved = _code().fetch(make_dest(tmp_path))
        assert _resolved == {"version": "1.0.post1", "filename": "d-1.0.tar.gz", **_NO_REQUIRES}

    def test_requirements_are_recorded(self, tmp_path, monkeypatch):
        _info = _pkg_info("1.0", requires_python=">=3.9", requires_dist=("a>=1", "b; extra == 'x'"))
        _archive = make_targz({"demo-1.0/PKG-INFO": _info})
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.0.tar.gz": _archive}))
        _resolved = _code().fetch(make_dest(tmp_path))
        assert _resolved["requires_python"] == ">=3.9"
        assert _resolved["requires_dist"] == ["a>=1", "b; extra == 'x'"]

    def test_malformed_requirement_does_not_fail_the_fetch(self, tmp_path, monkeypatch):
        _archive = make_targz({"demo-1.0/PKG-INFO": _pkg_info("1.0", requires_dist=("!!!",))})
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.0.tar.gz": _archive}))
        assert _code().fetch(make_dest(tmp_path))["requires_dist"] == ["!!!"]

    def test_missing_pkg_info_falls_back_to_the_filename(self, tmp_path, monkeypatch):
        _archive = make_targz({"demo-1.0/setup.py": "S"})
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.0.tar.gz": _archive}))
        _dest = make_dest(tmp_path)
        _resolved = _code().fetch(_dest)
        assert _resolved == {"version": "1.0", "filename": "demo-1.0.tar.gz", **_NO_REQUIRES}
        assert (_dest / "setup.py").read_text() == "S"

    def test_missing_pkg_info_and_unparsable_filename(self, tmp_path, monkeypatch):
        _archive = make_targz({"demo-1.0/setup.py": "S"})
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.0.tgz": _archive}))
        with pytest.raises(RuntimeError, match="No PKG-INFO in the sdist of demo"):
            _code().fetch(make_dest(tmp_path))

    def test_pkg_info_without_version(self, tmp_path, monkeypatch):
        _archive = make_targz({"d-1.0/PKG-INFO": "Metadata-Version: 2.1\nName: demo\n"})
        monkeypatch.setattr(IPip, "download", fake_download({"d-1.0.tar.gz": _archive}))
        with pytest.raises(RuntimeError, match="Unusable metadata of demo"):
            _code().fetch(make_dest(tmp_path))

    def test_other_distribution_is_rejected(self, tmp_path, monkeypatch):
        _archive = make_targz({"x-1.0/PKG-INFO": _pkg_info("1.0", name="other")})
        monkeypatch.setattr(IPip, "download", fake_download({"x-1.0.tar.gz": _archive}))
        with pytest.raises(RuntimeError, match="Fetched other 1.0 while demo was requested"):
            _code().fetch(make_dest(tmp_path))

    def test_other_version_is_rejected(self, tmp_path, monkeypatch):
        _archive = make_targz({"demo-2.0/PKG-INFO": _pkg_info("2.0")})
        monkeypatch.setattr(IPip, "download", fake_download({"demo-2.0.tar.gz": _archive}))
        _dest = make_dest(tmp_path)
        with pytest.raises(RuntimeError, match="Fetched demo 2.0 while 1.0 was requested"):
            _code(version="1.0").fetch(_dest)
        assert list(_dest.iterdir()) == []

    def test_equivalent_version_spelling_is_accepted(self, tmp_path, monkeypatch):
        _archive = make_targz({"demo-1.0/PKG-INFO": _pkg_info("1.0")})
        monkeypatch.setattr(IPip, "download", fake_download({"demo-1.0.tar.gz": _archive}))
        assert _code(version="1.0.0").fetch(make_dest(tmp_path))["version"] == "1.0"

    @pytest.mark.parametrize(
        ("filename", "mode"),
        [("d-1.0.tar.bz2", "w:bz2"), ("d-1.0.tgz", "w:gz")],
    )
    def test_other_tar_suffixes(self, tmp_path, monkeypatch, filename, mode):
        _data = make_targz({"d-1.0/f": "f", "d-1.0/PKG-INFO": _pkg_info("1.0")}, mode=mode)
        monkeypatch.setattr(IPip, "download", fake_download({filename: _data}))
        _dest = make_dest(tmp_path)
        _resolved = _code().fetch(_dest)
        assert (_dest / "f").read_text() == "f"
        assert _resolved["version"] == "1.0"

    def test_no_archive(self, tmp_path, monkeypatch):
        monkeypatch.setattr(IPip, "download", fake_download({}))
        with pytest.raises(RuntimeError, match=r"Expected one sdist for demo, got: \[\]"):
            _code().fetch(make_dest(tmp_path))

    def test_multiple_archives(self, tmp_path, monkeypatch):
        monkeypatch.setattr(IPip, "download", fake_download({"d-1.tar.gz": b"", "d-2.tar.gz": b""}))
        with pytest.raises(RuntimeError, match=r"Expected one sdist.*d-1.tar.gz.*d-2.tar.gz"):
            _code().fetch(make_dest(tmp_path))

    def test_corrupt_archive(self, tmp_path, monkeypatch):
        monkeypatch.setattr(IPip, "download", fake_download({"d-1.tar.gz": b"not a tar"}))
        with pytest.raises(tarfile.TarError):
            _code().fetch(make_dest(tmp_path))

    def test_path_traversal_in_tar_is_blocked(self, tmp_path, monkeypatch):
        _archive = make_targz({"../evil.txt": "x", "d-1/ok": "ok"})
        monkeypatch.setattr(IPip, "download", fake_download({"d-1.tar.gz": _archive}))
        _dest = make_dest(tmp_path)
        with pytest.raises(tarfile.TarError):
            _code().fetch(_dest)
        assert not (tmp_path / "evil.txt").exists()
        assert not (_dest / "evil.txt").exists()

    def test_pip_failure_propagates(self, tmp_path, monkeypatch):
        def _download(**kwargs):
            raise RuntimeError("pip download failed")

        monkeypatch.setattr(IPip, "download", staticmethod(_download))
        with pytest.raises(RuntimeError, match="pip download failed"):
            _code().fetch(make_dest(tmp_path))

    def test_extract_creates_dest(self, tmp_path):
        _zip = tmp_path / "x.zip"
        _zip.write_bytes(make_zip({"a/b.txt": "B"}))
        _dest = tmp_path / "out" / "nested"
        _code()._extract(_zip, _dest)
        assert (_dest / "a" / "b.txt").read_text() == "B"

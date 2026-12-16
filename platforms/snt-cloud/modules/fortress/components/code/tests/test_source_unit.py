import tarfile

from fortress.components.code.source import md5_of, pack


def _tree(root):
    (root / "app").mkdir(parents=True)
    (root / "app" / "main.py").write_text("print('hi')\n")
    (root / "pyproject.toml").write_text("[project]\n")
    (root / "run.sh").write_text("#!/bin/sh\n")
    (root / "run.sh").chmod(0o755)


def test_pack_is_deterministic(tmp_path):
    _src = tmp_path / "src"
    _tree(_src)

    pack(_src, tmp_path / "a.tar.gz")
    # Touching a file must not change the bytes
    (_src / "app" / "main.py").touch()
    pack(_src, tmp_path / "b.tar.gz")

    assert md5_of(tmp_path / "a.tar.gz") == md5_of(tmp_path / "b.tar.gz")


def test_pack_changes_with_content(tmp_path):
    _src = tmp_path / "src"
    _tree(_src)
    pack(_src, tmp_path / "a.tar.gz")

    (_src / "app" / "main.py").write_text("print('bye')\n")
    pack(_src, tmp_path / "b.tar.gz")

    assert md5_of(tmp_path / "a.tar.gz") != md5_of(tmp_path / "b.tar.gz")


def test_pack_lists_relative_paths_and_keeps_modes(tmp_path):
    _src = tmp_path / "src"
    _tree(_src)
    pack(_src, tmp_path / "out" / "a.tar.gz")

    with tarfile.open(tmp_path / "out" / "a.tar.gz") as _tar:
        _names = _tar.getnames()
        assert _names == ["app", "app/main.py", "pyproject.toml", "run.sh"]
        assert _tar.getmember("run.sh").mode & 0o111
        assert _tar.getmember("app/main.py").mtime == 0

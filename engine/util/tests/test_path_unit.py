from __future__ import annotations

from pathlib import Path

import pytest

from engine.util.path import IPath


class TestIsFile:
    def test_true_for_file(self, tmp_path: Path):
        _target = tmp_path / "a.txt"
        _target.touch()
        assert IPath.is_file(_target) is True

    def test_false_for_dir_and_missing(self, tmp_path: Path):
        assert IPath.is_file(tmp_path) is False
        assert IPath.is_file(tmp_path / "missing") is False

    def test_expands_user_home(self, tmp_path: Path, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path))
        (tmp_path / "a.txt").touch()
        assert IPath.is_file("~/a.txt") is True


class TestIsDir:
    def test_true_for_dir(self, tmp_path: Path):
        assert IPath.is_dir(tmp_path) is True

    def test_false_for_file_and_missing(self, tmp_path: Path):
        _target = tmp_path / "a.txt"
        _target.touch()
        assert IPath.is_dir(_target) is False
        assert IPath.is_dir(tmp_path / "missing") is False

    def test_expands_user_home(self, tmp_path: Path, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path))
        (tmp_path / "d").mkdir()
        assert IPath.is_dir("~/d") is True


class TestResolveFile:
    def test_missing_file_is_returned_by_default(self, tmp_path: Path):
        _target = tmp_path / "a.txt"
        assert IPath.resolve_file(_target) == _target.resolve()
        assert not _target.exists()

    def test_returns_absolute_path(self, tmp_path: Path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert IPath.resolve_file("a/../b.txt") == (tmp_path / "b.txt").resolve()

    def test_check_passes_for_existing_file(self, tmp_path: Path):
        _target = tmp_path / "a.txt"
        _target.touch()
        assert IPath.resolve_file(_target, check=True) == _target.resolve()

    def test_check_raises_for_missing_file(self, tmp_path: Path):
        with pytest.raises(FileNotFoundError, match="File not found"):
            IPath.resolve_file(tmp_path / "a.txt", check=True)

    def test_check_raises_for_directory(self, tmp_path: Path):
        with pytest.raises(FileNotFoundError):
            IPath.resolve_file(tmp_path, check=True)

    def test_ensure_creates_missing_file(self, tmp_path: Path):
        _target = tmp_path / "a.txt"
        IPath.resolve_file(_target, ensure=True)
        assert _target.is_file()

    def test_ensure_keeps_existing_content(self, tmp_path: Path):
        _target = tmp_path / "a.txt"
        _target.write_text("keep")
        IPath.resolve_file(_target, ensure=True)
        assert _target.read_text() == "keep"

    def test_ensure_fails_without_parent_directory(self, tmp_path: Path):
        with pytest.raises(FileNotFoundError):
            IPath.resolve_file(tmp_path / "sub" / "a.txt", ensure=True)

    def test_check_runs_before_ensure(self, tmp_path: Path):
        _target = tmp_path / "a.txt"
        with pytest.raises(FileNotFoundError):
            IPath.resolve_file(_target, check=True, ensure=True)
        assert not _target.exists()


class TestResolveDir:
    def test_missing_dir_is_returned_by_default(self, tmp_path: Path):
        _target = tmp_path / "d"
        assert IPath.resolve_dir(_target) == _target.resolve()
        assert not _target.exists()

    def test_expands_user_home(self, tmp_path: Path, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path))
        assert IPath.resolve_dir("~/x") == (tmp_path / "x").resolve()

    def test_check_passes_for_existing_dir(self, tmp_path: Path):
        assert IPath.resolve_dir(tmp_path, check=True) == tmp_path.resolve()

    def test_check_raises_for_missing_dir(self, tmp_path: Path):
        with pytest.raises(FileNotFoundError, match="Directory not found"):
            IPath.resolve_dir(tmp_path / "d", check=True)

    def test_check_raises_for_file(self, tmp_path: Path):
        _target = tmp_path / "a.txt"
        _target.touch()
        with pytest.raises(FileNotFoundError):
            IPath.resolve_dir(_target, check=True)

    def test_ensure_creates_nested_dirs(self, tmp_path: Path):
        _target = tmp_path / "a" / "b" / "c"
        IPath.resolve_dir(_target, ensure=True)
        assert _target.is_dir()

    def test_ensure_is_idempotent(self, tmp_path: Path):
        _target = tmp_path / "d"
        IPath.resolve_dir(_target, ensure=True)
        IPath.resolve_dir(_target, ensure=True)
        assert _target.is_dir()

    def test_check_runs_before_ensure(self, tmp_path: Path):
        _target = tmp_path / "d"
        with pytest.raises(FileNotFoundError):
            IPath.resolve_dir(_target, check=True, ensure=True)
        assert not _target.exists()


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "b.txt").touch()
    (tmp_path / "a.txt").touch()
    (tmp_path / "d1" / "d2").mkdir(parents=True)
    (tmp_path / "d1" / "c.txt").touch()
    (tmp_path / "d1" / "d2" / "e.txt").touch()
    return tmp_path


class TestListFiles:
    def test_non_recursive_returns_sorted_top_level_files(self, tree: Path):
        assert IPath.list_files(tree) == [
            (tree / "a.txt").resolve(),
            (tree / "b.txt").resolve(),
        ]

    def test_recursive_includes_nested_files(self, tree: Path):
        assert IPath.list_files(tree, recursive=True) == sorted(
            [
                (tree / "a.txt").resolve(),
                (tree / "b.txt").resolve(),
                (tree / "d1" / "c.txt").resolve(),
                (tree / "d1" / "d2" / "e.txt").resolve(),
            ]
        )

    def test_missing_dir_returns_empty(self, tmp_path: Path):
        assert IPath.list_files(tmp_path / "missing") == []

    def test_file_path_returns_empty(self, tree: Path):
        assert IPath.list_files(tree / "a.txt") == []

    def test_does_not_create_missing_dir(self, tmp_path: Path):
        IPath.list_files(tmp_path / "missing")
        assert not (tmp_path / "missing").exists()


class TestListDirs:
    def test_non_recursive_returns_top_level_dirs(self, tree: Path):
        assert IPath.list_dirs(tree) == [(tree / "d1").resolve()]

    def test_recursive_includes_nested_dirs(self, tree: Path):
        assert IPath.list_dirs(tree, recursive=True) == [
            (tree / "d1").resolve(),
            (tree / "d1" / "d2").resolve(),
        ]

    def test_missing_dir_returns_empty(self, tmp_path: Path):
        assert IPath.list_dirs(tmp_path / "missing") == []

    def test_file_path_returns_empty(self, tree: Path):
        assert IPath.list_dirs(tree / "a.txt") == []

    def test_empty_dir_returns_empty(self, tmp_path: Path):
        assert IPath.list_dirs(tmp_path) == []

from __future__ import annotations

import subprocess

import pytest
from pydantic import ValidationError

from engine.package.item import GithubRepo, PackageItemKey, PackageItemKind
from engine.package.item import github_repo as github_module

from ._helpers import make_dest

REAL_RUN = subprocess.run


def _gh(**kwargs) -> GithubRepo:
    kwargs.setdefault("url", "https://github.com/octo/hello")
    return GithubRepo(name="g", **kwargs)


class TestValidation:
    def test_defaults(self):
        _g = _gh()
        assert _g.kind is PackageItemKind.GITHUB_REPO
        assert _g.ref == "HEAD"

    @pytest.mark.parametrize(
        ("url", "owner", "repo"),
        [
            ("https://github.com/octo/hello", "octo", "hello"),
            ("https://github.com/octo/hello.git", "octo", "hello"),
            ("git@github.com:octo/hello", "octo", "hello"),
            ("git@github.com:octo/hello.git", "octo", "hello"),
            ("https://github.com/a.b-c/d_e.f", "a.b-c", "d_e.f"),
            ("https://github.com/octo/hello.js", "octo", "hello.js"),
        ],
    )
    def test_valid_url(self, url, owner, repo):
        _g = _gh(url=url)
        assert (_g.owner, _g.repo) == (owner, repo)

    @pytest.mark.parametrize(
        "url",
        [
            "",
            "http://github.com/o/r",
            "https://gitlab.com/o/r",
            "https://github.com/o",
            "https://github.com/o/r/",
            "https://github.com/o/r/tree/main",
            "https://github.com/o/r extra",
            "https://github.com/o/r\n",
            "https://evil.com/github.com/o/r",
            "https://user@github.com/o/r",
            "ssh://git@github.com/o/r",
            "git@gitlab.com:o/r",
            "file:///etc/passwd",
            "/local/path",
            "--upload-pack=evil",
        ],
    )
    def test_invalid_url(self, url):
        with pytest.raises(ValidationError, match="Not a valid github repo url"):
            _gh(url=url)

    @pytest.mark.parametrize(
        "ref",
        ["HEAD", "main", "v1.2.3", "feature/x", "release-1.0", "a" * 40, "user@tag", "1.0", "_x"],
    )
    def test_valid_ref(self, ref):
        assert _gh(ref=ref).ref == ref

    @pytest.mark.parametrize(
        "ref",
        [
            "",
            "-x",
            "--upload-pack=evil",
            ".hidden",
            "/abs",
            "a..b",
            "a/../b",
            "a b",
            "a;b",
            "a\nb",
            "a:b",
            "a\n",
        ],
    )
    def test_invalid_ref(self, ref):
        with pytest.raises(ValidationError, match="Invalid git ref"):
            _gh(ref=ref)

    def test_url_required(self):
        with pytest.raises(ValidationError):
            GithubRepo(name="g")

    def test_kind_cannot_be_changed(self):
        with pytest.raises(ValidationError):
            GithubRepo(name="g", url="https://github.com/o/r", kind=PackageItemKind.PYPI_CODE)

    def test_owner_repo_raise_when_url_unmatchable(self):
        _g = _gh()
        object.__setattr__(_g, "url", "bad")
        with pytest.raises(RuntimeError, match="Failed to extract owner"):
            _ = _g.owner
        with pytest.raises(RuntimeError, match="Failed to extract repo"):
            _ = _g.repo


class TestRoundTrip:
    def test_key(self):
        assert _gh().key == PackageItemKey(name="g", kind="github_repo")

    def test_dump_has_only_the_description(self):
        assert _gh(ref="v1").model_dump(mode="json") == {
            "name": "g",
            "kind": "github_repo",
            "url": "https://github.com/octo/hello",
            "ref": "v1",
        }

    def test_from_mapping_inverts_dump(self):
        _g = _gh(ref="v1")
        assert GithubRepo.from_mapping(_g.model_dump(mode="json")) == _g

    def test_kind_spelling_in_mapping(self):
        _data = {"name": "g", "kind": "GITHUB_REPO", "url": "https://github.com/o/r"}
        assert GithubRepo.from_mapping(_data).kind is PackageItemKind.GITHUB_REPO


class TestGit:
    def test_success_returns_stdout_and_builds_command(self, tmp_path, monkeypatch):
        _calls = []

        def _run(cmd, **kwargs):
            _calls.append((cmd, kwargs))
            return subprocess.CompletedProcess(cmd, 0, stdout="out\n", stderr="")

        monkeypatch.setattr(github_module.subprocess, "run", _run)
        assert _gh()._git(tmp_path, "status", "--short") == "out\n"
        _cmd, _kw = _calls[0]
        assert _cmd == ["git", "status", "--short"]
        assert _kw["cwd"] == tmp_path
        assert _kw["check"] is True
        assert _kw["capture_output"] is True
        assert _kw["text"] is True
        assert _kw["timeout"] == 300
        _env = _kw["env"]
        assert _env["GIT_TERMINAL_PROMPT"] == "0"
        assert _env["GIT_CONFIG_COUNT"] == "1"
        assert _env["GIT_CONFIG_KEY_0"] == "advice.detachedHead"
        assert _env["GIT_CONFIG_VALUE_0"] == "false"

    def test_env_inherits_process_environment(self, tmp_path, monkeypatch):
        monkeypatch.setenv("MY_MARKER_VAR", "1")
        _seen = {}

        def _run(cmd, **kwargs):
            _seen.update(kwargs["env"])
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr(github_module.subprocess, "run", _run)
        _gh()._git(tmp_path, "version")
        assert _seen.get("MY_MARKER_VAR") == "1"

    def test_called_process_error(self, tmp_path, monkeypatch):
        def _run(cmd, **kwargs):
            raise subprocess.CalledProcessError(128, cmd, stderr="fatal: nope")

        monkeypatch.setattr(github_module.subprocess, "run", _run)
        _g = _gh(ref="main")
        with pytest.raises(
            RuntimeError, match=r"git fetch failed for .*octo/hello@main:\nfatal: nope"
        ) as _info:
            _g._git(tmp_path, "fetch")
        assert isinstance(_info.value.__cause__, subprocess.CalledProcessError)

    def test_timeout(self, tmp_path, monkeypatch):
        def _run(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, 1)

        monkeypatch.setattr(github_module.subprocess, "run", _run)
        with pytest.raises(RuntimeError, match="git fetch timed out") as _info:
            _gh()._git(tmp_path, "fetch")
        assert isinstance(_info.value.__cause__, subprocess.TimeoutExpired)


@pytest.fixture
def local_origin(tmp_path, monkeypatch):
    """A local git repo standing in for GitHub: `https://github.com/...` is rewritten to it."""
    _origin = tmp_path / "origin"
    _origin.mkdir()
    _cfg = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]

    def _git(*args: str) -> str:
        _out = REAL_RUN(
            ["git", *_cfg, *args], cwd=_origin, check=True, capture_output=True, text=True
        )
        return _out.stdout.strip()

    _git("init", "--quiet", "-b", "main")
    (_origin / "a.txt").write_text("v1")
    _git("add", ".")
    _git("commit", "--quiet", "-m", "one")
    _git("tag", "v1")
    _sha1 = _git("rev-parse", "HEAD")
    (_origin / "a.txt").write_text("v2")
    (_origin / "sub").mkdir()
    (_origin / "sub" / "b.txt").write_text("b")
    _git("add", ".")
    _git("commit", "--quiet", "-m", "two")
    _sha2 = _git("rev-parse", "HEAD")
    _git("branch", "dev", "v1")

    _calls: list[list[str]] = []

    def _run(cmd, **kwargs):
        _cmd = [f"file://{_origin}" if _c.startswith("https://github.com/") else _c for _c in cmd]
        _calls.append(list(cmd))
        return REAL_RUN(_cmd, **kwargs)

    monkeypatch.setattr(github_module.subprocess, "run", _run)

    class _Origin:
        path = _origin
        sha1 = _sha1
        sha2 = _sha2
        calls = _calls
        git = staticmethod(_git)

    return _Origin


class TestFetch:
    def test_default_head(self, tmp_path, local_origin):
        _dest = make_dest(tmp_path)
        _resolved = _gh().fetch(_dest)
        assert (_dest / "a.txt").read_text() == "v2"
        assert (_dest / "sub" / "b.txt").read_text() == "b"
        assert not (_dest / ".git").exists()
        assert _resolved == {"sha": local_origin.sha2}

    def test_tag(self, tmp_path, local_origin):
        _dest = make_dest(tmp_path)
        _resolved = _gh(ref="v1").fetch(_dest)
        assert (_dest / "a.txt").read_text() == "v1"
        assert not (_dest / "sub").exists()
        assert _resolved["sha"] == local_origin.sha1

    def test_branch(self, tmp_path, local_origin):
        _dest = make_dest(tmp_path)
        _gh(ref="dev").fetch(_dest)
        assert (_dest / "a.txt").read_text() == "v1"

    def test_full_sha(self, tmp_path, local_origin):
        _dest = make_dest(tmp_path)
        _resolved = _gh(ref=local_origin.sha1).fetch(_dest)
        assert (_dest / "a.txt").read_text() == "v1"
        assert _resolved["sha"] == local_origin.sha1

    def test_is_shallow_fetch(self, tmp_path, local_origin):
        _gh().fetch(make_dest(tmp_path))
        _fetch = next(_c for _c in local_origin.calls if "fetch" in _c)
        _i = _fetch.index("--depth")
        assert _fetch[_i : _i + 2] == ["--depth", "1"]

    def test_unknown_ref_fails(self, tmp_path, local_origin):
        with pytest.raises(RuntimeError, match="git fetch failed"):
            _gh(ref="no-such-ref").fetch(make_dest(tmp_path))

    def test_moving_ref_resolves_to_the_commit_at_fetch_time(self, tmp_path, local_origin):
        _g = _gh(ref="dev")
        _before = _g.fetch(make_dest(tmp_path))
        local_origin.git("branch", "-f", "dev", "main")
        (tmp_path / "later").mkdir()
        _after = _g.fetch(make_dest(tmp_path / "later"))
        assert _before["sha"] == local_origin.sha1
        assert _after["sha"] == local_origin.sha2

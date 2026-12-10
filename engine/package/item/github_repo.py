from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import (
    Field,
    field_validator,
)

from engine.util.environ import IEnviron

from ._common import BasePackageItem
from ._kind import PackageItemKind

URL_PATTERN: str = (
    r"^(?:https://github\.com/|git@github\.com:)(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?$"
)
REF_PATTERN: str = r"^\w[\w./@-]*$"


class GithubRepo(BasePackageItem):
    """
    Source code of a GitHub repository, fetched at one commit.

    Only `https://github.com/<owner>/<repo>` and `git@github.com:<owner>/<repo>`
    are accepted; credentials come from the local git/ssh configuration.

    Attributes:
    ----------
        owner (str):
            Repository owner taken from `url`
        repo (str):
            Repository name taken from `url`

    Args:
    ----------
        name (str):
            Unique within its kind; a different version of the same repository is another item
        url (str):
            Repository URL
        ref (str):
            Branch, tag or full commit SHA; defaults to the remote `HEAD`.
            A moving ref is fetched at whatever commit it points to then;
            the commit is returned by `fetch` as `sha`

    Methods:
    ----------
        fetch (dict):
            writes a shallow checkout without `.git` into `dest` and returns `{"sha": ...}`

    Example:
    ----------
        ```python
        from pathlib import Path

        from engine.package.item.github_repo import GithubRepo

        # HTTPS and SSH urls are both accepted
        _item = GithubRepo(name="requests", url="https://github.com/psf/requests", ref="v2.32.3")
        _item = GithubRepo(name="requests", url="git@github.com:psf/requests.git")  # ref defaults to HEAD

        _item.owner  # "psf"
        _item.repo  # "requests"
        _item.key  # github_repo/requests

        # Fetch into an existing empty directory; the commit is the resolved ref
        _facts = _item.fetch(Path("/tmp/requests"))  # {"sha": "<40-char commit sha>"}

        # Anything else is rejected
        GithubRepo(name="x", url="https://gitlab.com/a/b")  # ValidationError
        GithubRepo(name="x", url="https://github.com/a/b", ref="../main")  # ValidationError
        ```

    """

    kind: Literal[PackageItemKind.GITHUB_REPO] = PackageItemKind.GITHUB_REPO
    _url_regex: ClassVar[re.Pattern] = re.compile(URL_PATTERN)
    _ref_regex: ClassVar[re.Pattern] = re.compile(REF_PATTERN)
    _timeout: ClassVar[int] = 300

    url: str = Field(
        ...,
        description="URL of the GitHub repository",
    )
    ref: str = Field(
        "HEAD",
        description="Git reference (branch, tag, or commit SHA)",
    )

    @field_validator("url")
    @classmethod
    def _validate_url(
        cls,
        value: str,
    ) -> str:
        if not cls._url_regex.fullmatch(value):
            _msg: str = f"Not a valid github repo url: {value}"
            raise ValueError(_msg)
        return value

    @field_validator("ref")
    @classmethod
    def _validate_ref(
        cls,
        value: str,
    ) -> str:
        if not cls._ref_regex.fullmatch(value) or ".." in value:
            _msg: str = f"Invalid git ref: {value}"
            raise ValueError(_msg)
        return value

    @property
    def owner(self) -> str:
        _match: re.Match | None = self._url_regex.fullmatch(self.url)
        if _match is None:
            _msg: str = f"Failed to extract owner from URL: {self.url}"
            raise RuntimeError(_msg)
        else:
            return _match["owner"]

    @property
    def repo(self) -> str:
        _match: re.Match | None = self._url_regex.fullmatch(self.url)
        if _match is None:
            _msg: str = f"Failed to extract repo from URL: {self.url}"
            raise RuntimeError(_msg)
        else:
            return _match["repo"]

    def fetch(
        self,
        dest: Path,
    ) -> dict:
        # fetch the specified ref from the remote URL
        self._git(dest, "init", "--quiet")
        self._git(dest, "fetch", "--quiet", "--depth", "1", self.url, self.ref)

        _sha: str = self._git(dest, "rev-parse", "FETCH_HEAD^{commit}").strip()
        self._git(dest, "checkout", "--quiet", "--detach", "FETCH_HEAD")
        shutil.rmtree(dest / ".git")
        return {"sha": _sha}

    def _git(
        self,
        cwd: Path,
        *args: str,
    ) -> str:
        try:
            _result = subprocess.run(  # noqa: S603  # args are list-form; url and ref are validated
                ["git", *args],  # noqa: S607  # git is resolved from PATH on purpose
                cwd=cwd,
                check=True,
                capture_output=True,
                text=True,
                timeout=self._timeout,
                env={
                    **IEnviron.to_mapping(),
                    "GIT_TERMINAL_PROMPT": "0",
                    "GIT_CONFIG_COUNT": "1",
                    "GIT_CONFIG_KEY_0": "advice.detachedHead",
                    "GIT_CONFIG_VALUE_0": "false",
                },
            )
        except subprocess.CalledProcessError as _err:
            _msg: str = f"git {args[0]} failed for {self.url}@{self.ref}:\n{_err.stderr}"
            raise RuntimeError(_msg) from _err
        except subprocess.TimeoutExpired as _err:
            _msg: str = f"git {args[0]} timed out for {self.url}@{self.ref}"
            raise RuntimeError(_msg) from _err
        return _result.stdout

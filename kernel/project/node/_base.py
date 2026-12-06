from __future__ import annotations

from pathlib import Path
from typing import (
    Any,
    ClassVar,
    Self,
)

from kernel.project.profile._base import BaseProfile
from kernel.util.envfile import IEnvfile
from kernel.util.path import IPath

from ._error import DuplicateError


class BaseNode:
    """
    One node directory: a profile plus an optional envfile.

    Subclasses set `profile_class`; its `kind` decides the file names. The
    profile is required, the envfile is optional and reads as empty when missing.

    Files:
    ----------
    ```
    <home>/<kind>.yml
    <home>/<kind>.env
    ```

    Args:
    ----------
    path (str | Path):
        Node directory, must hold `<kind>.yml`

    Attributes:
    ----------
    kind (str):
        Kind of the profile class, e.g. `account`; names the files
    homepath (Path):
        Resolved node directory
    profile (BaseProfile):
        Parsed `<kind>.yml`
    envfile (dict[str, str]):
        Parsed `<kind>.env`, empty if missing; a copy on every access
    name (str | None):
        Profile `name`
    code (str):
        Profile `code`
    tags (dict[str, str]):
        Profile `tags`; a copy on every access
    resources (dict[str, Any]):
        Profile `resources`; a copy on every access

    Raises:
    ----------
    ProfileError:
        `<kind>.yml` is missing or invalid

    """

    profile_class: ClassVar[type[BaseProfile]]  # Subclass override

    def __init__(
        self,
        path: str | Path,
    ) -> None:
        self.kind: str = self.profile_class.kind
        self.homepath: Path = IPath.resolve_dir(path)

        # Resolve profile {{kind}}.yml
        self._profilepath: Path = self.homepath / f"{self.kind}.yml"
        self._profile: BaseProfile = self.profile_class.from_yaml(self._profilepath)

        # Resolve envfile {{kind}}.env
        self._envfilepath: Path = self.homepath / f"{self.kind}.env"
        self._envfile: dict[str, str] = IEnvfile.read(self._envfilepath)

    @property
    def profile(self) -> BaseProfile:
        return self._profile

    @property
    def envfile(self) -> dict[str, str]:
        return dict(self._envfile)

    @property
    def name(self) -> str | None:
        return self._profile.name

    @property
    def code(self) -> str:
        return self._profile.code

    @property
    def tags(self) -> dict[str, str]:
        return dict(self._profile.tags)

    @property
    def resources(self) -> dict[str, Any]:
        return dict(self._profile.resources)

    @classmethod
    def collect(
        cls,
        path: str | Path,
    ) -> dict[str, Self]:
        """
        Load every child directory of `path` as a node, keyed by code.

        Names starting with `.` or `_` are skipped. Raises `DuplicateError` if
        two children share a code.
        """
        _result: dict[str, Self] = {}
        for _subdir in IPath.list_dirs(
            path=path,
            recursive=False,
        ):
            if _subdir.name.startswith((".", "_")):
                continue
            _node: Self = cls(str(_subdir))
            _code: str = _node.code
            if _code in _result:
                _cls_repr: str = f"{cls.__name__}"
                _msg: str = (
                    f"Duplicate {_cls_repr} found with code '{_code}' "
                    f"at {_result[_code].homepath} "
                    f"and {_node.homepath}"
                )
                raise DuplicateError(_msg)
            _result[_code] = _node
        return _result

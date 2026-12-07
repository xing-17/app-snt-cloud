from __future__ import annotations

from pathlib import Path

from engine.util.path import IPath

from ._errors import NotFoundError
from .platform import Platform


class Workspace:
    """
    The app root and the platforms under it.

    Platforms are loaded once at construction. Unlike a platform's own
    `accounts/` and `modules/`, `platforms/` is not created if missing.

    Files:
    ----------
    ```
    <home>/platforms/<platform name>/platform.yml
    <home>/platforms/<platform name>/platform.env
    ```

    Args:
    ----------
    path (str | Path | None):
        Workspace directory, defaults to the app root

    Attributes:
    ----------
    home (Path):
        Class-level default workspace directory, the app root
    homepath (Path):
        Resolved workspace directory
    platforms_path (Path):
        `<home>/platforms`
    platforms (dict[str, Platform]):
        Platforms keyed by code

    Raises:
    ----------
    FileNotFoundError:
        The workspace directory or its `platforms/` directory does not exist
    DuplicateError:
        Two platforms share a code
    ProfileError:
        A platform's `platform.yml` is missing or invalid

    """

    # This file is engine/core/workspace.py,
    # so the app root is two levels above
    home: Path = Path(__file__).parent / "../.."

    def __init__(
        self,
        path: str | Path | None = None,
    ) -> None:
        self.homepath: Path = IPath.resolve_dir(
            path=path or self.home,
            check=True,
        )
        self.platforms_path: Path = IPath.resolve_dir(
            path=self.homepath / "platforms",
            check=True,
        )
        self._platforms_table: dict[str, Platform] = Platform.collect(
            path=self.platforms_path,
        )

    @property
    def platforms(self) -> list[Platform]:
        return list(self._platforms_table.values())

    def get_platform(
        self,
        code: str,
    ) -> Platform:
        _result: Platform | None = self._platforms_table.get(code)
        if not _result:
            _msg: str = f"Platform with code '{code}' not found"
            raise NotFoundError(_msg)
        return _result

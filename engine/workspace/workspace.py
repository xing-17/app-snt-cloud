from __future__ import annotations

from functools import cache
from pathlib import Path

from ._errors import NotFoundError
from .platform import Platform


class Workspace:
    """
    The app root and the platforms under it.

    The workspace is always the app root, two levels above this file. Platforms
    are loaded once at construction; a missing `platforms/` directory yields no
    platforms and is not created. Use `Workspace.load()` for a cached instance.

    Files:
    ----------
    ```
    <home>/platforms/<platform name>/platform.yml
    <home>/platforms/<platform name>/platform.env
    ```

    Attributes:
    ----------
    homepath (Path):
        The app root
    platforms_path (Path):
        `<home>/platforms`
    platforms (list[Platform]):
        All platforms, property
    platform_codes (list[str]):
        Codes of all platforms, property

    Raises:
    ----------
    DuplicateError:
        Two platforms share a code
    ProfileError:
        A platform's `platform.yml` is missing or invalid
    NotFoundError:
        `get_platform` is given an unknown code

    """

    def __init__(self) -> None:
        # This file is engine/workspace/workspace.py,
        # so the app root is two levels above
        self.homepath: Path = Path(__file__).resolve().parents[2]
        self.platforms_path: Path = self.homepath / "platforms"
        self._platforms_table: dict[str, Platform] = Platform.collect(self.platforms_path)

    @classmethod
    @cache
    def load(cls) -> Workspace:
        """
        Load the default workspace, using the class-level cache.
        All subsequent calls to `Workspace.load()` will return the cached instance.

        """
        return cls()

    @property
    def platforms(self) -> list[Platform]:
        return list(self._platforms_table.values())

    @property
    def platform_codes(self) -> list[str]:
        return list(self._platforms_table.keys())

    def get_platform(
        self,
        code: str,
    ) -> Platform:
        _result: Platform | None = self._platforms_table.get(code)
        if _result is None:
            _msg: str = f"Platform with code '{code}' not found"
            raise NotFoundError(_msg)
        return _result

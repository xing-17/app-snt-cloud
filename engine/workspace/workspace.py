from __future__ import annotations

from functools import cache
from pathlib import Path

from ._errors import DuplicateError, NotFoundError
from .platform import Platform
from .stackcoord import StackCoord


class Workspace:
    """
    The app root and the platforms under it.

    The workspace is always the app root, two levels above this file. Platforms
    are loaded once at construction; a missing `platforms/` directory yields no
    platforms and is not created. Use `Workspace.load()` for a cached instance.

    Stacks are identified by their stack name. Codes may contain `-`, so two
    stacks can produce the same name; that is rejected at construction.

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
    stackcoords (list[StackCoord]):
        Coordinates of the stacks of all platforms, property
    stacknames (list[str]):
        Stack names of all stacks, property

    Raises:
    ----------
    DuplicateError:
        Two platforms share a code, or two stacks share a stack name
    ProfileError:
        A platform's `platform.yml` is missing or invalid
    NotFoundError:
        `get_platform` / `find_stackcoord` is given an unknown code or stack name

    """

    def __init__(self) -> None:
        # This file is engine/workspace/workspace.py,
        # so the app root is two levels above
        self.homepath: Path = Path(__file__).resolve().parents[2]
        self.platforms_path: Path = self.homepath / "platforms"
        self._platforms_table: dict[str, Platform] = Platform.collect(self.platforms_path)
        self._stackcoords_table: dict[str, StackCoord] = self._resolve_stackcoords()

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

    @property
    def stackcoords(self) -> list[StackCoord]:
        return list(self._stackcoords_table.values())

    @property
    def stacknames(self) -> list[str]:
        return list(self._stackcoords_table.keys())

    def _resolve_stackcoords(self) -> dict[str, StackCoord]:
        _result: dict[str, StackCoord] = {}
        for _platform in self.platforms:
            for _coord in _platform.stackcoords:
                _name: str = _coord.stackname
                if _name in _result:
                    _prev: StackCoord = _result[_name]
                    _msg: str = (
                        f"Duplicate stack name '{_name}' found at "
                        f"{_prev.platform}/{_prev.account}/{_prev.module} and "
                        f"{_coord.platform}/{_coord.account}/{_coord.module}"
                    )
                    raise DuplicateError(_msg)
                _result[_name] = _coord
        return _result

    def get_platform(
        self,
        code: str,
    ) -> Platform:
        _result: Platform | None = self._platforms_table.get(code)
        if _result is None:
            _msg: str = f"Platform with code '{code}' not found"
            raise NotFoundError(_msg)
        return _result

    def find_stackcoord(
        self,
        stackname: str,
    ) -> StackCoord:
        _result: StackCoord | None = self._stackcoords_table.get(stackname)
        if _result is None:
            _msg: str = f"Stack '{stackname}' not found"
            raise NotFoundError(_msg)
        return _result

from __future__ import annotations

from pathlib import Path

from engine.node.platform import Platform
from engine.util.path import IPath


class Workspace:
    """
    The app root and the platforms under it.

    Platforms are loaded once at construction. Unlike a platform's own
    `accounts/` and `modules/`, `platforms/` is not created if missing.

    Files:
    ----------
    ```
    <home>/platforms/<platform name>/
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
        self.platforms: dict[str, Platform] = Platform.collect(
            path=self.platforms_path,
        )

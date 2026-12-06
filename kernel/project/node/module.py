from __future__ import annotations

from pathlib import Path
from typing import ClassVar, cast

from kernel.project.profile.module import ModuleProfile

from ._base import BaseNode


class Module(BaseNode):
    """
    One module of a platform, backed by its `ModuleProfile`.

    Files:
    ----------
    ```
    <home>/platforms/<platform name>/modules/<module name>/module.yml
    <home>/platforms/<platform name>/modules/<module name>/module.env
    <home>/platforms/<platform name>/modules/<module name>/module.py
    ```

    Args:
    ----------
    path (str | Path):
        Module directory, must hold `module.yml`

    Attributes:
    ----------
    profile (ModuleProfile):
        Parsed `module.yml`; the other attributes are inherited from `BaseNode`
    endpoint (Path):
        Path of `module.py`; the file is not required to exist

    """

    profile_class: ClassVar[type[ModuleProfile]] = ModuleProfile

    def __init__(
        self,
        path: str | Path,
    ) -> None:
        super().__init__(path)
        self.endpoint: Path = self.homepath / "module.py"

    @property
    def profile(self) -> ModuleProfile:
        return cast(ModuleProfile, self._profile)

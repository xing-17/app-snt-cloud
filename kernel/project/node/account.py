from __future__ import annotations

from pathlib import Path
from typing import ClassVar, cast

from kernel.project.profile.account import AccountProfile

from ._base import BaseNode


class Account(BaseNode):
    """
    One account of a platform, backed by its `AccountProfile`.

    Files:
    ----------
    ```
    <home>/platforms/<platform name>/accounts/<account name>/account.yml
    <home>/platforms/<platform name>/accounts/<account name>/account.env
    ```

    Args:
    ----------
    path (str | Path):
        Account directory, must hold `account.yml`

    Attributes:
    ----------
    profile (AccountProfile):
        Parsed `account.yml`; the other attributes are inherited from `BaseNode`

    """

    profile_class: ClassVar[type[AccountProfile]] = AccountProfile

    def __init__(
        self,
        path: str | Path,
    ) -> None:
        super().__init__(path)

    @property
    def profile(self) -> AccountProfile:
        return cast(AccountProfile, self._profile)

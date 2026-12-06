from __future__ import annotations

from pathlib import Path
from typing import ClassVar, cast

from kernel.project.profile.platform import PlatformProfile
from kernel.util.path import IPath

from ._base import BaseNode
from ._error import NotFoundError
from .account import Account
from .module import Module


class Platform(BaseNode):
    """
    One platform and the accounts and modules under it.

    `accounts/` and `modules/` are created if missing, and loaded once at
    construction. Codes are unique within each kind, but an account and a
    module may share one.

    Files:
    ----------
    ```
    <home>/platforms/<platform name>/platform.yml
    <home>/platforms/<platform name>/platform.env
    <home>/platforms/<platform name>/accounts/<account name>/
    <home>/platforms/<platform name>/modules/<module name>/
    ```

    Args:
    ----------
    path (str | Path):
        Platform directory, must hold `platform.yml`

    Attributes:
    ----------
    profile (PlatformProfile):
        Parsed `platform.yml`; the other common attributes are inherited from `BaseNode`
    accounts_path (Path):
        `<home>/accounts`, created if missing
    modules_path (Path):
        `<home>/modules`, created if missing

    Raises:
    ----------
    DuplicateError:
        Two accounts, or two modules, share a code
    NotFoundError:
        `get_account` / `get_module` is given an unknown code

    """

    profile_class: ClassVar[type[PlatformProfile]] = PlatformProfile

    def __init__(
        self,
        path: str | Path,
    ) -> None:
        super().__init__(path)
        self.accounts_path: Path = IPath.resolve_dir(
            path=self.homepath / "accounts",
            ensure=True,
        )
        self._accounts: dict[str, Account] = Account.collect(self.accounts_path)

        self.modules_path: Path = IPath.resolve_dir(
            path=self.homepath / "modules",
            ensure=True,
        )
        self._modules: dict[str, Module] = Module.collect(self.modules_path)

    @property
    def profile(self) -> PlatformProfile:
        return cast(PlatformProfile, self._profile)

    def list_accounts(self) -> list[Account]:
        return list(self._accounts.values())

    def get_account(
        self,
        code: str,
    ) -> Account:
        _result: Account | None = self._accounts.get(code)
        if _result is None:
            _msg: str = f"Account with code '{code}' not found"
            raise NotFoundError(_msg)
        return _result

    def list_modules(self) -> list[Module]:
        return list(self._modules.values())

    def get_module(
        self,
        code: str,
    ) -> Module:
        _result: Module | None = self._modules.get(code)
        if _result is None:
            _msg: str = f"Module with code '{code}' not found"
            raise NotFoundError(_msg)
        return _result

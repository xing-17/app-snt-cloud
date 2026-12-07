from __future__ import annotations

from pathlib import Path
from typing import ClassVar, cast

from engine.profile.platform import PlatformProfile
from engine.util.path import IPath

from ._base import BaseNode
from ._errors import NotFoundError
from .account import Account
from .module import Module
from .modulesgraph import ModulesGraph


class Platform(BaseNode):
    """
    One platform and the accounts and modules under it.

    `accounts/` and `modules/` are created if missing, and loaded once at
    construction. Codes are unique within each kind, but an account and a
    module may share one. Accounts and modules belong to one platform only, so
    module dependencies are resolved and validated within it.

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
    accounts (list[Account]):
        All accounts, property
    account_codes (list[str]):
        Codes of all accounts, property
    modules (list[Module]):
        All modules, property
    module_codes (list[str]):
        Codes of all modules, property

    Raises:
    ----------
    DuplicateError:
        Two accounts, or two modules, share a code
    NotFoundError:
        `get_account` / `get_module` is given an unknown code, or a module lists
        an unknown code in `upstream_modules`
    DependencyCycleError:
        Modules form a dependency cycle

    """

    profile_class: ClassVar[type[PlatformProfile]] = PlatformProfile

    def __init__(
        self,
        path: str | Path,
    ) -> None:
        super().__init__(path)

        # Load all accounts and construct accounts table
        # restricted by platform (account can not across platforms)
        self.accounts_path: Path = IPath.resolve_dir(
            path=self.homepath / "accounts",
            ensure=True,
        )
        self._accounts_table: dict[str, Account] = Account.collect(
            path=self.accounts_path,
        )

        # Load all modules and construct modules table
        # restricted by platform (module can not across platforms)
        self.modules_path: Path = IPath.resolve_dir(
            path=self.homepath / "modules",
            ensure=True,
        )
        self._modules_table: dict[str, Module] = Module.collect(
            path=self.modules_path,
        )
        self._modules_graph: ModulesGraph = ModulesGraph(
            modules=self._modules_table.values(),
        )

    @property
    def profile(self) -> PlatformProfile:
        return cast(PlatformProfile, self._profile)

    @property
    def accounts(self) -> list[Account]:
        return list(self._accounts_table.values())

    @property
    def account_codes(self) -> list[str]:
        return list(self._accounts_table.keys())

    @property
    def modules(self) -> list[Module]:
        return list(self._modules_table.values())

    @property
    def module_codes(self) -> list[str]:
        return list(self._modules_table.keys())

    def get_account(
        self,
        code: str,
    ) -> Account:
        _result: Account | None = self._accounts_table.get(code)
        if _result is None:
            _msg: str = f"Account with code '{code}' not found"
            raise NotFoundError(_msg)
        return _result

    def get_module(
        self,
        code: str,
    ) -> Module:
        _result: Module | None = self._modules_table.get(code)
        if _result is None:
            _msg: str = f"Module with code '{code}' not found"
            raise NotFoundError(_msg)
        return _result

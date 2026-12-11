from __future__ import annotations

from pathlib import Path
from typing import ClassVar, cast

from engine.profile.platform import PlatformProfile
from engine.util.path import IPath

from ._base import BaseNode
from ._errors import DuplicateError, NotFoundError
from .account import Account
from .module import Module
from .modulesgraph import ModulesGraph
from .stackcoord import StackCoord


class Platform(BaseNode):
    """
    One platform and the accounts and modules under it.

    `accounts/` and `modules/` are created if missing, and loaded once at
    construction. Codes are unique within each kind, but an account and a
    module may share one. Accounts and modules belong to one platform only, so
    module dependencies are resolved and validated within it.

    Every account and module pair is a stack, described by a `StackCoord` and
    keyed by its stack name. Codes may contain `-`, so two pairs can produce the
    same name; that is rejected at construction.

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
    modules_graph (ModulesGraph):
        Dependency graph of the modules, property
    stackcoords (list[StackCoord]):
        Coordinates of every account and module pair, property
    stacknames (list[str]):
        Stack names of all stacks, property

    Raises:
    ----------
    DuplicateError:
        Two accounts, or two modules, share a code, or two stacks share a stack name
    NotFoundError:
        `get_account` / `get_module` / `get_stackcoord` is given an unknown code or
        stack name, or a module lists an unknown code in `upstream_modules`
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

        # Load all stack coordinates for each account and module combination
        self._stackcoords_table: dict[str, StackCoord] = self._resolve_stackcoords()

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

    @property
    def modules_graph(self) -> ModulesGraph:
        return self._modules_graph

    @property
    def stackcoords(self) -> list[StackCoord]:
        return list(self._stackcoords_table.values())

    @property
    def stacknames(self) -> list[str]:
        return list(self._stackcoords_table.keys())

    def _resolve_stackcoords(self) -> dict[str, StackCoord]:
        _result: dict[str, StackCoord] = {}
        for _account_code in self.account_codes:
            for _module_code in self.module_codes:
                _coord: StackCoord = StackCoord(
                    platform=self.profile.code,
                    account=_account_code,
                    module=_module_code,
                )
                _name: str = _coord.stackname
                if _name in _result:
                    _prev: StackCoord = _result[_name]
                    _msg: str = (
                        f"Duplicate stack name '{_name}' found at "
                        f"{_prev.account}/{_prev.module} and "
                        f"{_coord.account}/{_coord.module}"
                    )
                    raise DuplicateError(_msg)
                _result[_name] = _coord
        return _result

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

    def get_stackcoord(
        self,
        stackname: str,
    ) -> StackCoord:
        _result: StackCoord | None = self._stackcoords_table.get(stackname)
        if _result is None:
            _msg: str = f"Stack '{stackname}' not found"
            raise NotFoundError(_msg)
        return _result

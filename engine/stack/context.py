from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from omegaconf import DictConfig, OmegaConf

from engine.workspace import (
    Account,
    Module,
    NotFoundError,
    Platform,
    StackCoord,
    Workspace,
)


class StackContext:
    """
    One stack: a module deployed to an account of a platform, read-only.

    `resources`, `tags` and the env are layered platform -> account -> module,
    the later layer wins. Build it with `from_stackcoord`, `from_workspace` or
    `from_stack`; they look the nodes up in a workspace, defaulting to `Workspace.load()`.

    Args:
    ----------
        platform (Platform):
            The platform
        account (Account):
            An account of the platform
        module (Module):
            A module of the platform

    Attributes:
    ----------
        stackcoord (StackCoord):
            Where the stack lives
        stackname (str):
            Stack name, property
        project (str):
            Pulumi project, the module code, property
        qualified_stackname (str):
            `organization/<project>/<stackname>`, property
        account_id (str):
            AWS account id of the account
        region (str):
            AWS region of the account
        homepath (Path):
            Module directory
        resources (DictConfig):
            Layered `resources`, read-only
        tags (DictConfig):
            Layered `tags`, read-only
        dotenv (dict[str, str]):
            Layered envfiles; a copy on every access, property

    Raises:
    ----------
        NotFoundError:
            A code or stack name is unknown, `from_stack` is given a project that is
            not the stack's, or `get_resources` is given an unknown path

    """

    def __init__(
        self,
        platform: Platform,
        account: Account,
        module: Module,
    ) -> None:
        self.platform: Platform = platform
        self.account: Account = account
        self.module: Module = module
        self.stackcoord: StackCoord = StackCoord(
            platform=self.platform.code,
            account=self.account.code,
            module=self.module.code,
        )

        self.account_id: str = self.account.profile.account
        self.region: str = self.account.profile.region
        self.homepath: Path = self.module.homepath

        # Composite configurations
        self.resources: DictConfig = self._overlay(
            layers=[
                self.platform.resources,
                self.account.resources,
                self.module.resources,
            ]
        )
        self.tags: DictConfig = self._overlay(
            layers=[
                self.platform.tags,
                self.account.tags,
                self.module.tags,
            ],
        )
        self._dotenv: dict[str, str] = {
            **self.platform.envfile,
            **self.account.envfile,
            **self.module.envfile,
        }

    @classmethod
    def from_stackcoord(
        cls,
        stackcoord: StackCoord,
        workspace: Workspace | None = None,
    ) -> StackContext:
        # Use this when you ideally have a StackCoord object
        if workspace is None:
            workspace = Workspace.load()
        _workspace: Workspace = workspace
        _platform: Platform = _workspace.get_platform(stackcoord.platform)
        return cls(
            platform=_platform,
            account=_platform.get_account(stackcoord.account),
            module=_platform.get_module(stackcoord.module),
        )

    @classmethod
    def from_workspace(
        cls,
        platform: str,
        account: str,
        module: str,
        workspace: Workspace | None = None,
    ) -> StackContext:
        # Use this when have the P, A, and M codes in hand
        return cls.from_stackcoord(
            stackcoord=StackCoord(
                platform=platform,
                account=account,
                module=module,
            ),
            workspace=workspace,
        )

    @classmethod
    def from_stack(
        cls,
        stack: str,
        project: str,
        workspace: Workspace | None = None,
    ) -> StackContext:
        """
        Find the stack Pulumi selected, from its stack name and project.

        """
        # Use this when you only have the stack name and project
        # especially from Pulumi's selected stack
        if workspace is None:
            workspace = Workspace.load()
        _workspace: Workspace = workspace
        _coord: StackCoord = _workspace.find_stackcoord(stack)
        if _coord.project != project:
            _msg: str = f"Stack '{stack}' belongs to project '{_coord.project}', not '{project}'"
            raise NotFoundError(_msg)
        return cls.from_stackcoord(_coord, _workspace)

    @staticmethod
    def _overlay(layers: list[Mapping]) -> DictConfig:
        _stage = [OmegaConf.create(dict(_x)) for _x in layers]
        _merged: DictConfig = OmegaConf.merge(*_stage)
        OmegaConf.set_readonly(_merged, True)
        return _merged

    @property
    def stackname(self) -> str:
        return self.stackcoord.stackname

    @property
    def project(self) -> str:
        return self.stackcoord.project

    @property
    def qualified_stackname(self) -> str:
        return self.stackcoord.qualified_stackname

    @property
    def dotenv(self) -> dict[str, str]:
        return dict(self._dotenv)

    def upstream_stackcoord(
        self,
        module: str,
    ) -> StackCoord:
        # Upstreams are the same account's stacks of the modules declared in `upstream_modules`
        if module not in self.module.profile.upstream_modules:
            _msg: str = (
                f"Module '{self.module.code}' does not declare '{module}' in upstream_modules"
            )
            raise NotFoundError(_msg)
        return self.stackcoord.with_module(module)

    def get_resources(
        self,
        keys: str | list[str] | None = None,
    ) -> Any:
        # `keys` is a path, e.g. ["vpc", "main"] -> resources["vpc"]["main"]; a str is one key
        _keys: list[str] = [keys] if isinstance(keys, str) else (keys or [])
        _node: Any = self.resources
        for _depth, _key in enumerate(_keys):
            if not isinstance(_node, DictConfig) or _key not in _node:
                _msg: str = f"Resource '{'.'.join(_keys[: _depth + 1])}' not found"
                raise NotFoundError(_msg)
            _node = _node[_key]
        if OmegaConf.is_config(_node):
            return OmegaConf.to_container(
                cfg=_node,
                resolve=True,
            )
        return _node

    def get_tags(self) -> dict:
        """
        Stack-level tags (platform -> account -> module), as a copy.

        `StackFramework` sets them as the AWS provider's `default_tags`, so every resource
        using the provider gets them in `tags_all`. Do not repeat them in a resource's own
        `tags`; a resource only adds tags about itself.

        """
        return OmegaConf.to_container(self.tags, resolve=True)

    def inject_dotenv(
        self,
        overwrite: bool = True,
    ) -> None:
        for _key, _value in self._dotenv.items():
            if overwrite or _key not in os.environ:
                os.environ[_key] = _value

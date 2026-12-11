from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

from engine.bootstrap import BootstrapContext
from engine.workspace import StackCoord, Workspace

from ._errors import PulumiError


class PulumiCommand:
    """
    The Pulumi CLI aimed at one stack, resolved from platform, account and module codes.

    Args:
    ----------
    platform (str), account (str), module (str):
        Codes in `platform.yml`, `account.yml` and `module.yml`
    workspace (Workspace | None):
        Defaults to `Workspace.load()`

    Attributes:
    ----------
    coord (StackCoord):
        The stack
    cwd (Path):
        The module directory, where `Pulumi.yaml` lives
    backend_url (str):
        Pulumi backend URL of the account's state bucket
    env (dict[str, str]):
        Environment of the Pulumi process, property

    Raises:
    ----------
    NotFoundError:
        A code is unknown
    BootstrapError:
        The account's state bucket name is invalid
    PulumiError:
        `run` cannot find the `pulumi` executable

    """

    def __init__(
        self,
        platform: str,
        account: str,
        module: str,
        *,
        workspace: Workspace | None = None,
    ) -> None:
        _workspace: Workspace = workspace or Workspace.load()
        _platform = _workspace.get_platform(platform)
        _account = _platform.get_account(account)
        _module = _platform.get_module(module)

        self.coord: StackCoord = StackCoord(
            platform=_platform.code,
            account=_account.code,
            module=_module.code,
        )
        self.cwd: Path = _module.homepath
        self.backend_url: str = BootstrapContext(_platform, _account).backend_url

    @property
    def env(self) -> dict[str, str]:
        _env: dict[str, str] = dict(os.environ)

        # The state bucket of the account decides,
        # not whatever `pulumi login` left behind
        _env["PULUMI_BACKEND_URL"] = self.backend_url

        # The stacks hold no secret config
        _env.setdefault("PULUMI_CONFIG_PASSPHRASE", "")
        return _env

    def argv(
        self,
        args: Sequence[str],
    ) -> list[str]:
        return [
            "pulumi",
            "--cwd",
            str(self.cwd),
            "--stack",
            self.coord.stackname,
            *args,
        ]

    def run(
        self,
        args: Sequence[str],
    ) -> int:
        """Run `pulumi <args>` on the stack and return its exit code."""
        if shutil.which("pulumi") is None:
            _msg: str = "the `pulumi` executable is not on PATH"
            raise PulumiError(_msg)
        return subprocess.run(  # noqa: S603
            self.argv(args),  # noqa: S603
            env=self.env,
            check=False,
        ).returncode  # noqa: S603

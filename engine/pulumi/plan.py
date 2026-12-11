from __future__ import annotations

import sys
from collections.abc import Sequence
from typing import ClassVar

from engine.workspace import Platform, Workspace

from ._errors import PulumiError
from .command import PulumiCommand


class PulumiPlan:
    """
    A Pulumi command run on a module's stack and, if asked, on the stacks around it.

    The stacks are those of the module's upstreams and downstreams in the same
    account, in deploy order (upstreams first); `destroy` runs in reverse.
    Stops at the first stack that fails.

    Args:
    ----------
    platform (str), account (str), module (str):
        Codes in `platform.yml`, `account.yml` and `module.yml`
    args (Sequence[str]):
        Pulumi arguments, e.g. `["up", "--yes"]`
    upstream (bool), downstream (bool):
        Also run on all modules the module depends on / that depend on it
    workspace (Workspace | None):
        Defaults to `Workspace.load()`

    Attributes:
    ----------
    commands (list[PulumiCommand]):
        One per stack, in run order

    Raises:
    ----------
    PulumiError:
        `upstream` or `downstream` is set for a command not in `scoped`
    NotFoundError:
        A code is unknown

    """

    scoped: ClassVar[tuple[str, ...]] = (
        "up",
        "destroy",
        "preview",
        "refresh",
    )

    def __init__(
        self,
        platform: str,
        account: str,
        module: str,
        args: Sequence[str],
        *,
        upstream: bool = False,
        downstream: bool = False,
        workspace: Workspace | None = None,
    ) -> None:
        self.args: list[str] = list(args)
        _verb: str = self.args[0] if self.args else ""
        if (upstream or downstream) and _verb not in self.scoped:
            _scope_repr: str = ", ".join(self.scoped)
            _msg: str = f"--upstream/--downstream only apply to {_scope_repr}"
            raise PulumiError(_msg)

        _workspace: Workspace = workspace or Workspace.load()
        _platform: Platform = _workspace.get_platform(platform)
        _modules = _platform.modules_graph.select(
            module,
            upstream=upstream,
            downstream=downstream,
        )
        if _verb == "destroy":
            _modules.reverse()

        self.commands: list[PulumiCommand] = []
        for _m in _modules:
            _command = PulumiCommand(
                platform=platform, account=account, module=_m.code, workspace=_workspace
            )
            self.commands.append(_command)

    def run(self) -> int:
        """Run the command on every stack in order and return the first non-zero exit code."""
        _verb: str = self.args[0]
        if len(self.commands) > 1:
            _names: str = ", ".join(_c.coord.stackname for _c in self.commands)
            print(f"pulumi {_verb} plan: {_names}", file=sys.stderr)
        for _command in self.commands:
            print(f"pulumi {_verb} {_command.coord.stackname} ({_command.cwd})", file=sys.stderr)
            _code: int = _command.run(self.args)
            if _code != 0:
                return _code
        return 0

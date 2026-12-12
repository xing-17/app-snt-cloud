from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pulumi

from .context import StackContext
from .framework import StackFramework


class StackProgram:
    """
    Entry of a Pulumi program: builds the module's stack and exports its outputs.

    Args:
    ----------
        stack_class (type[StackFramework]):
            The module's concrete stack; the engine never imports a module itself
        context (StackContext | None):
            The stack context; resolved from the stack Pulumi selected when None

    Methods:
    ----------
        from_module (StackProgram):
            e.g. `StackProgram.from_module(Path(__file__).parent).run()`; imports
            `<module name>.module` as a package, so the module's code uses relative imports
        run (StackFramework):
            e.g. `StackProgram(MyStack).run()`; injects the dotenv into the process,
            builds the stack and exports its outputs

    """

    def __init__(
        self,
        stack_class: type[StackFramework],
        context: StackContext | None = None,
    ) -> None:
        self.stack_class: type[StackFramework] = stack_class

        # when None: resolved from the stack Pulumi selected, in `run`
        self.context: StackContext | None = context

    @classmethod
    def from_module(
        cls,
        home: str | Path,
        context: StackContext | None = None,
    ) -> StackProgram:
        _home: Path = Path(home).resolve()
        _root: str = str(_home.parent)
        # The directory above the module makes `<module name>` an importable package
        if _root not in sys.path:
            sys.path.insert(0, _root)
        _module = importlib.import_module(f"{_home.name}.module")
        return cls(_module.Stack, context)

    def run(self) -> StackFramework:
        if self.context is None:
            # Retrieve the current Pulumi stack and project names
            _pulumi_stack_name: str = pulumi.get_stack()
            _pulumi_project_name: str = pulumi.get_project()
            self.context = StackContext.from_stack(
                stack=_pulumi_stack_name,
                project=_pulumi_project_name,
            )

        # Inject environment variables from
        # context's .env file into the current process
        self.context.inject_dotenv()
        _stack: StackFramework = self.stack_class(
            context=self.context,
        )
        _stack.export()
        return _stack

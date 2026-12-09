from __future__ import annotations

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

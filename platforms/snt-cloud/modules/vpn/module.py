from engine.stack import StackContext, StackFramework

from .components.cliffways.infra import CliffwaysUnit


class Stack(StackFramework):
    def __init__(
        self,
        context: StackContext,
    ) -> None:
        super().__init__(context)

        self.cliffways_unit = CliffwaysUnit(self)

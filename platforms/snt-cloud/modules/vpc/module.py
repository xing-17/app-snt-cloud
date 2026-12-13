from engine.stack import StackContext, StackFramework

from .components.main.infra import MainVpcUnit


class Stack(StackFramework):
    def __init__(
        self,
        context: StackContext,
    ) -> None:
        super().__init__(context)

        self.main_vpc = MainVpcUnit(self)

from engine.stack import StackContext, StackFramework

from .components.bucket.infra import BucketUnit


class Stack(StackFramework):
    def __init__(
        self,
        context: StackContext,
    ) -> None:
        super().__init__(context)

        self.bucket_unit = BucketUnit(self)

from __future__ import annotations

from typing import Any

import pulumi
from pulumi import ComponentResource, ResourceOptions

from .context import StackContext
from .framework import StackFramework
from .outputs import StackOutputs


class StackComponent(ComponentResource):
    """
    A group of resources in one stack; its resources are parented to it.

    Args:
    ----------
        stack (StackFramework):
            The stack it belongs to; gives the context and the provider
        name (str):
            Component name
        token (str | None):
            Pulumi type token, default `<platform>:<module>:<class name>`
        opts (pulumi.ResourceOptions | None):
            Layered over the stack's `opts()`

    Methods:
    ----------
        opts (pulumi.ResourceOptions):
            e.g. `self.opts(protect=True)`; parented to the component, your keywords win
        done (None):
            Call last; registers `outputs` and adds them to the stack's outputs

    """

    def __init__(
        self,
        stack: StackFramework,
        name: str,
        token: str | None = None,
        opts: ResourceOptions | None = None,
    ) -> None:
        super().__init__(
            self._resolve_token(
                value=token,
                context=stack.context,
            ),
            name=name,
            props=None,
            opts=ResourceOptions.merge(stack.opts(), opts),
        )
        self.stack: StackFramework = stack
        self.context: StackContext = stack.context
        self.name: str = name
        self.outputs: StackOutputs = StackOutputs()

    def _resolve_token(
        self,
        value: str | None = None,
        context: StackContext | None = None,
    ) -> str:
        if value is None:
            if context is None:
                raise ValueError("Token value cannot be None")
            else:
                _p: str = context.stackcoord.platform
                _m: str = context.stackcoord.module
            return f"{_p}:{_m}:{type(self).__name__}"
        return value

    def opts(
        self,
        **kwargs: Any,
    ) -> pulumi.ResourceOptions:
        return ResourceOptions.merge(
            ResourceOptions(parent=self),
            ResourceOptions(**kwargs),
        )

    def done(self) -> None:
        self.register_outputs(dict(self.outputs))
        self.stack.outputs.update(self.outputs)

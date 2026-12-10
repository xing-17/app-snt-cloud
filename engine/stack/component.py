from __future__ import annotations

from typing import Any

import pulumi
from pulumi import ComponentResource, ResourceOptions

from ._errors import StackOutputError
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

    Example:
    ----------
        ```python
        from pulumi_aws.s3 import Bucket

        from engine.stack import StackComponent, StackContext, StackFramework


        class BucketUnit(StackComponent):
            def __init__(self, stack: StackFramework, name: str = "bucket") -> None:
                super().__init__(stack, name)
                _conf: dict = self.context.get_resources(["bucket", "data"])
                self.data = Bucket(
                    "bucket/data",
                    bucket=_conf["name"],
                    tags=self.context.get_tags({"Name": _conf["name"]}),
                    opts=self.opts(protect=True),
                )
                self.outputs["data_bucket_name"] = self.data.bucket
                self.done()


        class Stack(StackFramework):
            def __init__(self, context: StackContext) -> None:
                super().__init__(context)
                self.bucket_unit = BucketUnit(self)
        ```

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
        """
        Options for a child resource: parented to this component, which also passes on
        the stack's AWS provider. Keywords are `pulumi.ResourceOptions` fields and win
        over the defaults, e.g. `Bucket("x", opts=self.opts(protect=True))`.

        Common keywords:
        ----------
            protect (bool):
                Refuse to delete the resource until it is unprotected; use for data stores
            depends_on (list[pulumi.Resource]):
                Create after these resources, when no input already links them
            ignore_changes (list[str]):
                Input properties whose drift is ignored, e.g. `["tags"]`
            replace_on_changes (list[str]):
                Input properties whose change forces a replacement
            delete_before_replace (bool):
                On replacement, delete the old resource first; for fixed-name resources
            retain_on_delete (bool):
                On removal from the code, forget the resource but keep it in AWS
            import_ (str):
                Adopt an existing AWS resource by its id instead of creating it
            aliases (list[pulumi.Alias | str]):
                Previous names or parents, so a rename or move is not a replacement
            custom_timeouts (pulumi.CustomTimeouts):
                Override create/update/delete timeouts, e.g. `CustomTimeouts(create="30m")`
            additional_secret_outputs (list[str]):
                Output properties to treat as secret
            parent (pulumi.Resource):
                Replaces this component as the parent
            provider (pulumi.ProviderResource):
                Replaces the stack's provider, e.g. to target another region

        """
        return ResourceOptions.merge(
            ResourceOptions(parent=self),
            ResourceOptions(**kwargs),
        )

    def done(self) -> None:
        """
        Finish the component; call it last in `__init__`, after `outputs` is filled.
        Registers `outputs` with Pulumi and merges them into the stack's outputs.
        Raises `StackOutputError` when a key is already in the stack's outputs.

        """
        for key in self.outputs:
            if key in self.stack.outputs:
                raise StackOutputError(f"Duplicate key {key} found in stack outputs")
        self.register_outputs(dict(self.outputs))
        self.stack.outputs.update(self.outputs)

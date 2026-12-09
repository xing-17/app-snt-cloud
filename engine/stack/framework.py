from __future__ import annotations

from typing import Any

import pulumi
import pulumi_aws as aws

from .context import StackContext
from .outputs import StackOutputs
from .upstream import StackUpstream


class StackFramework:
    """
    Base of a module's concrete stack: holds the context, the AWS provider and the outputs.

    Args:
    ----------
        context (StackContext):
            The stack context

    Methods:
    ----------
        opts (pulumi.ResourceOptions):
            e.g. `self.opts(protect=True)`; the stack's provider, your keywords win
        upstream (StackUpstream):
            e.g. `self.upstream("network")`; one reference per declared upstream module
        export (None):
            e.g. `self.export()`; exports `outputs`

    """

    def __init__(
        self,
        context: StackContext,
    ) -> None:
        self.context: StackContext = context
        self.name: str = context.stackname
        self.outputs: StackOutputs = StackOutputs()
        self._upstreams: dict[str, StackUpstream] = {}
        self.provider = aws.Provider(
            "aws",
            region=context.region,
            allowed_account_ids=[context.account_id],
        )

    def opts(
        self,
        **kwargs: Any,
    ) -> pulumi.ResourceOptions:
        return pulumi.ResourceOptions.merge(
            pulumi.ResourceOptions(provider=self.provider),
            pulumi.ResourceOptions(**kwargs),
        )

    def upstream(
        self,
        module: str,
    ) -> StackUpstream:
        # One reference per upstream module, created on first use
        if module not in self._upstreams:
            _coord = self.context.upstream_stackcoord(module)
            self._upstreams[module] = StackUpstream(
                module=module,
                stackname=_coord.qualified_stackname,
            )
        return self._upstreams[module]

    def export(self) -> None:
        self.outputs.export()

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

    Attributes:
    ----------
        context (StackContext):
            Read-only configuration of this stack: `get_resources`, `region` ...
        name (str):
            Stack name, `context.stackname`
        outputs (StackOutputs):
            Validated outputs of the stack; `StackProgram` exports them after construction
        provider (aws.Provider):
            AWS provider pinned to the account and region of the context. It carries the
            stack-level tags (`context.get_tags()`) as `default_tags`, so resources must not
            repeat them; pass `self.opts()` to use it. A resource only sets tags about
            itself: `resource_name` (its AWS name) and `resource_key` (its key in the
            settings); `Name` (shown in the AWS console) only where a module needs it, e.g. vpc. A resource created with another provider (e.g. another
            region) needs `default_tags` on that provider too.

    Methods:
    ----------
        opts (pulumi.ResourceOptions):
            e.g. `self.opts(protect=True)`; the stack's provider, your keywords win
        upstream (StackUpstream):
            e.g. `self.upstream("network")`; one reference per declared upstream module
        export (None):
            e.g. `self.export()`; exports `outputs`

    Example:
    ----------
        ```python
        # module.py: the one concrete stack of a module, imported as `<module name>.module`
        from pulumi_aws.sqs import Queue

        from engine.stack import StackContext, StackFramework

        from .components.bucket.infra import BucketUnit


        class Stack(StackFramework):
            def __init__(self, context: StackContext) -> None:
                super().__init__(context)

                # A group of resources; it adds its own outputs to `self.outputs`
                self.bucket_unit = BucketUnit(self)

                # A single resource: pass `self.opts()` so it uses the stack's provider.
                # Output keys are `<resource name>/<attribute>`, e.g. `queue/jobs/url`
                self.queue = Queue("queue/jobs", opts=self.opts())
                self.outputs["queue/jobs/url"] = self.queue.url

                # Read an output of an upstream module (declared in `upstream_modules`)
                self.outputs["vpc/main/id"] = self.upstream("network").require("vpc/main/id")


        # __main__.py: `StackProgram` builds the stack and exports `outputs`
        from pathlib import Path

        from engine.stack import StackProgram

        StackProgram.from_module(Path(__file__).parent).run()
        ```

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
            default_tags=aws.ProviderDefaultTagsArgs(
                tags=context.get_tags(),
            ),
        )

    def opts(
        self,
        **kwargs: Any,
    ) -> pulumi.ResourceOptions:
        """
        Options for a resource created directly in the stack: carries the stack's AWS
        provider. Keywords are `pulumi.ResourceOptions` fields and win over the default,
        e.g. `Queue("q", opts=self.opts(protect=True))`.

        Resources inside a `StackComponent` should use the component's `opts()` instead,
        which is parented to it; see there for the common keywords.

        Common keywords:
        ----------
            protect (bool):
                Refuse to delete the resource until it is unprotected
            depends_on (list[pulumi.Resource]):
                Create after these resources, when no input already links them
            ignore_changes (list[str]):
                Input properties whose drift is ignored, e.g. `["tags"]`
            provider (pulumi.ProviderResource):
                Replaces the stack's provider, e.g. to target another region

        """
        return pulumi.ResourceOptions.merge(
            pulumi.ResourceOptions(provider=self.provider),
            pulumi.ResourceOptions(**kwargs),
        )

    def upstream(
        self,
        module: str,
    ) -> StackUpstream:
        """
        Reference to an upstream module's stack in the same account, e.g.
        `self.upstream("network").require("vpc/main/id")`.

        Raises NotFoundError if the module is not listed in this module's `upstream_modules`.

        """
        # One reference per upstream module, created on first use
        if module not in self._upstreams:
            _coord = self.context.upstream_stackcoord(module)
            self._upstreams[module] = StackUpstream(
                module=module,
                stackname=_coord.qualified_stackname,
            )
        return self._upstreams[module]

    def export(self) -> None:
        """
        Export every item of `outputs` as a Pulumi stack output.
        `StackProgram.run` calls it, so a module rarely needs to.

        """
        self.outputs.export()

from typing import Any

import pulumi
import pulumi_cloudflare

from engine.stack import StackContext, StackFramework
from engine.util.environ import IEnviron

from .components.cloudflare.infra import CloudflareUnit
from .components.code.release import ReleaseUnit
from .components.compute.infra import ComputeUnit
from .components.nodes.infra import NodesUnit
from .components.setting.model import FortressSetting


class Stack(StackFramework):
    def __init__(
        self,
        context: StackContext,
    ) -> None:
        super().__init__(context)

        # Read configuration using setting model
        raw: dict[str, Any] = context.get_resources("fortress")
        self.setting = FortressSetting.model_validate(raw)

        # Build setting model from context
        # No `self.opts()`: it adds the AWS provider, and a provider cannot have a provider.
        # The token is passed in because the provider plugin does not see this process's environment.
        if not IEnviron.require("CLOUDFLARE_API_TOKEN"):
            _msg: str = "CLOUDFLARE_API_TOKEN is required"
            raise ValueError(_msg)

        # Create Cloudflare provider and unit
        self._cloudflare_token: str = IEnviron.get("CLOUDFLARE_API_TOKEN")
        self.cloudflare_provider = pulumi_cloudflare.Provider(
            "cloudflare/provider",
            api_token=pulumi.Output.secret(self._cloudflare_token),
        )
        self.cloudflare = CloudflareUnit(
            stack=self,
            setting=self.setting,
            cfprovider=self.cloudflare_provider,
        )

        # Instances of the `host: ec2` nodes
        self.nodes = NodesUnit(
            stack=self,
            setting=self.setting,
        )

        # The settings of every node, rendered into components/code/instances;
        # with `code`, they go with the code and tunnel token to S3 and start on the `host: ec2` nodes
        self.release = ReleaseUnit(
            stack=self,
            setting=self.setting,
            cloudflare=self.cloudflare,
            instances=self.nodes.instances,
        )

        # Glue jobs that run the datasets of a source on a schedule, into the bucket of a node
        if self.setting.compute is not None:
            self.compute = ComputeUnit(
                stack=self,
                setting=self.setting,
                instances=self.nodes.instances,
                release=self.release,
            )

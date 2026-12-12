import pulumi
import pulumi_aws as aws
from pulumi_aws.lightsail import (
    Instance,
    InstancePublicPorts,
    InstancePublicPortsPortInfoArgs,
    StaticIp,
    StaticIpAttachment,
)

from engine.stack import StackComponent, StackFramework

from .instance.credential import CliffwayCredential
from .instance.instance import CliffwayInstance


class CliffwaysUnit(StackComponent):
    """
    Cliffway: a VPN that gets through the GFW.

    One Lightsail instance running Xray with VLESS + Reality, behind a static IP, with only
    its VPN port open (no SSH: everything is set up by the first-boot script). Lightsail has
    a flat monthly price with a data allowance, which is the cheapest way to run it on AWS.
    The credential is derived from a random seed that Pulumi generates once and keeps in the
    stack state, so it stays the same on later runs and differs per instance.

    """

    def __init__(
        self,
        stack: StackFramework,
        name: str = "cliffways",
    ) -> None:
        super().__init__(stack, name)
        self.cliffway_confs: list[dict] = self.context.get_resources(["vpn", "cliffways"])
        self.instances: dict[str, dict[str, pulumi.Resource]] = {}
        active_models: list[CliffwayInstance] = []

        for _cliffway_conf in self.cliffway_confs:
            # Read cliffway instance configuration as pydantic model
            cliffway_model = CliffwayInstance.from_dict(_cliffway_conf)
            instance_name: str = cliffway_model.name

            # Skip non-active instances
            if not cliffway_model.activate:
                pulumi.log.info(f"Skipping inactive cliffway: {instance_name}")
                continue

            pulumi.log.info(f"Building active cliffway: {instance_name}")
            active_models.append(cliffway_model)
            credential: CliffwayCredential = cliffway_model.credential
            tags: dict = self.context.get_tags(
                {
                    "instance_name": instance_name,
                    "instance_kind": "cliffway",
                    "instance_server": cliffway_model.reality_server,
                    "instance_user": cliffway_model.user,
                },
            )

            # The VPN is placed by its own `region`
            # near the people who use it
            # not necessarily in the region of the account
            provider = aws.Provider(
                f"{instance_name}/provider",
                region=cliffway_model.region,
                allowed_account_ids=[
                    self.context.account_id,
                ],
                opts=self.opts(),
            )
            instance = Instance(
                f"{instance_name}/instance",
                name=instance_name,
                availability_zone=cliffway_model.availability_zone,
                blueprint_id=cliffway_model.blueprint_id,
                bundle_id=cliffway_model.bundle_id,
                # user_data embeds the Reality private key
                user_data=pulumi.Output.secret(cliffway_model.user_data),
                tags=tags,
                # The name is fixed, a replacement
                # has to delete the old instance first
                opts=self.opts(
                    provider=provider,
                    delete_before_replace=True,
                ),
            )
            instance_static_ip = StaticIp(
                f"{instance_name}/ip",
                name=cliffway_model.static_ip_name,
                opts=self.opts(provider=provider),
            )
            instance_ip_attachment = StaticIpAttachment(
                f"{instance_name}/ip-attachment",
                static_ip_name=instance_static_ip.name,
                instance_name=instance.name,
                opts=self.opts(provider=provider),
            )
            instance_public_ports = InstancePublicPorts(
                f"{instance_name}/ports",
                instance_name=instance.name,
                port_infos=[
                    InstancePublicPortsPortInfoArgs(
                        protocol="tcp",
                        from_port=_port,
                        to_port=_port,
                        cidrs=["0.0.0.0/0"],
                        ipv6_cidrs=["::/0"],
                    )
                    for _port in cliffway_model.open_ports
                ],
                opts=self.opts(provider=provider),
            )
            self.instances[instance_name] = {
                "instance": instance,
                "static_ip": instance_static_ip,
                "ip_attachment": instance_ip_attachment,
                "public_ports": instance_public_ports,
            }

            self.outputs[f"{instance_name}/instance"] = instance_name
            self.outputs[f"{instance_name}/ip"] = instance_static_ip.ip_address
            self.outputs[f"{instance_name}/port"] = cliffway_model.port
            self.outputs[f"{instance_name}/sni"] = cliffway_model.reality_server
            self.outputs[f"{instance_name}/flow"] = "xtls-rprx-vision"
            self.outputs[f"{instance_name}/fingerprint"] = "chrome"
            # uuid, public key and short id are what grant access
            self.outputs[f"{instance_name}/uuid"] = pulumi.Output.secret(credential.uuid)
            self.outputs[f"{instance_name}/public_key"] = pulumi.Output.secret(
                credential.public_key
            )
            self.outputs[f"{instance_name}/short_id"] = pulumi.Output.secret(credential.short_id)
            self.outputs[f"{instance_name}/link"] = pulumi.Output.secret(
                instance_static_ip.ip_address.apply(cliffway_model.get_link),
            )
            pulumi.log.info(f"Cliffway instance {instance_name} OK")

        self.done()

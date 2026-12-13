from typing import Any

import pulumi
from pulumi_aws.ec2 import (
    DefaultSecurityGroup,
    InternetGateway,
    Route,
    RouteTable,
    RouteTableAssociation,
    Subnet,
    Vpc,
)

from engine.stack import StackComponent, StackFramework


class MainVpcUnit(StackComponent):
    """
    The VPC, its subnets and routing; no NAT gateway, so private subnets have no internet.

    Public subnets route 0.0.0.0/0 to an internet gateway; private subnets only have the
    local route. DNS support and hostnames are on, the default security group allows nothing.
    """

    def __init__(
        self,
        stack: StackFramework,
        name: str = "main",
    ) -> None:
        super().__init__(stack, name)
        self.vpc_key: str = "main"
        self.conf: dict[str, Any] = self.context.get_resources(["vpc", self.vpc_key])
        self.vpc_region: str = self.context.region
        self.vpc_name: str = self.conf["name"]
        self.vpc_cidr: str = self.conf["cidr"]

        # Every resource is tagged `Name` (shown in the console), `resource_name` (its AWS name)
        # and `resource_key` (its key in the settings, or its role when it has none)
        # Pulumi resource name and output prefix are the same: vpc/<vpc>/<kind>[/<key>]
        _vpc: str = f"vpc/{self.vpc_key}"
        self.vpc = Vpc(
            _vpc,
            cidr_block=self.vpc_cidr,
            enable_dns_support=True,
            enable_dns_hostnames=True,
            tags={
                "Name": self.vpc_name,
                "resource_name": self.vpc_name,
                "resource_key": self.vpc_key,
                "is_default": "true",
            },
            opts=self.opts(),
        )
        self.outputs[f"{_vpc}/id"] = self.vpc.id
        self.outputs[f"{_vpc}/arn"] = self.vpc.arn
        self.outputs[f"{_vpc}/cidr"] = self.vpc.cidr_block
        self.outputs[f"{_vpc}/region"] = self.vpc_region
        pulumi.log.info(f"VPC '{self.vpc_name}' OK")

        # Empty rules, so nothing uses the allow-all default by accident
        _sg: str = f"{_vpc}/sg/default"
        self.default_sg_name: str = f"{self.vpc_name}-default-sg"
        self.default_sg = DefaultSecurityGroup(
            _sg,
            vpc_id=self.vpc.id,
            tags={
                "Name": self.default_sg_name,
                "resource_name": self.default_sg_name,
                "resource_key": "default",
                "is_default": "true",
            },
            opts=self.opts(),
        )
        self.outputs[f"{_sg}/id"] = self.default_sg.id
        self.outputs[f"{_sg}/arn"] = self.default_sg.arn
        pulumi.log.info(f"Default SG '{self.default_sg_name}' OK")

        _igw: str = f"{_vpc}/igw"
        self.internet_gateway_name: str = f"{self.vpc_name}-igw"
        self.internet_gateway = InternetGateway(
            _igw,
            vpc_id=self.vpc.id,
            tags={
                "Name": self.internet_gateway_name,
                "resource_name": self.internet_gateway_name,
                "resource_key": self.vpc_key,
            },
            opts=self.opts(),
        )
        self.outputs[f"{_igw}/id"] = self.internet_gateway.id
        self.outputs[f"{_igw}/arn"] = self.internet_gateway.arn
        pulumi.log.info(f"IGW '{self.internet_gateway_name}' OK")

        _rt_public: str = f"{_vpc}/rt/public"
        self.public_route_table_name: str = f"{self.vpc_name}-rt-public"
        self.public_route_table = RouteTable(
            _rt_public,
            vpc_id=self.vpc.id,
            tags={
                "Name": self.public_route_table_name,
                "resource_name": self.public_route_table_name,
                "resource_key": "public",
            },
            opts=self.opts(),
        )
        self.public_default_route = Route(
            f"{_rt_public}/route/internet",
            route_table_id=self.public_route_table.id,
            destination_cidr_block="0.0.0.0/0",
            gateway_id=self.internet_gateway.id,
            opts=self.opts(),
        )
        self.outputs[f"{_rt_public}/id"] = self.public_route_table.id
        self.outputs[f"{_rt_public}/arn"] = self.public_route_table.arn
        pulumi.log.info(f"Public route table '{self.public_route_table_name}' OK")

        _rt_private: str = f"{_vpc}/rt/private"
        self.private_route_table_name: str = f"{self.vpc_name}-rt-private"
        self.private_route_table = RouteTable(
            _rt_private,
            vpc_id=self.vpc.id,
            tags={
                "Name": self.private_route_table_name,
                "resource_name": self.private_route_table_name,
                "resource_key": "private",
            },
            opts=self.opts(),
        )
        self.outputs[f"{_rt_private}/id"] = self.private_route_table.id
        self.outputs[f"{_rt_private}/arn"] = self.private_route_table.arn
        pulumi.log.info(f"Private route table '{self.private_route_table_name}' OK")

        self.subnet_conf: dict[str, dict] = self.conf.get("subnets", {})
        self.subnets: dict[str, Subnet] = {}
        for _subnet_key, _subnet_conf in self.subnet_conf.items():
            _subnet: str = f"{_vpc}/subnet/{_subnet_key}"
            _subnet_name: str = _subnet_conf["name"]
            _subnet_az: str = _subnet_conf["availability_zone"]
            _subnet_public: bool = _subnet_conf.get("public", False)
            _route_table: RouteTable = (
                self.public_route_table if _subnet_public else self.private_route_table
            )
            _subnet_type: str = "public" if _subnet_public else "private"

            subnet = Subnet(
                _subnet,
                vpc_id=self.vpc.id,
                cidr_block=_subnet_conf["cidr"],
                availability_zone=_subnet_az,
                map_public_ip_on_launch=_subnet_public,
                tags={
                    "Name": _subnet_name,
                    "resource_name": _subnet_name,
                    "resource_key": _subnet_key,
                },
                opts=self.opts(),
            )
            RouteTableAssociation(
                f"{_subnet}/rt",
                subnet_id=subnet.id,
                route_table_id=_route_table.id,
                opts=self.opts(),
            )
            self.subnets[_subnet_key] = subnet
            self.outputs[f"{_subnet}/id"] = subnet.id
            self.outputs[f"{_subnet}/arn"] = subnet.arn
            self.outputs[f"{_subnet}/name"] = _subnet_name
            self.outputs[f"{_subnet}/cidr"] = _subnet_conf["cidr"]
            self.outputs[f"{_subnet}/availability_zone"] = _subnet_az
            pulumi.log.info(f"Subnet '{_subnet_name}' OK [{_subnet_az}, {_subnet_type}]")

        self.done()

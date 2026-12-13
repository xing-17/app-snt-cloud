import pytest
from pydantic import ValidationError
from vpc.components.main.vpc import VpcSettings
from vpc.module import Stack

from engine.stack.testing import StackTestCase

_VPC = "aws:ec2/vpc:Vpc"
_SUBNET = "aws:ec2/subnet:Subnet"
_IGW = "aws:ec2/internetGateway:InternetGateway"
_ROUTE = "aws:ec2/route:Route"
_ASSOC = "aws:ec2/routeTableAssociation:RouteTableAssociation"


def _subnet(name: str, cidr: str, zone: str, public: bool = False) -> dict:
    return {"name": name, "cidr": cidr, "availability_zone": zone, "public": public}


_SUBNETS = [
    _subnet("snt-prod-subnet-public-1", "10.0.0.0/24", "ap-southeast-2a", True),
    _subnet("snt-prod-subnet-public-2", "10.0.1.0/24", "ap-southeast-2b", True),
    _subnet("snt-prod-subnet-private-1", "10.0.10.0/24", "ap-southeast-2a"),
    _subnet("snt-prod-subnet-private-2", "10.0.11.0/24", "ap-southeast-2b"),
]


class TestVpcStack(StackTestCase):
    platform = "snt"
    account = "prod"
    module = "vpc"
    resources = {
        "vpc": {
            "main": {"name": "snt-prod-vpc-main", "cidr": "10.0.0.0/16", "subnets": _SUBNETS},
        },
    }
    tags = {"platform_code": "snt", "account_code": "prod"}

    def test_vpc_inputs(self):
        self.build(Stack)
        _inputs = self.resource("vpc/main", _VPC).inputs
        assert _inputs["cidrBlock"] == "10.0.0.0/16"
        assert _inputs["enableDnsSupport"] is True
        assert _inputs["enableDnsHostnames"] is True
        assert _inputs["tags"]["Name"] == "snt-prod-vpc-main"

    def test_creates_four_subnets_across_two_zones(self):
        self.build(Stack)
        _subnets = self.resources_of(_SUBNET)
        assert sorted(_r.inputs["tags"]["Name"] for _r in _subnets) == sorted(
            _s["name"] for _s in _SUBNETS
        )
        assert {_r.inputs["availabilityZone"] for _r in _subnets} == {
            "ap-southeast-2a",
            "ap-southeast-2b",
        }

    def test_only_public_subnets_map_public_ips(self):
        self.build(Stack)
        for _r in self.resources_of(_SUBNET):
            assert _r.inputs["mapPublicIpOnLaunch"] is ("public" in _r.inputs["tags"]["Name"])

    def test_only_public_route_goes_to_internet_gateway(self):
        self.build(Stack)
        assert len(self.resources_of(_IGW)) == 1
        _routes = self.resources_of(_ROUTE)
        assert [_r.inputs["destinationCidrBlock"] for _r in _routes] == ["0.0.0.0/0"]

    def test_every_subnet_is_associated(self):
        self.build(Stack)
        assert len(self.resources_of(_ASSOC)) == 4

    def test_exports_ids(self):
        _stack = self.build(Stack)
        assert set(_stack.outputs) == {
            "vpc/main/id",
            "vpc/main/cidr",
            "vpc/main/public_subnet_ids",
            "vpc/main/private_subnet_ids",
        }
        assert len(self.resolve(_stack.outputs["vpc/main/public_subnet_ids"])) == 2
        assert len(self.resolve(_stack.outputs["vpc/main/private_subnet_ids"])) == 2


class TestVpcSettings:
    def _settings(self, subnets: list[dict]) -> dict:
        return {"name": "v", "cidr": "10.0.0.0/16", "subnets": subnets}

    def test_rejects_subnet_outside_vpc(self):
        with pytest.raises(ValidationError, match="outside the VPC"):
            VpcSettings.from_dict(
                self._settings([_subnet("a", "192.168.0.0/24", "ap-southeast-2a")])
            )

    def test_rejects_overlapping_subnets(self):
        with pytest.raises(ValidationError, match="overlaps"):
            VpcSettings.from_dict(
                self._settings(
                    [
                        _subnet("a", "10.0.0.0/24", "ap-southeast-2a"),
                        _subnet("b", "10.0.0.128/25", "ap-southeast-2b"),
                    ]
                )
            )

    def test_rejects_duplicate_names(self):
        with pytest.raises(ValidationError, match="unique"):
            VpcSettings.from_dict(
                self._settings(
                    [
                        _subnet("a", "10.0.0.0/24", "ap-southeast-2a"),
                        _subnet("a", "10.0.1.0/24", "ap-southeast-2b"),
                    ]
                )
            )

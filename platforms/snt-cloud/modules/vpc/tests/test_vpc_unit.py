from vpc.module import Stack

from engine.stack.testing import StackTestCase

_VPC = "aws:ec2/vpc:Vpc"
_SG = "aws:ec2/defaultSecurityGroup:DefaultSecurityGroup"
_SUBNET = "aws:ec2/subnet:Subnet"
_IGW = "aws:ec2/internetGateway:InternetGateway"
_RT = "aws:ec2/routeTable:RouteTable"
_ROUTE = "aws:ec2/route:Route"
_ASSOC = "aws:ec2/routeTableAssociation:RouteTableAssociation"


def _subnet(name: str, cidr: str, zone: str, public: bool = False) -> dict:
    return {"name": name, "cidr": cidr, "availability_zone": zone, "public": public}


_SUBNETS = {
    "public/a": _subnet("snt-prod-subnet-public-1", "10.0.0.0/24", "ap-southeast-2a", True),
    "public/b": _subnet("snt-prod-subnet-public-2", "10.0.1.0/24", "ap-southeast-2b", True),
    "private/a": _subnet("snt-prod-subnet-private-1", "10.0.10.0/24", "ap-southeast-2a"),
    "private/b": _subnet("snt-prod-subnet-private-2", "10.0.11.0/24", "ap-southeast-2b"),
}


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
            _s["name"] for _s in _SUBNETS.values()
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

    def test_resources_carry_name_and_resource_tags(self):
        self.build(Stack)
        _types = (_VPC, _SG, _IGW, _RT, _SUBNET)
        for _r in (_r for _t in _types for _r in self.resources_of(_t)):
            _tags = _r.inputs["tags"]
            assert _tags["Name"] == _tags["resource_name"]
            assert _tags["resource_key"]
        _subnet = self.resource("vpc/main/subnet/public/a", _SUBNET).inputs["tags"]
        assert _subnet["resource_name"] == "snt-prod-subnet-public-1"
        assert _subnet["resource_key"] == "public/a"
        assert self.resource("vpc/main", _VPC).inputs["tags"]["resource_key"] == "main"

    def test_default_sg_and_route_tables(self):
        self.build(Stack)
        assert [_r.name for _r in self.resources_of(_SG)] == ["vpc/main/sg/default"]
        assert sorted(_r.name for _r in self.resources_of(_RT)) == [
            "vpc/main/rt/private",
            "vpc/main/rt/public",
        ]

    def test_output_keys_match_resource_names(self):
        _stack = self.build(Stack)
        _expected = {
            f"{_name}/{_attr}"
            for _name in (
                "vpc/main",
                "vpc/main/sg/default",
                "vpc/main/igw",
                "vpc/main/rt/public",
                "vpc/main/rt/private",
            )
            for _attr in ("id", "arn")
        }
        _expected |= {"vpc/main/cidr", "vpc/main/region"}
        for _key in _SUBNETS:
            _expected |= {
                f"vpc/main/subnet/{_key}/{_attr}"
                for _attr in ("id", "arn", "name", "cidr", "availability_zone")
            }
        assert set(_stack.outputs) == _expected

    def test_output_values(self):
        _stack = self.build(Stack)
        assert self.resolve(_stack.outputs["vpc/main/cidr"]) == "10.0.0.0/16"
        assert self.resolve(_stack.outputs["vpc/main/subnet/public/a/cidr"]) == "10.0.0.0/24"
        assert (
            self.resolve(_stack.outputs["vpc/main/subnet/private/b/availability_zone"])
            == "ap-southeast-2b"
        )

    def test_output_prefix_is_a_resource_name(self):
        _stack = self.build(Stack)
        _types = (_VPC, _SG, _IGW, _RT, _SUBNET)
        _names = {_r.name for _t in _types for _r in self.resources_of(_t)}
        for _key in _stack.outputs:
            assert _key.rsplit("/", 1)[0] in _names

import copy
import json
from typing import Any

import pytest
from fortress.module import Stack

from engine.stack.testing import StackTestCase

_ROLE = "aws:iam/role:Role"
_ATTACH = "aws:iam/rolePolicyAttachment:RolePolicyAttachment"
_PROFILE = "aws:iam/instanceProfile:InstanceProfile"
_SG = "aws:ec2/securityGroup:SecurityGroup"
_KEY = "aws:ec2/keyPair:KeyPair"
_INSTANCE = "aws:ec2/instance:Instance"
_EIP = "aws:ec2/eip:Eip"

_ACCOUNT = "a" * 32
_ZONE = "b" * 32
_PUBLIC_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAItest node"
_UPSTREAM = "organization/vpc/snt-prod-vpc-stack"
_BUCKET = "aws:s3/bucket:Bucket"
_POLICY = "aws:iam/rolePolicy:RolePolicy"
_PREFIX = "snt-prod-fortress"


def _local(name: str, mcp: int) -> dict[str, Any]:
    return {
        "host": "local",
        "tunnel": f"{name}-tunnel",
        "mcp": {"host": f"{name}-mcp", "port": mcp},
    }


def _ec2(name: str, mcp: int, **instance: Any) -> dict[str, Any]:
    _instance: dict[str, Any] = {
        "vpc_key": "main",
        "subnet_key": "public-a",
        "instance_type": "t3.small",
        "volume_size": 30,
        "ami_parameter": "/aws/service/ami/test",
        "env_parameter": "/fortress/test/env",
        **instance,
    }
    return {**_local(name, mcp), "host": "ec2", "instance": _instance}


_RESOURCES = {
    "fortress": {
        "cloudflare": {
            "account_id": _ACCOUNT,
            "zone_id": _ZONE,
            "zone": "example.com",
            "team_domain": "team.cloudflareaccess.com",
            "users": {"a": "a@example.com"},
            "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
        },
        "nodes": {
            "snt": _ec2("snt", 8801, ssh_public_key=_PUBLIC_KEY),
            "bare": _ec2("bare", 8811, volume_size=50, instance_type="t3.micro"),
            "home": _local("home", 8821),
        },
    },
}


@pytest.fixture(autouse=True)
def _token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")


class _NodesCase(StackTestCase):
    module = "fortress"
    resources = _RESOURCES
    upstream_modules = ("vpc", "storage")
    stack_references = {
        _UPSTREAM: {
            "vpc/main/id": "vpc-1",
            "vpc/main/subnet/public-a/id": "subnet-1",
        },
    }


class TestNodesUnit(_NodesCase):
    def test_instance_only_for_ec2_nodes(self):
        _stack = self.build(Stack)
        assert sorted(_stack.nodes.instances) == ["bare", "snt"]
        assert len(self.resources_of(_INSTANCE)) == 2

    def test_all_local_nodes_create_nothing(self):
        _res = copy.deepcopy(_RESOURCES)
        _res["fortress"]["nodes"] = {"home": _local("home", 8821)}
        _stack = self.build(Stack, context=self.make_context(resources=_res))
        assert _stack.nodes.instances == {}
        assert self.resources_of(_INSTANCE) == []
        assert self.resources_of(_EIP) == []

    def test_each_ec2_node_gets_the_full_resource_set(self):
        self.build(Stack)
        for _type in (_ROLE, _ATTACH, _PROFILE, _SG, _INSTANCE, _EIP):
            assert sorted(_r.name.split("/")[1] for _r in self.resources_of(_type)) == [
                "bare",
                "snt",
            ]


class TestNodeInstanceUnit(_NodesCase):
    def test_names_follow_coordinate(self):
        _stack = self.build(Stack)
        _node = _stack.nodes.instances["snt"]
        assert _node.node_name == f"{_PREFIX}-snt"
        assert _node.node_role_name == f"{_PREFIX}-snt-role"
        assert _node.node_profile_name == f"{_PREFIX}-snt-profile"
        assert _node.node_sg_name == f"{_PREFIX}-snt-sg"
        assert _node.eip_name == f"{_PREFIX}-snt-ip"

    def test_role_is_assumable_by_ec2(self):
        self.build(Stack)
        _inputs = self.resource("node/snt/role", _ROLE).inputs
        _policy = json.loads(_inputs["assumeRolePolicy"])
        assert _inputs["name"] == f"{_PREFIX}-snt-role"
        assert _policy["Statement"][0]["Principal"] == {"Service": "ec2.amazonaws.com"}
        assert _policy["Statement"][0]["Action"] == "sts:AssumeRole"

    def test_role_has_ssm_core_policy(self):
        self.build(Stack)
        _inputs = self.resource("node/snt/role/ssm", _ATTACH).inputs
        assert _inputs["policyArn"] == "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
        assert _inputs["role"] == f"{_PREFIX}-snt-role"

    def test_profile_wraps_role(self):
        self.build(Stack)
        _inputs = self.resource("node/snt/profile", _PROFILE).inputs
        assert _inputs["name"] == f"{_PREFIX}-snt-profile"

    def test_security_group_is_closed_inbound_open_outbound(self):
        self.build(Stack)
        _inputs = self.resource("node/snt/sg", _SG).inputs
        assert _inputs["vpcId"] == "vpc-1"
        assert _inputs["ingress"] == []
        _egress = _inputs["egress"]
        assert len(_egress) == 1
        assert _egress[0]["protocol"] == "-1"
        assert _egress[0]["cidrBlocks"] == ["0.0.0.0/0"]
        assert _egress[0]["ipv6CidrBlocks"] == ["::/0"]

    def test_key_pair_only_with_public_key(self):
        self.build(Stack)
        _keys = self.resources_of(_KEY)
        assert [_r.name for _r in _keys] == ["node/snt/key"]
        assert _keys[0].inputs["publicKey"] == _PUBLIC_KEY
        assert _keys[0].inputs["keyName"] == f"{_PREFIX}-snt-key"

    def test_instance_settings(self):
        self.build(Stack)
        _inputs = self.resource("node/snt", _INSTANCE).inputs
        assert _inputs["instanceType"] == "t3.small"
        assert _inputs["subnetId"] == "subnet-1"
        assert _inputs["disableApiTermination"] is True
        assert _inputs["keyName"] == f"{_PREFIX}-snt-key"
        assert _inputs["tags"]["Name"] == f"{_PREFIX}-snt"
        assert _inputs["tags"]["resource_key"] == "snt"

    def test_instance_per_node_setting(self):
        self.build(Stack)
        _inputs = self.resource("node/bare", _INSTANCE).inputs
        assert _inputs["instanceType"] == "t3.micro"
        assert _inputs["rootBlockDevice"]["volumeSize"] == 50
        assert _inputs.get("keyName") is None

    def test_imdsv2_only(self):
        self.build(Stack)
        _meta = self.resource("node/snt", _INSTANCE).inputs["metadataOptions"]
        assert _meta["httpEndpoint"] == "enabled"
        assert _meta["httpTokens"] == "required"
        assert _meta["httpPutResponseHopLimit"] == 2

    def test_root_volume_is_encrypted_gp3(self):
        self.build(Stack)
        _root = self.resource("node/snt", _INSTANCE).inputs["rootBlockDevice"]
        assert _root["volumeType"] == "gp3"
        assert _root["volumeSize"] == 30
        assert _root["encrypted"] is True
        assert _root["deleteOnTermination"] is True

    def test_eip_is_attached_to_instance(self):
        self.build(Stack)
        _inputs = self.resource("node/snt/eip", _EIP).inputs
        assert _inputs["domain"] == "vpc"
        assert _inputs["instance"] == "node/snt_id"

    def test_outputs(self):
        _stack = self.build(Stack)
        _out = _stack.outputs
        assert self.resolve(_out["node/snt/id"]) == "node/snt_id"
        assert self.resolve(_out["node/snt/name"]) == f"{_PREFIX}-snt"
        assert self.resolve(_out["node/snt/instance_type"]) == "t3.small"
        assert self.resolve(_out["node/snt/key_name"]) == f"{_PREFIX}-snt-key"
        assert self.resolve(_out["node/snt/eip/id"]) == "node/snt/eip_id"
        for _name in ("role/arn", "profile/arn", "sg/id", "sg/arn"):
            assert f"node/snt/{_name}" in _out
        assert "node/bare/key_name" not in _out


class TestInstanceSettingValidation(_NodesCase):
    def _build_with(self, **instance: Any) -> None:
        _res = copy.deepcopy(_RESOURCES)
        _res["fortress"]["nodes"]["snt"]["instance"].update(instance)
        self.build(Stack, context=self.make_context(resources=_res))

    @pytest.mark.parametrize("volume_size", [0, -1])
    def test_non_positive_volume_fails(self, volume_size: int):
        with pytest.raises(ValueError, match="volume_size"):
            self._build_with(volume_size=volume_size)

    @pytest.mark.parametrize("key", ["AAAA", "ssh-dss AAAA", "ssh-ed25519"])
    def test_bad_ssh_public_key_fails(self, key: str):
        with pytest.raises(ValueError, match="ssh_public_key"):
            self._build_with(ssh_public_key=key)


class TestNodeData(_NodesCase):
    def test_each_ec2_node_gets_its_own_protected_bucket(self):
        _stack = self.build(Stack)
        assert sorted(_r.name for _r in self.resources_of(_BUCKET)) == [
            "node/bare/bucket",
            "node/snt/bucket",
        ]
        _node = _stack.nodes.instances["snt"]
        assert _node.bucket_name == "snt-cloud-prod-fortress-snt"
        assert self.resource("node/snt/bucket", _BUCKET).inputs["bucket"] == _node.bucket_name
        assert _node.bucket._protect is True

    def test_bucket_outputs(self):
        _out = self.build(Stack).outputs
        assert self.resolve(_out["node/snt/bucket/name"]) == "snt-cloud-prod-fortress-snt"
        assert "node/snt/bucket/arn" in _out

    def test_policy_is_unrestricted_in_the_bucket(self):
        self.build(Stack)
        assert sorted(_r.name for _r in self.resources_of(_POLICY)) == [
            "node/bare/role/data",
            "node/snt/role/data",
        ]
        _inputs = self.resource("node/snt/role/data", _POLICY).inputs
        assert _inputs["role"] == f"{_PREFIX}-snt-role"
        _statements = json.loads(_inputs["policy"])["Statement"]
        _arn = "arn:aws:s3:::snt-cloud-prod-fortress-snt"
        assert _statements[0] == {
            "Effect": "Allow",
            "Action": "s3:*",
            "Resource": f"{_arn}/*",
        }
        assert _statements[1]["Resource"] == _arn
        assert "Condition" not in _statements[1]

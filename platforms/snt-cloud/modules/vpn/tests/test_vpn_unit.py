import json

import pytest
from vpn.module import Stack

from engine.stack.testing import StackTestCase

_PROVIDER_TYPE = "pulumi:providers:aws"
_INSTANCE_TYPE = "aws:lightsail/instance:Instance"
_STATIC_IP_TYPE = "aws:lightsail/staticIp:StaticIp"
_ATTACHMENT_TYPE = "aws:lightsail/staticIpAttachment:StaticIpAttachment"
_PORTS_TYPE = "aws:lightsail/instancePublicPorts:InstancePublicPorts"


def _cliffway(name: str, **overrides) -> dict:
    return {
        "name": name,
        "region": "ap-southeast-1",
        "availability_zone": "ap-southeast-1a",
        **overrides,
    }


class TestVpnStack(StackTestCase):
    platform = "snt"
    account = "prod"
    module = "vpn"
    resources = {
        "vpn": {
            "cliffway": {
                "sg": _cliffway("vpn-sg", ssh=True),
                "off": _cliffway("vpn-off", activate=False),
            },
        },
    }
    tags = {"platform_code": "snt", "account_code": "prod"}

    @pytest.fixture(autouse=True)
    def _seed(self, monkeypatch):
        monkeypatch.setenv("CLIFFWAY_SEED", "test-seed")

    def test_builds_only_active_instances(self):
        _stack = self.build(Stack)
        assert [_r.name for _r in self.resources_of(_INSTANCE_TYPE)] == ["vpn-sg/instance"]
        assert list(_stack.cliffways_unit.instances) == ["vpn-sg"]

    def test_instance_is_placed_by_its_own_region(self):
        self.build(Stack)
        _provider = self.resource("vpn-sg/provider", _PROVIDER_TYPE)
        assert _provider.inputs["region"] == "ap-southeast-1"
        assert json.loads(_provider.inputs["allowedAccountIds"]) == ["123456789012"]
        # The regional provider repeats the stack-level tags
        assert json.loads(_provider.inputs["defaultTags"])["tags"] == {
            "platform_code": "snt",
            "account_code": "prod",
        }
        # The stack-wide provider keeps the account region
        assert self.resource("aws", _PROVIDER_TYPE).inputs["region"] == "ap-southeast-2"

    def test_instance_inputs_and_tags(self):
        self.build(Stack)
        _inputs = self.resource("vpn-sg/instance", _INSTANCE_TYPE).inputs
        assert _inputs["name"] == "vpn-sg"
        assert _inputs["availabilityZone"] == "ap-southeast-1a"
        assert _inputs["blueprintId"] == "ubuntu_24_04"
        assert _inputs["bundleId"] == "nano_3_0"
        assert _inputs["tags"] == {
            "resource_name": "vpn-sg",
            "resource_key": "sg",
        }

    def test_static_ip_is_attached(self):
        self.build(Stack)
        assert self.resource("vpn-sg/ip", _STATIC_IP_TYPE).inputs["name"] == "vpn-sg-ip"
        _attachment = self.resource("vpn-sg/ip-attachment", _ATTACHMENT_TYPE)
        assert _attachment.inputs["staticIpName"] == "vpn-sg-ip"
        assert _attachment.inputs["instanceName"] == "vpn-sg"

    def test_opens_vpn_port_and_ssh_when_enabled(self):
        self.build(Stack)
        _infos = self.resource("vpn-sg/ports", _PORTS_TYPE).inputs["portInfos"]
        assert [_i["fromPort"] for _i in _infos] == [443, 22]
        assert all(_i["fromPort"] == _i["toPort"] for _i in _infos)
        assert all(_i["protocol"] == "tcp" for _i in _infos)

    def test_exports_connection_outputs(self):
        _stack = self.build(Stack)
        _instance = {
            f"vpn-sg/instance/{_k}"
            for _k in (
                "id",
                "arn",
                "name",
                "port",
                "sni",
                "flow",
                "fingerprint",
                "uuid",
                "public_key",
                "short_id",
                "link",
            )
        }
        _ip = {f"vpn-sg/ip/{_k}" for _k in ("id", "arn", "address")}
        assert set(_stack.outputs) == _instance | _ip
        assert self.resolve(_stack.outputs["vpn-sg/instance/name"]) == "vpn-sg"
        assert self.resolve(_stack.outputs["vpn-sg/instance/port"]) == 443
        assert self.resolve(_stack.outputs["vpn-sg/instance/sni"]) == "www.microsoft.com"
        assert self.resolve(_stack.outputs["vpn-sg/instance/flow"]) == "xtls-rprx-vision"

    def test_credential_is_stable_across_builds(self):
        _first = self.resolve(self.build(Stack).outputs["vpn-sg/instance/uuid"])
        _second = self.resolve(self.build(Stack).outputs["vpn-sg/instance/uuid"])
        assert _first == _second


class TestVpnStackWithoutActiveInstance(StackTestCase):
    module = "vpn"
    resources = {"vpn": {"cliffway": {"off": _cliffway("vpn-off", activate=False)}}}

    def test_creates_no_instance_resources(self):
        _stack = self.build(Stack)
        assert self.resources_of(_INSTANCE_TYPE) == []
        assert dict(_stack.outputs) == {}

import copy
from typing import Any

import pulumi
import pytest
import yaml
from fortress.module import Stack

from engine.stack.testing import StackTestCase

_POLICY = "cloudflare:index/zeroTrustAccessPolicy:ZeroTrustAccessPolicy"
_APP = "cloudflare:index/zeroTrustAccessApplication:ZeroTrustAccessApplication"
_TUNNEL = "cloudflare:index/zeroTrustTunnelCloudflared:ZeroTrustTunnelCloudflared"
_ROUTES = "cloudflare:index/zeroTrustTunnelCloudflaredConfig:ZeroTrustTunnelCloudflaredConfig"
_DNS = "cloudflare:index/dnsRecord:DnsRecord"
_TOKEN_TYPE = "cloudflare:index/zeroTrustAccessServiceToken:ZeroTrustAccessServiceToken"  # noqa: S105

_ACCOUNT = "a" * 32
_ZONE = "b" * 32
_CALLBACK = "https://chatgpt.com/connector_platform_oauth_redirect"


def _node(name: str, mcp: int, web: int | None = None) -> dict[str, Any]:
    _n: dict[str, Any] = {
        "host": "local",
        "tunnel": f"{name}-tunnel",
        "mcp": {"host": f"{name}-mcp", "port": mcp},
    }
    if web is not None:
        _n["web"] = {"host": f"{name}-web", "port": web}
    return _n


_RESOURCES = {
    "fortress": {
        "cloudflare": {
            "account_id": _ACCOUNT,
            "zone_id": _ZONE,
            "zone": "example.com",
            "team_domain": "team.cloudflareaccess.com",
            "users": {"b": "b@example.com", "a": "a@example.com"},
            "redirect_uris": [_CALLBACK],
            "allow_any_on_localhost": True,
        },
        "nodes": {
            "one": _node("one", 8801, 8802),
            "two": _node("two", 8811),
        },
    },
}


@pytest.fixture(autouse=True)
def _token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")


def _is_secret(output: pulumi.Output[Any]) -> bool:
    _result: list[bool] = []

    @pulumi.runtime.test
    def _run() -> Any:
        async def _check() -> None:
            _result.append(await output.is_secret())

        return _check()

    _run()
    return _result[0]


class TestCloudflareUnit(StackTestCase):
    module = "fortress"
    resources = _RESOURCES

    def test_one_tunnel_per_node(self):
        self.build(Stack)
        _tunnels = self.resources_of(_TUNNEL)
        assert sorted(_r.name for _r in _tunnels) == [
            "cloudflare/tunnel/one",
            "cloudflare/tunnel/two",
        ]
        assert self.resource("cloudflare/tunnel/one", _TUNNEL).inputs["name"] == "one-tunnel"
        assert self.resource("cloudflare/tunnel/one", _TUNNEL).inputs["accountId"] == _ACCOUNT

    def test_tunnels_are_remotely_managed(self):
        self.build(Stack)
        for _r in self.resources_of(_TUNNEL):
            assert _r.inputs["configSrc"] == "cloudflare"

    def test_token_is_a_secret_per_node_and_not_exported(self):
        _stack = self.build(Stack)
        assert set(_stack.cloudflare.tokens) == {"one", "two"}
        for _token in _stack.cloudflare.tokens.values():
            assert _is_secret(_token)
        for _r in self.resources_of(_TUNNEL):
            assert "tunnelSecret" not in _r.inputs

    def test_routes_map_hostnames_to_local_ports_and_end_with_404(self):
        self.build(Stack)
        _ingresses = self.resource("cloudflare/tunnel/one/routes", _ROUTES).inputs["config"][
            "ingresses"
        ]
        assert [(_i.get("hostname"), _i["service"]) for _i in _ingresses] == [
            ("one-mcp.example.com", "http://127.0.0.1:8801"),
            ("one-web.example.com", "http://127.0.0.1:8802"),
            (None, "http_status:404"),
        ]

    def test_node_without_web_has_only_mcp_route(self):
        self.build(Stack)
        _ingresses = self.resource("cloudflare/tunnel/two/routes", _ROUTES).inputs["config"][
            "ingresses"
        ]
        assert [_i.get("hostname") for _i in _ingresses] == ["two-mcp.example.com", None]

    def test_dns_records_are_proxied_cnames_to_own_tunnel(self):
        self.build(Stack)
        _records = {_r.name: _r.inputs for _r in self.resources_of(_DNS)}
        assert sorted(_records) == [
            "cloudflare/tunnel/one/dns/mcp",
            "cloudflare/tunnel/one/dns/web",
            "cloudflare/tunnel/two/dns/mcp",
        ]
        for _name, _inputs in _records.items():
            _node_key = _name.split("/")[2]
            assert _inputs["type"] == "CNAME"
            assert _inputs["proxied"] is True
            assert _inputs["zoneId"] == _ZONE
            assert _inputs["content"] == f"cloudflare/tunnel/{_node_key}_id.cfargotunnel.com"
        assert _records["cloudflare/tunnel/one/dns/web"]["name"] == "one-web.example.com"

    def test_single_policy_allows_sorted_emails(self):
        self.build(Stack)
        _inputs = self.resource("cloudflare/access/fortress/private", _POLICY).inputs
        assert len(self.resources_of(_POLICY)) == 1
        assert _inputs["decision"] == "allow"
        assert [_i["email"]["email"] for _i in _inputs["includes"]] == [
            "a@example.com",
            "b@example.com",
        ]

    def test_one_application_per_endpoint(self):
        self.build(Stack)
        _apps = {_r.name: _r.inputs for _r in self.resources_of(_APP)}
        assert sorted(_apps) == [
            "cloudflare/access/fortress/one-mcp",
            "cloudflare/access/fortress/one-web",
            "cloudflare/access/fortress/two-mcp",
        ]
        _mcp = _apps["cloudflare/access/fortress/one-mcp"]
        assert _mcp["name"] == "one-tunnel-mcp"
        assert _mcp["domain"] == "one-mcp.example.com"
        assert _mcp["type"] == "self_hosted"
        assert [_p["id"] for _p in _mcp["policies"]] == ["cloudflare/access/fortress/private_id"]

    def test_oauth_only_on_mcp_applications(self):
        self.build(Stack)
        _mcp = self.resource("cloudflare/access/fortress/one-mcp", _APP).inputs
        _client = _mcp["oauthConfiguration"]["dynamicClientRegistration"]
        assert _mcp["oauthConfiguration"]["enabled"] is True
        assert _client["allowedUris"] == [_CALLBACK]
        assert _client["allowAnyOnLocalhost"] is True
        assert _client["allowAnyOnLoopback"] is False
        assert (
            self.resource("cloudflare/access/fortress/one-web", _APP).inputs.get(
                "oauthConfiguration"
            )
            is None
        )

    def test_hosts_and_outputs(self):
        _stack = self.build(Stack)
        assert _stack.cloudflare.hosts == {
            "one": {"mcp": "one-mcp.example.com", "web": "one-web.example.com"},
            "two": {"mcp": "two-mcp.example.com"},
        }
        assert (
            self.resolve(_stack.outputs["cloudflare/tunnel/one/id"]) == "cloudflare/tunnel/one_id"
        )
        assert (
            self.resolve(_stack.outputs["cloudflare/dns/two/mcp/hostname"]) == "two-mcp.example.com"
        )
        assert self.resolve(_stack.outputs["cloudflare/access/fortress/private/id"]) == (
            "cloudflare/access/fortress/private_id"
        )
        assert "cloudflare/access/fortress/one-web/aud" in _stack.outputs
        assert "cloudflare/access/fortress/two-web/aud" not in _stack.outputs


class TestNodeApi(StackTestCase):
    """A node with only an `api`: no mcp and web, reached by the hosts of the other nodes."""

    module = "fortress"

    def _stack(self):
        _res = copy.deepcopy(_RESOURCES)
        _res["fortress"]["nodes"]["far"] = {
            "host": "local",
            "tunnel": "far-tunnel",
            "api": {"host": "far-node"},
        }
        return self.build(Stack, context=self.make_context(resources=_res))

    def test_api_routes_to_the_node_port_behind_its_own_tunnel(self):
        _stack = self._stack()
        _ingresses = self.resource("cloudflare/tunnel/far/routes", _ROUTES).inputs["config"][
            "ingresses"
        ]
        assert [(_i.get("hostname"), _i["service"]) for _i in _ingresses] == [
            ("far-node.example.com", "http://127.0.0.1:8800"),
            (None, "http_status:404"),
        ]
        assert _stack.cloudflare.hosts["far"] == {"api": "far-node.example.com"}
        assert self.resource("cloudflare/tunnel/far/dns/api", _DNS).inputs["name"] == (
            "far-node.example.com"
        )

    def test_only_the_service_token_of_the_node_gets_in(self):
        self._stack()
        _token = self.resource("cloudflare/access/fortress/token/far", _TOKEN_TYPE).inputs
        assert _token["name"] == "fortress-far-api"
        assert _token["duration"] == "forever"
        _policy = self.resource("cloudflare/access/fortress/service-far", _POLICY).inputs
        assert _policy["decision"] == "non_identity"
        assert [_i["serviceToken"]["tokenId"] for _i in _policy["includes"]] == [
            "cloudflare/access/fortress/token/far_id"
        ]
        _app = self.resource("cloudflare/access/fortress/far-api", _APP).inputs
        assert [_p["id"] for _p in _app["policies"]] == [
            "cloudflare/access/fortress/service-far_id"
        ]
        assert _app.get("oauthConfiguration") is None
        # The other apps stay with the people policy
        _mcp = self.resource("cloudflare/access/fortress/one-mcp", _APP).inputs
        assert [_p["id"] for _p in _mcp["policies"]] == ["cloudflare/access/fortress/private_id"]

    def test_hosts_of_other_nodes_list_it_and_it_runs_no_host(self):
        _stack = self._stack()
        _one = yaml.safe_load(self.resolve(_stack.settings.files["one"]["services.yaml"]))
        _far = yaml.safe_load(self.resolve(_stack.settings.files["far"]["services.yaml"]))
        assert [_n["name"] for _n in _one["mcphost"]["nodes"]] == ["one", "far"]
        _peer = _one["mcphost"]["nodes"][1]
        assert _peer["endpoint"] == "https://far-node.example.com"
        assert _peer["secret"] == _far["node"]["secret"]
        assert set(_peer["headers"]) == {"CF-Access-Client-Id", "CF-Access-Client-Secret"}
        assert _one["webhost"]["nodes"] == _one["mcphost"]["nodes"]
        assert _one["node"]["secret"] != _far["node"]["secret"]
        assert _far["mcphost"] == {"enabled": False}
        assert _far["webhost"] == {"enabled": False}

    def test_secrets_are_exported_as_service_token_outputs(self):
        _stack = self._stack()
        assert "cloudflare/access/fortress/far/client-id" in _stack.outputs
        assert _is_secret(_stack.outputs["cloudflare/access/fortress/far/client-secret"])


class TestSettingValidation(StackTestCase):
    module = "fortress"

    def _build_with(self, mutate) -> None:
        _res = copy.deepcopy(_RESOURCES)
        mutate(_res["fortress"])
        self.build(Stack, context=self.make_context(resources=_res))

    def test_missing_token_fails(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("CLOUDFLARE_API_TOKEN")
        with pytest.raises(RuntimeError, match="CLOUDFLARE_API_TOKEN"):
            self.build(Stack, context=self.make_context(resources=_RESOURCES))

    def test_duplicate_host_across_nodes_fails(self):
        def _m(f):
            f["nodes"]["two"]["mcp"]["host"] = "one-mcp"

        with pytest.raises(ValueError, match="Duplicate host"):
            self._build_with(_m)

    def test_duplicate_tunnel_fails(self):
        def _m(f):
            f["nodes"]["two"]["tunnel"] = "one-tunnel"

        with pytest.raises(ValueError, match="Duplicate tunnel"):
            self._build_with(_m)

    def test_reserved_port_fails(self):
        def _m(f):
            f["nodes"]["two"]["mcp"]["port"] = 8800

        with pytest.raises(ValueError, match="8800"):
            self._build_with(_m)

    def test_mcp_and_web_must_differ(self):
        def _m(f):
            f["nodes"]["one"]["web"]["port"] = 8801

        with pytest.raises(ValueError, match="distinct"):
            self._build_with(_m)

    def test_ec2_node_needs_instance(self):
        def _m(f):
            f["nodes"]["two"]["host"] = "ec2"

        with pytest.raises(ValueError, match="instance"):
            self._build_with(_m)

    def test_wildcard_callback_is_rejected(self):
        def _m(f):
            f["cloudflare"]["redirect_uris"] = ["https://evil.com/*"]

        with pytest.raises(ValueError, match="HTTPS callback"):
            self._build_with(_m)

    def test_plain_http_callback_is_rejected(self):
        def _m(f):
            f["cloudflare"]["redirect_uris"] = ["http://chatgpt.com/cb"]

        with pytest.raises(ValueError, match="HTTPS callback"):
            self._build_with(_m)

    def test_wildcard_email_is_rejected(self):
        def _m(f):
            f["cloudflare"]["users"] = {"a": "*@example.com"}

        with pytest.raises(ValueError):
            self._build_with(_m)

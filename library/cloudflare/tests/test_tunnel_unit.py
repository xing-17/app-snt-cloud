from __future__ import annotations

from typing import Any

import pulumi

from library.cloudflare import CloudflareTunnel, TunnelOrigin

from .conftest import FakeResource


def _tunnel(**overrides: Any) -> CloudflareTunnel:
    _kwargs: dict[str, Any] = {
        "account_id": "acc",
        "tunnel_name": "t",
        "zone_id": "zone",
        "origins": {
            "web": TunnelOrigin("web.example.com", "http://127.0.0.1:8802"),
            "mcp": TunnelOrigin("mcp.example.com", "http://127.0.0.1:8801"),
        },
        "opts": pulumi.ResourceOptions(protect=True),
        **overrides,
    }
    return CloudflareTunnel("tunnel/main", **_kwargs)


class TestTunnel:
    def test_names_follow_the_prefix(self, fake_resources: list[FakeResource]):
        _tunnel()
        assert [_r.resource_name for _r in fake_resources] == [
            "tunnel/main",
            "tunnel/main/routes",
            "tunnel/main/dns/web",
            "tunnel/main/dns/mcp",
        ]

    def test_routes_are_sorted_and_end_with_404(self):
        _ingresses = _tunnel().routes.kwargs["config"].ingresses
        assert [(_i.hostname, _i.service) for _i in _ingresses] == [
            ("mcp.example.com", "http://127.0.0.1:8801"),
            ("web.example.com", "http://127.0.0.1:8802"),
            (None, "http_status:404"),
        ]

    def test_records_are_proxied_cnames_to_the_tunnel(self):
        _gateway: CloudflareTunnel = _tunnel()
        for _record in _gateway.records.values():
            assert _record.kwargs["type"] == "CNAME"
            assert _record.kwargs["proxied"] is True
            assert _record.kwargs["zone_id"] == "zone"
            assert _record.kwargs["content"] == "tunnel/main_id.cfargotunnel.com"
        assert _gateway.records["mcp"].kwargs["name"] == "mcp.example.com"

    def test_routes_wait_for_dependencies_and_records_wait_for_routes(self):
        _guard: FakeResource = FakeResource("guard")
        _gateway: CloudflareTunnel = _tunnel(depends_on=[_guard])
        assert _guard in _gateway.routes.kwargs["opts"].depends_on
        for _record in _gateway.records.values():
            assert _gateway.routes in _record.kwargs["opts"].depends_on

    def test_tunnel_itself_does_not_wait_for_dependencies(self):
        _gateway: CloudflareTunnel = _tunnel(depends_on=[FakeResource("guard")])
        assert not _gateway.tunnel.kwargs["opts"].depends_on

    def test_options_reach_every_resource(self, fake_resources: list[FakeResource]):
        _tunnel()
        assert all(_r.kwargs["opts"].protect for _r in fake_resources)

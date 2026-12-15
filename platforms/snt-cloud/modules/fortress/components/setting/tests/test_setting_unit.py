from typing import Any

import pytest
from fortress.components.setting.model import FortressSetting
from pydantic import ValidationError

_CLOUDFLARE: dict[str, Any] = {
    "account_id": "a" * 32,
    "zone_id": "b" * 32,
    "zone": "example.com",
    "emails": ["a@example.com"],
    "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
}


def _node(name: str, mcp: int, **extra: Any) -> dict[str, Any]:
    return {
        "host": "local",
        "tunnel": f"{name}-tunnel",
        "mcp": {"host": f"{name}-mcp", "port": mcp},
        **extra,
    }


def _setting(**nodes: dict[str, Any]) -> dict[str, Any]:
    return {"cloudflare": _CLOUDFLARE, "nodes": nodes}


def test_valid_setting_and_hostname() -> None:
    _setting_obj = FortressSetting.model_validate(_setting(main=_node("main", 9000)))
    assert _setting_obj.hostname(_setting_obj.nodes["main"].mcp) == "main-mcp.example.com"


def test_reserved_port_rejected() -> None:
    with pytest.raises(ValidationError, match="8800"):
        FortressSetting.model_validate(_setting(main=_node("main", 8800)))


def test_ec2_node_requires_instance() -> None:
    _ec2 = _node("main", 9000) | {"host": "ec2"}
    with pytest.raises(ValidationError, match="instance"):
        FortressSetting.model_validate(_setting(main=_ec2))


def test_web_must_differ_from_mcp() -> None:
    _web = {"host": "main-mcp", "port": 9001}
    with pytest.raises(ValidationError, match="distinct"):
        FortressSetting.model_validate(_setting(main=_node("main", 9000, web=_web)))


def test_duplicate_tunnel_across_nodes_rejected() -> None:
    _a = _node("a", 9000)
    _b = _node("b", 9001) | {"tunnel": _a["tunnel"]}
    with pytest.raises(ValidationError, match="Duplicate tunnel"):
        FortressSetting.model_validate(_setting(a=_a, b=_b))


def test_redirect_uri_must_be_https() -> None:
    _bad = _CLOUDFLARE | {"redirect_uris": ["http://example.com/callback"]}
    with pytest.raises(ValidationError, match="HTTPS"):
        FortressSetting.model_validate({"cloudflare": _bad, "nodes": {"main": _node("main", 9000)}})

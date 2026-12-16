from typing import Any

import pytest
from fortress.components.setting.model import FortressSetting
from pydantic import ValidationError

_CLOUDFLARE: dict[str, Any] = {
    "account_id": "a" * 32,
    "zone_id": "b" * 32,
    "zone": "example.com",
    "team_domain": "team.cloudflareaccess.com",
    "users": {"a": "a@example.com"},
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


def test_external_node_is_api_only_and_takes_no_code() -> None:
    _api = {"host": "external", "tunnel": "ali-tunnel", "api": {"host": "ali-node"}}
    _setting_obj = FortressSetting.model_validate(_setting(ali=_api))
    assert _setting_obj.nodes["ali"].host == "external"
    _code = _api | {"code": {"bucket_key": "infra"}}
    with pytest.raises(ValidationError, match="only allowed"):
        FortressSetting.model_validate(_setting(ali=_code))


def test_web_must_differ_from_mcp() -> None:
    _web = {"host": "main-mcp", "port": 9001}
    with pytest.raises(ValidationError, match="distinct"):
        FortressSetting.model_validate(_setting(main=_node("main", 9000, web=_web)))


def test_duplicate_tunnel_across_nodes_rejected() -> None:
    _a = _node("a", 9000)
    _b = _node("b", 9001) | {"tunnel": _a["tunnel"]}
    with pytest.raises(ValidationError, match="Duplicate tunnel"):
        FortressSetting.model_validate(_setting(a=_a, b=_b))


def test_node_needs_an_entrance() -> None:
    _bare = {"host": "local", "tunnel": "bare-tunnel"}
    with pytest.raises(ValidationError, match="at least one"):
        FortressSetting.model_validate(_setting(bare=_bare))


def test_api_only_node_is_valid_and_its_host_is_unique() -> None:
    _api = {"host": "local", "tunnel": "far-tunnel", "api": {"host": "far-node"}}
    _setting_obj = FortressSetting.model_validate(_setting(far=_api))
    assert _setting_obj.hostname(_setting_obj.nodes["far"].api) == "far-node.example.com"
    _clash = _node("main", 9000) | {"api": {"host": "main-mcp"}}
    with pytest.raises(ValidationError, match="Duplicate host"):
        FortressSetting.model_validate(_setting(main=_clash))


def test_redirect_uri_must_be_https() -> None:
    _bad = _CLOUDFLARE | {"redirect_uris": ["http://example.com/callback"]}
    with pytest.raises(ValidationError, match="HTTPS"):
        FortressSetting.model_validate({"cloudflare": _bad, "nodes": {"main": _node("main", 9000)}})


def test_users_need_a_caller_name_and_unique_emails() -> None:
    _nodes = {"main": _node("main", 9000)}
    _same = _CLOUDFLARE | {"users": {"a": "a@example.com", "b": "A@example.com"}}
    with pytest.raises(ValidationError, match="Duplicate email"):
        FortressSetting.model_validate({"cloudflare": _same, "nodes": _nodes})
    _bad = _CLOUDFLARE | {"users": {"Bad Name": "a@example.com"}}
    with pytest.raises(ValidationError):
        FortressSetting.model_validate({"cloudflare": _bad, "nodes": _nodes})

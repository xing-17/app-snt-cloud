from __future__ import annotations

from typing import Any

import pulumi
import pytest

from library.cloudflare import AccessApp, AccessPolicy, CloudflareAccess

from .conftest import FakeResource


def _access(**overrides: Any) -> CloudflareAccess:
    _kwargs: dict[str, Any] = {
        "account_id": "acc",
        "policies": {
            "private": AccessPolicy("p", ("b@example.com", "a@example.com", "a@example.com")),
            "ops": AccessPolicy("o", ("c@example.com",)),
        },
        "apps": {
            "mcp": AccessApp(
                "p-mcp",
                "mcp.example.com",
                ("private", "ops"),
                redirect_uris=("https://b/cb", "https://a/cb"),
            ),
            "web": AccessApp("p-web", "web.example.com", ("private",)),
        },
        "opts": pulumi.ResourceOptions(protect=True),
        **overrides,
    }
    return CloudflareAccess("access", **_kwargs)


class TestAccess:
    def test_names_follow_the_keys(self, fake_resources: list[FakeResource]):
        _access()
        assert [_r.resource_name for _r in fake_resources] == [
            "access/private",
            "access/ops",
            "access/mcp",
            "access/web",
        ]

    def test_emails_are_unique_and_sorted(self):
        _includes = _access().policies["private"].kwargs["includes"]
        assert [_i.email.email for _i in _includes] == ["a@example.com", "b@example.com"]

    def test_precedence_follows_the_order_of_policies(self):
        _access_: CloudflareAccess = _access()
        _policies = _access_.apps["mcp"].kwargs["policies"]
        assert [(_p.id, _p.precedence) for _p in _policies] == [
            (_access_.policies["private"].id, 1),
            (_access_.policies["ops"].id, 2),
        ]

    def test_unknown_policy_key_raises(self):
        with pytest.raises(KeyError):
            _access(apps={"mcp": AccessApp("p-mcp", "mcp.example.com", ("missing",))})

    def test_sets_no_rules_on_the_allowlist(self):
        _policy = AccessPolicy("p", ("*@example.com",))
        _access_: CloudflareAccess = _access(policies={"private": _policy}, apps={})
        assert _access_.policies["private"].kwargs["includes"][0].email.email == "*@example.com"

    def test_oauth_only_with_redirect_uris(self):
        _apps = _access().apps
        _oauth = _apps["mcp"].kwargs["oauth_configuration"]
        assert _oauth.enabled
        assert _oauth.dynamic_client_registration.allowed_uris == ["https://a/cb", "https://b/cb"]
        assert _apps["web"].kwargs["oauth_configuration"] is None

    def test_localhost_and_loopback_are_off_by_default_and_can_be_turned_on(self):
        _app = AccessApp("a", "h", ("private",), ("https://a/cb",), True, True)
        _off = _access().apps["mcp"].kwargs["oauth_configuration"].dynamic_client_registration
        _on = (
            _access(apps={"mcp": _app})
            .apps["mcp"]
            .kwargs["oauth_configuration"]
            .dynamic_client_registration
        )
        assert not _off.allow_any_on_localhost and not _off.allow_any_on_loopback
        assert _on.allow_any_on_localhost and _on.allow_any_on_loopback

    def test_service_token_policy_is_service_auth_and_made_after_the_token(
        self, fake_resources: list[FakeResource]
    ):
        _access_ = _access(
            service_tokens={"node": "node-token"},
            policies={"machines": AccessPolicy("m", service_tokens=("node",))},
            apps={"api": AccessApp("p-api", "api.example.com", ("machines",))},
        )
        _token = _access_.service_tokens["node"]
        assert _token.kwargs["name"] == "node-token"
        assert _token.kwargs["duration"] == "forever"
        _policy = _access_.policies["machines"].kwargs
        assert _policy["decision"] == "non_identity"
        assert [_i.service_token.token_id for _i in _policy["includes"]] == [_token.id]
        assert [_r.resource_name for _r in fake_resources] == [
            "access/token/node",
            "access/machines",
            "access/api",
        ]

    def test_emails_policy_stays_allow(self):
        assert _access().policies["private"].kwargs["decision"] == "allow"

    @pytest.mark.parametrize(
        "kwargs", [{}, {"emails": ("a@example.com",), "service_tokens": ("t",)}]
    )
    def test_policy_needs_emails_or_service_tokens_not_both(self, kwargs):
        with pytest.raises(ValueError, match="not both"):
            AccessPolicy("p", **kwargs)

    def test_options_reach_every_resource(self, fake_resources: list[FakeResource]):
        _access()
        assert all(_r.kwargs["opts"].protect for _r in fake_resources)

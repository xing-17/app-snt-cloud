from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import pulumi
import pulumi_cloudflare as cf


@dataclass(frozen=True)
class AccessPolicy:
    """
    An allow policy for a list of people.

    Args:
    ----------
        policy_name (str):
            Display name in Cloudflare
        emails (tuple[str, ...]):
            Addresses let in; duplicates are dropped

    """

    policy_name: str
    emails: tuple[str, ...]


@dataclass(frozen=True)
class AccessApp:
    """
    One self-hosted application behind Access.

    Args:
    ----------
        app_name (str):
            Display name in Cloudflare
        hostname (str):
            Public hostname the application is served on
        policies (tuple[str, ...]):
            Keys of the policies that guard it; the order is the precedence
        redirect_uris (tuple[str, ...]):
            OAuth callbacks; empty means plain browser Access, no OAuth
        allow_any_on_localhost (bool):
            Let OAuth clients register any `localhost` callback
        allow_any_on_loopback (bool):
            Let OAuth clients register any loopback callback

    """

    app_name: str
    hostname: str
    policies: tuple[str, ...]
    redirect_uris: tuple[str, ...] = ()
    allow_any_on_localhost: bool = False
    allow_any_on_loopback: bool = False


class CloudflareAccess:
    """
    Access policies and the applications they guard.

    The class sets no rules on its input; what is allowed is up to the caller.

    Args:
    ----------
        name (str):
            Resource name prefix; a policy is `<name>/<policy key>`, an application `<name>/<app key>`
        account_id (str):
            Cloudflare account id
        policies (Mapping[str, AccessPolicy]):
            Policies by key
        apps (Mapping[str, AccessApp]):
            Applications by key; each names the policy keys that guard it
        opts (pulumi.ResourceOptions):
            Parent, provider and protection of every resource

    Attributes:
    ----------
        policies (dict[str, cf.ZeroTrustAccessPolicy]):
            Policies by the same keys as the `policies` argument
        apps (dict[str, cf.ZeroTrustAccessApplication]):
            Applications by the same keys as the `apps` argument

    Example:
    ----------
        ```python
        access = CloudflareAccess(
            "access",
            account_id=account_id,
            policies={"private": AccessPolicy("snt-prod-private", ("owner@example.com",))},
            apps={"mcp": AccessApp("snt-prod-mcp", "mcp.example.com", ("private",))},
            opts=opts,
        )
        pulumi.export("aud", access.apps["mcp"].aud)
        ```

    """

    def __init__(
        self,
        name: str,
        *,
        account_id: str,
        policies: Mapping[str, AccessPolicy],
        apps: Mapping[str, AccessApp],
        opts: pulumi.ResourceOptions,
    ) -> None:
        self.name: str = name
        self.account_id: str = account_id
        self.policies: dict[str, cf.ZeroTrustAccessPolicy] = {}

        # Create Cloudflare access policies from the provided mapping
        for _key, _policy in policies.items():
            self.policies[_key] = self._policy(_key, _policy, opts)

        # Create Cloudflare access applications from the provided mapping
        self.apps: dict[str, cf.ZeroTrustAccessApplication] = {}
        for _key, _app in apps.items():
            self.apps[_key] = self._application(_key, _app, opts)

    def _policy(
        self,
        key: str,
        policy: AccessPolicy,
        opts: pulumi.ResourceOptions,
    ) -> cf.ZeroTrustAccessPolicy:
        _includes: list[cf.ZeroTrustAccessPolicyIncludeArgs] = []
        for _e in sorted(set(policy.emails)):
            _includes.append(
                cf.ZeroTrustAccessPolicyIncludeArgs(
                    email=cf.ZeroTrustAccessPolicyIncludeEmailArgs(email=_e),
                )
            )

        return cf.ZeroTrustAccessPolicy(
            f"{self.name}/{key}",
            account_id=self.account_id,
            name=policy.policy_name,
            decision="allow",
            includes=_includes,
            opts=opts,
        )

    def _application(
        self,
        key: str,
        app: AccessApp,
        opts: pulumi.ResourceOptions,
    ) -> cf.ZeroTrustAccessApplication:
        # Build OAuth configuration if redirect URIs are provided
        _oauth: cf.ZeroTrustAccessApplicationOauthConfigurationArgs | None = None
        if app.redirect_uris:
            _oauth = cf.ZeroTrustAccessApplicationOauthConfigurationArgs(
                enabled=True,
                dynamic_client_registration=(
                    cf.ZeroTrustAccessApplicationOauthConfigurationDynamicClientRegistrationArgs(
                        enabled=True,
                        allowed_uris=sorted(set(app.redirect_uris)),
                        allow_any_on_localhost=app.allow_any_on_localhost,
                        allow_any_on_loopback=app.allow_any_on_loopback,
                    )
                ),
            )

        # Build application policies from the provided policy references
        _policies: Sequence[cf.ZeroTrustAccessApplicationPolicyArgs] = []
        for _i, _p in enumerate(app.policies, start=1):
            _policy = cf.ZeroTrustAccessApplicationPolicyArgs(
                id=self.policies[_p].id,
                precedence=_i,
            )
            _policies.append(_policy)

        return cf.ZeroTrustAccessApplication(
            f"{self.name}/{key}",
            account_id=self.account_id,
            name=app.app_name,
            type="self_hosted",
            domain=app.hostname,
            destinations=[
                cf.ZeroTrustAccessApplicationDestinationArgs(
                    type="public",
                    uri=app.hostname,
                )
            ],
            policies=_policies,
            oauth_configuration=_oauth,
            opts=opts,
        )

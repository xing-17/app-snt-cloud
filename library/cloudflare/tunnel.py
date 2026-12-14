from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import pulumi
import pulumi_cloudflare as cf


@dataclass(frozen=True)
class TunnelOrigin:
    """
    One hostname served through the tunnel.

    Args:
    ----------
        hostname (str):
            Public hostname, also the name of its DNS record
        service (str):
            Local origin the tunnel forwards to, e.g. `http://127.0.0.1:8801`

    """

    hostname: str
    service: str


class CloudflareTunnel:
    """
    A remotely managed tunnel, its ingress routes and one proxied DNS record per origin.

    Anything not listed in `origins` goes to `fallback`. The tunnel token is not exported;
    read it from Cloudflare when starting `cloudflared`.

    Args:
    ----------
        name (str):
            Resource name of the tunnel; routes are `<name>/routes`, records `<name>/dns/<key>`
        account_id (str):
            Cloudflare account id
        tunnel_name (str):
            Display name of the tunnel
        zone_id (str):
            Zone that holds the DNS records
        origins (Mapping[str, TunnelOrigin]):
            Origins by key
        depends_on (Sequence[pulumi.Resource]):
            Created before the routes, e.g. the Access applications that guard the hostnames
        fallback (str):
            Service for every other hostname, e.g. `http_status:404`
        opts (pulumi.ResourceOptions):
            Parent, provider and protection of every resource

    Attributes:
    ----------
        tunnel (cf.ZeroTrustTunnelCloudflared):
            The tunnel
        routes (cf.ZeroTrustTunnelCloudflaredConfig):
            The one configuration that owns the whole ingress list
        records (dict[str, cf.DnsRecord]):
            DNS records by the same keys as `origins`

    Example:
    ----------
        ```python
        gateway = CloudflareTunnel(
            "tunnel/main",
            account_id=account_id,
            tunnel_name="snt-prod",
            zone_id=zone_id,
            origins={"mcp": TunnelOrigin("mcp.example.com", "http://127.0.0.1:8801")},
            depends_on=list(access.apps.values()),
            opts=opts,
        )
        pulumi.export("tunnel_id", gateway.tunnel.id)
        ```

    """

    def __init__(
        self,
        name: str,
        *,
        account_id: str,
        tunnel_name: str,
        zone_id: str,
        origins: Mapping[str, TunnelOrigin],
        depends_on: Sequence[pulumi.Resource] = (),
        fallback: str = "http_status:404",
        opts: pulumi.ResourceOptions,
    ) -> None:
        self.name: str = name
        self.tunnel: cf.ZeroTrustTunnelCloudflared = cf.ZeroTrustTunnelCloudflared(
            name,
            account_id=account_id,
            name=tunnel_name,
            config_src="cloudflare",
            opts=opts,
        )
        self.routes: cf.ZeroTrustTunnelCloudflaredConfig = self._configure_routes(
            origins,
            fallback,
            pulumi.ResourceOptions.merge(
                opts,
                pulumi.ResourceOptions(
                    depends_on=list(depends_on),
                ),
            ),
        )
        _after_routes: pulumi.ResourceOptions = pulumi.ResourceOptions.merge(
            opts,
            pulumi.ResourceOptions(
                depends_on=[self.routes],
            ),
        )
        self.records: dict[str, cf.DnsRecord] = {}
        for _key, _origin in origins.items():
            self.records[_key] = self._publish_dns(
                key=_key,
                zone_id=zone_id,
                origin=_origin,
                opts=_after_routes,
            )

    def _configure_routes(
        self,
        origins: Mapping[str, TunnelOrigin],
        fallback: str,
        opts: pulumi.ResourceOptions,
    ) -> cf.ZeroTrustTunnelCloudflaredConfig:
        _ingress = cf.ZeroTrustTunnelCloudflaredConfigConfigIngressArgs
        _routes: list[cf.ZeroTrustTunnelCloudflaredConfigConfigIngressArgs] = []
        for _o in sorted(origins.values(), key=lambda _o: _o.hostname):
            _routes.append(
                _ingress(
                    hostname=_o.hostname,
                    service=_o.service,
                )
            )

        _routes.append(
            _ingress(
                service=fallback,
            )
        )
        return cf.ZeroTrustTunnelCloudflaredConfig(
            f"{self.name}/routes",
            account_id=self.tunnel.account_id,
            tunnel_id=self.tunnel.id,
            source="cloudflare",
            config=cf.ZeroTrustTunnelCloudflaredConfigConfigArgs(
                ingresses=_routes,
            ),
            opts=opts,
        )

    def _publish_dns(
        self,
        key: str,
        zone_id: str,
        origin: TunnelOrigin,
        opts: pulumi.ResourceOptions,
    ) -> cf.DnsRecord:
        return cf.DnsRecord(
            f"{self.name}/dns/{key}",
            zone_id=zone_id,
            name=origin.hostname,
            type="CNAME",
            ttl=1,
            proxied=True,
            content=pulumi.Output.concat(self.tunnel.id, ".cfargotunnel.com"),
            opts=opts,
        )

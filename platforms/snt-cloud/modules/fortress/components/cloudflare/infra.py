import pulumi
import pulumi_cloudflare as cf
from pulumi_cloudflare import get_zero_trust_tunnel_cloudflared_token_output

from engine.stack import StackComponent, StackFramework
from library import cloudflare

from ..setting.model import NODE_PORT, ApiSetting, EndpointSetting, FortressSetting


class CloudflareUnit(StackComponent):
    """
    The public entrances of every node: one tunnel per node and the Access that guards them.

    Access exists before the hostnames are routed and published. One policy lets the shared
    `cloudflare.emails` into every `mcp` and `web` application. A node that opens its `api` gets a
    service token and a policy that lets in only that token, for the hosts of other nodes. The
    tunnel token is a secret kept in `tokens` for later components; it is not a stack output.

    Architecture:
    ----------

    ```
    CloudflareUnit(key)
        ├─ Access Policy                 ×1   Allow + email, shared across all mcp and web endpoints
        └─ Per node:
            ├─ Tunnel                    ×1   name = node.tunnel
            │   └─ Tunnel Config         ×1   one ingress route per endpoint (hostname → http://127.0.0.1:port)
            ├─ Nodes with api enabled:
            │   ├─ Service Token         ×1   used by other nodes' hosts to call this node
            │   └─ Access Policy         ×1   Service Auth, allows only this token
            └─ Per endpoint (mcp, web, api; each optional):
                ├─ Access Application    ×1   name = {tunnel}-{endpoint}, domain = {host}.{zone}
                └─ DNS CNAME             ×1   hostname → this node's Tunnel
    ```

    CloudFlare access config
    ----------

    ```
    All accounts
        teams_secure_location
        Cloudflare Tunnel: Edit
        Cloudflare Tunnel: Read
        Access: Apps and Policies: Revoke
        Access: Apps and Policies: Edit
        Access: Apps and Policies: Read
        Access: Apps: Read
        Access: Apps: Revoke
        Access: Apps: Edit
        Access: Service Tokens: Read
        Access: Service Tokens: Edit
    ```

    Attributes:
    ----------
        setting (FortressSetting):
            What the entrances were built from
        hosts (dict[str, dict[str, str]]):
            Public hostname by node and endpoint, `mcp`, `web` and `api` when served
        access (cloudflare.CloudflareAccess):
            The policies and every application, keyed `{node}-{endpoint}`;
            `access.apps[<key>].aud` is the audience a host checks
        service_tokens (dict[str, cf.ZeroTrustAccessServiceToken]):
            The service token of each node that opens its `api`, by node
        gateways (dict[str, cloudflare.CloudflareTunnel]):
            The tunnel of each node, its routes and its DNS records
        tokens (dict[str, pulumi.Output[str]]):
            Secret `cloudflared` run token of each node's tunnel

    """

    def __init__(
        self,
        stack: StackFramework,
        setting: FortressSetting,
        cfprovider: cf.Provider,
        key: str = "fortress",
    ) -> None:
        super().__init__(
            stack,
            f"cloudflare/{key}",
        )
        self.setting: FortressSetting = setting
        _conf = setting.cloudflare

        # Ensure CloudFlare provider for this component
        _opts = self.opts(provider=cfprovider)

        # Per node means
        # public hostname and local origin of each endpoint
        # and the keys of its apps
        self.hosts: dict[str, dict[str, str]] = {}
        _origins: dict[str, dict[str, cloudflare.TunnelOrigin]] = {}
        _app_keys: dict[str, list[str]] = {}
        apps: dict[str, cloudflare.AccessApp] = {}

        # The people policy,
        # shared by every mcp and web;
        # one more per node that opens its `api`
        _policies: dict[str, cloudflare.AccessPolicy] = {
            "private": cloudflare.AccessPolicy(
                policy_name=f"{key}-private",
                emails=tuple(_conf.emails),
            ),
        }
        _service_tokens: dict[str, str] = {}
        for _node_key, _node in setting.nodes.items():
            # Init per-node endpoints,
            # each with the port of its local origin
            # and the policy that guards it
            _endpoints: dict[str, tuple[EndpointSetting | ApiSetting, int, str]] = {}
            if _node.mcp is not None:
                _endpoints["mcp"] = (_node.mcp, _node.mcp.port, "private")
            if _node.web is not None:
                _endpoints["web"] = (_node.web, _node.web.port, "private")
            if _node.api is not None:
                # Only machines holding the service token
                # of this node get through
                _endpoints["api"] = (_node.api, NODE_PORT, f"service-{_node_key}")
                _service_tokens[_node_key] = f"{key}-{_node_key}-api"
                _policies[f"service-{_node_key}"] = cloudflare.AccessPolicy(
                    policy_name=f"{key}-service-{_node_key}",
                    service_tokens=(_node_key,),
                )

            # Init per-node structures for hosts, origins, and app keys
            self.hosts[_node_key] = {}
            _origins[_node_key] = {}
            _app_keys[_node_key] = []
            for _name, (_endpoint, _port, _policy) in _endpoints.items():
                _host: str = setting.hostname(_endpoint)
                self.hosts[_node_key][_name] = _host
                _origins[_node_key][_name] = cloudflare.TunnelOrigin(
                    hostname=_host,
                    service=f"http://127.0.0.1:{_port}",
                )

                # OAuth callbacks are for MCP clients only
                _is_mcp: bool = _name == "mcp"
                _app_key: str = f"{_node_key}-{_name}"
                _app_keys[_node_key].append(_app_key)
                apps[_app_key] = cloudflare.AccessApp(
                    app_name=f"{_node.tunnel}-{_name}",
                    hostname=_host,
                    policies=(_policy,),
                    redirect_uris=tuple(_conf.redirect_uris) if _is_mcp else (),
                    allow_any_on_localhost=_is_mcp and _conf.allow_any_on_localhost,
                    allow_any_on_loopback=_is_mcp and _conf.allow_any_on_loopback,
                )
                pulumi.log.info(f"Cloudflare AccessApp '{_app_key}' OK")

        # Cloudflare Access resource with the
        # accumulated policies, apps, and service tokens
        self.access: cloudflare.CloudflareAccess = cloudflare.CloudflareAccess(
            f"cloudflare/access/{key}",
            account_id=_conf.account_id,
            policies=_policies,
            apps=apps,
            service_tokens=_service_tokens,
            opts=_opts,
        )
        self.service_tokens = self.access.service_tokens
        pulumi.log.info(f"Cloudflare Access '{key}' OK.")

        # Init per-node Cloudflare tunnels and retrieve their tokens
        self.gateways: dict[str, cloudflare.CloudflareTunnel] = {}
        self.tokens: dict[str, pulumi.Output[str]] = {}
        for _node_key, _node in setting.nodes.items():
            self.gateways[_node_key] = cloudflare.CloudflareTunnel(
                f"cloudflare/tunnel/{_node_key}",
                account_id=_conf.account_id,
                tunnel_name=_node.tunnel,
                zone_id=_conf.zone_id,
                origins=_origins[_node_key],
                depends_on=[self.access.apps[_k] for _k in _app_keys[_node_key]],
                opts=_opts,
            )
            self.tokens[_node_key] = pulumi.Output.secret(
                val=get_zero_trust_tunnel_cloudflared_token_output(
                    account_id=_conf.account_id,
                    tunnel_id=self.gateways[_node_key].tunnel.id,
                    opts=pulumi.InvokeOutputOptions(provider=cfprovider),
                ).token,
            )
            # this is the token for the cloudflared service associated with this tunnel
            # sudo cloudflared service uninstall <token>
            self.outputs[f"cloudflare/tunnel/{_node_key}/id"] = self.gateways[_node_key].tunnel.id
            self.outputs[f"cloudflare/tunnel/{_node_key}/token"] = self.tokens[_node_key]
            pulumi.log.info(f"Cloudflare Tunnel '{_node_key}' OK")

        # Cloudflare Access outputs
        for _k, _policy in self.access.policies.items():
            self.outputs[f"cloudflare/access/{key}/{_k}/id"] = _policy.id

        # Cloudflare Access app outputs
        for _k, _app in self.access.apps.items():
            self.outputs[f"cloudflare/access/{key}/{_k}/aud"] = _app.aud

        # Cloudflare Access service token outputs
        # used in fortress for authenticating
        for _k, _service_token in self.service_tokens.items():
            _client_secret = pulumi.Output.secret(_service_token.client_secret)
            self.outputs[f"cloudflare/access/{key}/{_k}/client-id"] = _service_token.client_id
            self.outputs[f"cloudflare/access/{key}/{_k}/client-secret"] = _client_secret

        # Cloudflare DNS outputs
        for _node_key, _hosts in self.hosts.items():
            for _name, _host in _hosts.items():
                self.outputs[f"cloudflare/dns/{_node_key}/{_name}/hostname"] = _host

        pulumi.log.info("Cloudflare setup OK.")
        self.done()

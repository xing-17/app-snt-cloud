from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

# Cloudflare account or zone ID
CloudflareId = Annotated[
    str,
    Field(
        pattern=r"^[0-9a-f]{32}$",
    ),
]

# One DNS label, also used for tunnel names
Label = Annotated[
    str,
    Field(
        pattern=r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$",
    ),
]

Zone = Annotated[
    str,
    Field(
        max_length=240,
        pattern=r"^[a-z0-9-]+(\.[a-z0-9-]+)+$",
    ),
]

Port = Annotated[
    int,
    Field(
        ge=1,
        le=65535,
        strict=True,
    ),
]

# `<team>.cloudflareaccess.com`, the issuer of the Access tokens
TeamDomain = Annotated[
    str,
    Field(
        pattern=r"^[a-z0-9][a-z0-9-]*\.cloudflareaccess\.com$",
    ),
]

# The private Node always listens here, no endpoint may take it
NODE_PORT = 8800

# One address, no wildcard
Email = Annotated[
    str,
    Field(
        pattern=r"^[^@\s*]+@[^@\s*]+\.[^@\s*]+$",
    ),
]

# Caller name of a person, in the shape the app accepts
UserName = Annotated[
    str,
    Field(
        pattern=r"^[a-z0-9][a-z0-9-]{0,31}$",
    ),
]


class _Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


class EndpointSetting(_Model):
    """One application of a node; public hostname is `{host}.{zone}`."""

    host: Label
    port: Port

    @field_validator("port")
    @classmethod
    def check_port(cls, value: int) -> int:
        if value == NODE_PORT:
            _msg: str = f"Port {NODE_PORT} is reserved for the private Node"
            raise ValueError(_msg)
        return value


class ApiSetting(_Model):
    """
    The entrance of the Node itself, for the hosts of other nodes; public hostname is `{host}.{zone}`.

    It always reaches the Node on its own port 8800. Access lets in only a service token, which
    the hosts of the other nodes carry; the Node still checks its own bearer token.
    """

    host: Label


class InstanceSetting(_Model):
    """The EC2 machine of a `host: ec2` node; keys are those of the `vpc` module."""

    vpc_key: str
    subnet_key: str
    instance_type: str
    volume_size: int = Field(gt=0)
    ami_parameter: str
    # Public half only;
    # connect with SSH over SSM, so the security group stays closed
    ssh_public_key: str | None = Field(
        default=None,
        pattern=r"^ssh-(ed25519|rsa) \S+( .*)?$",
    )


class CloudflareSetting(_Model):
    """Shared by every node."""

    account_id: CloudflareId
    zone_id: CloudflareId
    zone: Zone
    team_domain: TeamDomain
    # Caller name -> email of the people allowed in
    users: dict[UserName, Email] = Field(min_length=1)
    redirect_uris: list[str] = Field(min_length=1)
    allow_any_on_localhost: bool = False
    allow_any_on_loopback: bool = False

    @property
    def emails(self) -> list[str]:
        return list(self.users.values())

    @field_validator("users")
    @classmethod
    def check_users(
        cls,
        values: dict[str, str],
    ) -> dict[str, str]:
        _emails: list[str] = [_v.lower() for _v in values.values()]
        if len(_emails) != len(set(_emails)):
            _msg: str = "Duplicate email in users"
            raise ValueError(_msg)
        return values

    @field_validator("redirect_uris")
    @classmethod
    def check_redirect_uris(
        cls,
        values: list[str],
    ) -> list[str]:
        for _value in values:
            _url = HttpUrl(_value)
            if (
                _url.scheme != "https"
                or _url.username
                or _url.password
                or _url.fragment
                or ("*" in _value and _value != "https://chatgpt.com/connector/oauth/*")
            ):
                _msg: str = f"Use an exact HTTPS callback or the ChatGPT OAuth wildcard: {_value}"
                raise ValueError(_msg)
        return values


class NodeSetting(_Model):
    """
    One machine and its public entrances, on one tunnel.

    `mcp` and `web` serve people and AI clients. `api` opens the Node itself to the hosts of
    other nodes, which then list this node next to their own. A node with none of them has no
    entrance at all.
    """

    host: Literal["ec2", "local"]
    tunnel: Label
    instance: InstanceSetting | None = None
    mcp: EndpointSetting | None = None
    web: EndpointSetting | None = None
    api: ApiSetting | None = None

    @model_validator(mode="after")
    def check_node(self) -> Self:
        if (self.host == "ec2") != (self.instance is not None):
            _msg: str = "`instance` is required for `host: ec2` and not allowed for `host: local`"
            raise ValueError(_msg)
        if self.mcp is None and self.web is None and self.api is None:
            _msg = "a node needs at least one of `mcp`, `web` and `api`"
            raise ValueError(_msg)
        if self.mcp is not None and self.web is not None:
            if self.web.host == self.mcp.host or self.web.port == self.mcp.port:
                _msg = "mcp and web need distinct hosts and ports"
                raise ValueError(_msg)
        return self


class CodeSetting(_Model):
    """Where the app comes from and where it is staged for the `host: ec2` nodes."""

    # Fetched with the local git credentials, so a private repository works
    repo: str
    ref: str = "main"
    # Key of the bucket in the `storage` module
    bucket_key: str
    # `uv sync --extra` of the node
    extras: list[str] = Field(default_factory=list)


class FortressSetting(_Model):
    """The `fortress` resources of `module.yml`."""

    cloudflare: CloudflareSetting
    nodes: dict[str, NodeSetting] = Field(min_length=1)
    code: CodeSetting | None = None

    @model_validator(mode="after")
    def check_unique(self) -> Self:
        _tunnels: list[str] = []
        _hosts: list[str] = []
        for _node in self.nodes.values():
            _tunnels.append(_node.tunnel)
            for _endpoint in (_node.mcp, _node.web, _node.api):
                if _endpoint is not None:
                    _hosts.append(_endpoint.host)

        for _what, _values in (("tunnel", _tunnels), ("host", _hosts)):
            if len(_values) != len(set(_values)):
                _msg: str = f"Duplicate {_what} across nodes"
                raise ValueError(_msg)
        return self

    def hostname(
        self,
        endpoint: EndpointSetting | ApiSetting,
    ) -> str:
        return f"{endpoint.host}.{self.cloudflare.zone}"

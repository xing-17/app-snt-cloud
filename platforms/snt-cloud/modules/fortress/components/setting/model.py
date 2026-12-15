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

# One address, no wildcard
Email = Annotated[
    str,
    Field(
        pattern=r"^[^@\s*]+@[^@\s*]+\.[^@\s*]+$",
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
        if value == 8800:
            _msg: str = "Port 8800 is reserved for the private Node"
            raise ValueError(_msg)
        return value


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
    emails: list[Email] = Field(min_length=1)
    redirect_uris: list[str] = Field(min_length=1)
    allow_any_on_localhost: bool = False
    allow_any_on_loopback: bool = False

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
    """One machine and its public entrance: a tunnel carrying `mcp` and, optionally, `web`."""

    host: Literal["ec2", "local"]
    tunnel: Label
    instance: InstanceSetting | None = None
    mcp: EndpointSetting
    web: EndpointSetting | None = None

    @model_validator(mode="after")
    def check_node(self) -> Self:
        if (self.host == "ec2") != (self.instance is not None):
            _msg: str = "`instance` is required for `host: ec2` and not allowed for `host: local`"
            raise ValueError(_msg)
        if self.web is not None:
            if self.web.host == self.mcp.host or self.web.port == self.mcp.port:
                _msg = "mcp and web need distinct hosts and ports"
                raise ValueError(_msg)
        return self


class FortressSetting(_Model):
    """The `fortress` resources of `module.yml`."""

    cloudflare: CloudflareSetting
    nodes: dict[str, NodeSetting] = Field(min_length=1)

    @model_validator(mode="after")
    def check_unique(self) -> Self:
        _tunnels: list[str] = []
        _hosts: list[str] = []
        for _node in self.nodes.values():
            _tunnels.append(_node.tunnel)
            _hosts.append(_node.mcp.host)
            if _node.web is not None:
                _hosts.append(_node.web.host)

        for _what, _values in (("tunnel", _tunnels), ("host", _hosts)):
            if len(_values) != len(set(_values)):
                _msg: str = f"Duplicate {_what} across nodes"
                raise ValueError(_msg)
        return self

    def hostname(
        self,
        endpoint: EndpointSetting,
    ) -> str:
        return f"{endpoint.host}.{self.cloudflare.zone}"

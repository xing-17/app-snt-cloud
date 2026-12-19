from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo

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
    # SecureString SSM parameter holding the node's `settings/.env` (`NAME=value` lines);
    # created by hand, it must exist before `pulumi up`
    env_parameter: Annotated[str, Field(pattern=r"^/[A-Za-z0-9_.\-]+(/[A-Za-z0-9_.\-]+)*$")]
    # Public half only;
    # connect with SSH over SSM, so the security group stays closed
    ssh_public_key: str | None = Field(
        default=None,
        pattern=r"^ssh-(ed25519|rsa) \S+( .*)?$",
    )


class CloudflareSetting(_Model):
    """
    Cloudflare-related settings for the node.

    Attributes:
    ----------
    account_id: CloudflareId
        The Cloudflare account ID.
    zone_id: CloudflareId
        The Cloudflare zone ID.
    zone: Zone
        The zone name.
    team_domain: TeamDomain
        The team domain for Cloudflare Access.
    users: dict[UserName, Email]
        Mapping of user names to their email addresses.
    redirect_uris: list[str]
        List of allowed redirect URIs for OAuth.
    allow_any_on_localhost: bool
        Whether to allow any user on localhost.
    allow_any_on_loopback: bool
        Whether to allow any user on loopback addresses.

    """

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


class CodeSetting(_Model):
    """
    Where the app of a `host: ec2` node comes from and where it is staged.
    Fetched with the local git credentials, so a private repository works

    Attributes:
    ----------
    repo: str
        The URL of the git repository containing the app source code.
    ref: str
        The git reference (branch, tag, or commit) to fetch.
    bucket_key: str
        Key of the bucket in the `storage` module.
    extras: list[str]
        `uv sync --extra` of the node.

    """

    repo: str = "https://github.com/xing-17/app-fortress"
    ref: str = "main"
    bucket_key: str  # Key of the bucket in the `storage` module
    extras: list[str] = Field(default_factory=list)  # `uv sync --extra` of the node


class NodeSetting(_Model):
    """
    One machine and its public entrances, on one tunnel.

    At least one of `mcp`, `web`, or `api` must be defined for the node.

    Attributes:
    ----------
    host: Literal["ec2", "local", "external"]
        The type of host for the node. `external` is a machine on another cloud (e.g. Aliyun)
        that this stack does not create; like `local`, it gets the tunnel and settings, and
        the machine is set up by hand.
    tunnel: Label
        The tunnel label for the node.
    instance: InstanceSetting | None
        The instance settings for the node, required if `host` is "ec2".
    mcp: EndpointSetting | None
        The MCP endpoint settings for the node.
    web: EndpointSetting | None
        The web endpoint settings for the node.
    api: ApiSetting | None
        The API endpoint settings for the node.
    code: CodeSetting | None
        The app the node runs, only for `host: ec2`; without it nothing is deployed.

    """

    host: Literal["ec2", "local", "external"]
    tunnel: Label
    instance: InstanceSetting | None = None
    code: CodeSetting | None = None
    mcp: EndpointSetting | None = None
    web: EndpointSetting | None = None
    api: ApiSetting | None = None

    @model_validator(mode="after")
    def check_node(self) -> Self:
        if (self.host == "ec2") != (self.instance is not None):
            _msg: str = (
                "`instance` is required for `host: ec2` and not allowed for `local` or `external`"
            )
            raise ValueError(_msg)
        if self.code is not None and self.host != "ec2":
            _msg = "`code` is only allowed for `host: ec2`"
            raise ValueError(_msg)
        if self.mcp is None and self.web is None and self.api is None:
            _msg = "a node needs at least one of `mcp`, `web` and `api`"
            raise ValueError(_msg)
        if self.mcp is not None and self.web is not None:
            if self.web.host == self.mcp.host or self.web.port == self.mcp.port:
                _msg = "mcp and web need distinct hosts and ports"
                raise ValueError(_msg)
        return self


class ScheduleSetting(_Model):
    """
    When a Glue job starts, by EventBridge Scheduler, so the time follows the daylight saving of `timezone`.

    Attributes:
    ----------
    cron: str
        `cron(minute hour day-of-month month day-of-week year)`, e.g. `cron(0 6 ? * FRI *)`.
    timezone: str
        IANA time zone the expression is read in.
    enabled: bool
        A disabled schedule stays in AWS but never fires.

    """

    cron: Annotated[str, Field(pattern=r"^cron\(\S+( \S+){5}\)$")]
    timezone: str = "Australia/Sydney"
    enabled: bool = True

    @field_validator("timezone")
    @classmethod
    def check_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (KeyError, ValueError) as e:
            _msg: str = f"Unknown time zone: {value}"
            raise ValueError(_msg) from e
        return value


class GlueJobSetting(_Model):
    """
    A Glue job that runs the datasets of one source of a vault, and the schedule that starts it.

    Attributes:
    ----------
    vault: str
        Vault of the system setting of the compute node.
    source: str
        Source of that vault.
    datasets: str | None
        Comma separated dataset patterns, every dataset of the source when omitted.
    schedule: ScheduleSetting
        When the job starts.
    worker_type: str
        Glue worker type; the script runs on the driver, so a big dataset needs a big worker.
    number_of_workers: int
        Glue needs at least 2.
    timeout_minutes: int
        A run that takes longer is stopped by Glue.
    modules: list[str]
        pip requirements the source needs on top of the app's own.

    """

    vault: str
    source: str
    datasets: str | None = None
    schedule: ScheduleSetting
    worker_type: Literal["G.1X", "G.2X", "G.4X", "G.8X"] = "G.1X"
    number_of_workers: int = Field(default=2, ge=2)
    timeout_minutes: int = Field(default=120, gt=0)
    modules: list[str] = Field(default_factory=list)


# Glue job names are the keys of `compute.jobs`
JobName = Annotated[
    str,
    Field(
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,54}$",
    ),
]


class ComputeSetting(_Model):
    """
    Glue jobs that write into the bucket of a node.

    Attributes:
    ----------
    node: str
        Key of a `host: ec2` node with `code`: the jobs run its app, with its `system.yaml`, in its bucket.
    jobs: dict[JobName, GlueJobSetting]
        Mapping of job names to their settings.

    """

    node: str
    jobs: dict[JobName, GlueJobSetting] = Field(min_length=1)


class FortressSetting(_Model):
    """
    The `fortress` resources of `module.yml`.

    Attributes:
    ----------
    cloudflare: CloudflareSetting
        Cloudflare-related settings.
    nodes: dict[str, NodeSetting]
        Mapping of node names to their settings.
    compute: ComputeSetting | None
        Glue jobs that run on a schedule, none when omitted.

    """

    cloudflare: CloudflareSetting
    nodes: dict[str, NodeSetting] = Field(min_length=1)
    compute: ComputeSetting | None = None

    @model_validator(mode="after")
    def check_compute(self) -> Self:
        if self.compute is None:
            return self
        _node: NodeSetting | None = self.nodes.get(self.compute.node)
        if _node is None or _node.instance is None or _node.code is None:
            _msg: str = f"compute.node '{self.compute.node}' must be a `host: ec2` node with `code`"
            raise ValueError(_msg)
        return self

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

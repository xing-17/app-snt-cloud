from __future__ import annotations

import json
from collections.abc import Mapping
from functools import cached_property
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field

from engine.util.environ import IEnviron

from ._errors import CliffwayInstanceError
from .credential import CliffwayCredential


class CliffwayInstance(BaseModel):
    """
    Settings of one Cliffway server, as written under `vpn.cliffway.<key>` of the account.

    Args:
    ----------
    name (str):
        Lightsail instance name
    region (str):
        Region the server runs in, e.g. `ap-southeast-1`
    availability_zone (str):
        Availability zone in `region`
    blueprint_id (str):
        Lightsail image, e.g. `ubuntu_24_04`
    bundle_id (str):
        Lightsail plan, e.g. `nano_3_0`
    port (int):
        The VPN port, default 443
    ssh (bool):
        Open SSH (22) as well, default False
    reality_server (str):
        The site the Reality server pretends to be a client of
    user (str):
        Who the server is for, written to the `instance_user` tag, default `default`

    """

    template_file: ClassVar[str] = "instance.sh"
    template_path: ClassVar[Path] = Path(__file__).parent / "instance.sh"
    xray_config_key: ClassVar[str] = "__XRAY_CONFIG__"

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    name: str = Field(
        ...,
        description="Lightsail instance name",
        min_length=1,
    )
    region: str = Field(
        ...,
        description="Region the server runs in, e.g. `ap-southeast-2`",
        pattern=r"^[a-z]{2}(-[a-z]+)+-\d$",
    )
    availability_zone: str = Field(
        ...,
        pattern=r"^[a-z]{2}(-[a-z]+)+-\d[a-z]$",
        description="Availability zone in `region`",
    )
    blueprint_id: str = Field(
        default="ubuntu_24_04",
        min_length=1,
        description="Lightsail image, e.g. `ubuntu_24_04`",
    )
    bundle_id: str = Field(
        default="nano_3_0",
        min_length=1,
        description="Lightsail plan, e.g. `nano_3_0`",
    )
    port: int = Field(
        default=443,
        ge=1,
        le=65535,
        description="The VPN port, default 443",
    )
    ssh: bool = Field(
        default=False,
        # stays closed unless debugging a server that fails
        description="Open SSH (22) as well, default False",
    )
    reality_server: str = Field(
        default="www.microsoft.com",
        description="The site the Reality server pretends to be a client of",
    )
    user: str = Field(
        default="default",
        min_length=1,
        description="Who the server is for, written to the `instance_user` tag",
    )
    activate: bool = Field(
        default=True,
        description="Whether to activate this instance",
    )

    @classmethod
    def from_dict(
        cls,
        value: Mapping[str, Any],
    ) -> CliffwayInstance:
        """Build from the resource dict of the account; raises `ValidationError` if invalid."""
        return cls.model_validate(dict(value))

    @property
    def static_ip_name(self) -> str:
        return f"{self.name}-ip"

    @property
    def open_ports(self) -> list[int]:
        if self.ssh:
            return [self.port, 22]
        else:
            return [self.port]

    @property
    def seed(self) -> str:
        # A random fallback would change the credential on every run
        _seed: str = IEnviron.get("CLIFFWAY_SEED", "")
        if not _seed:
            _msg: str = "Missing env var CLIFFWAY_SEED"
            raise CliffwayInstanceError(_msg)
        return _seed

    @cached_property
    def credential(self) -> CliffwayCredential:
        return CliffwayCredential(
            seed=self.seed,
            name=self.name,
        )

    @cached_property
    def xray_config(self) -> dict[str, Any]:
        return {
            "log": {"loglevel": "warning"},
            "inbounds": [
                {
                    "port": self.port,
                    "protocol": "vless",
                    "settings": {
                        "clients": [
                            {
                                "id": self.credential.uuid,
                                "flow": "xtls-rprx-vision",
                            },
                        ],
                        "decryption": "none",
                    },
                    "streamSettings": {
                        "network": "tcp",
                        "security": "reality",
                        "realitySettings": {
                            "dest": f"{self.reality_server}:443",
                            "serverNames": [self.reality_server],
                            "privateKey": self.credential.private_key,
                            "shortIds": [self.credential.short_id],
                        },
                    },
                }
            ],
            "outbounds": [
                {"protocol": "freedom"},
            ],
        }

    @cached_property
    def user_data(self) -> str:
        _template: str = self.template_path.read_text()
        return _template.replace(
            self.xray_config_key,
            json.dumps(
                self.xray_config,
                indent=2,
            ),
        )

    def get_link(self, ip: str) -> str:
        """Client share link; `ip` is the static IP the client connects to."""
        _query: str = "&".join(
            [
                "encryption=none",
                "flow=xtls-rprx-vision",
                "security=reality",
                f"sni={self.reality_server}",
                "fp=chrome",
                f"pbk={self.credential.public_key}",
                f"sid={self.credential.short_id}",
                "type=tcp",
            ]
        )
        return f"vless://{self.credential.uuid}@{ip}:{self.port}?{_query}#{self.name}"

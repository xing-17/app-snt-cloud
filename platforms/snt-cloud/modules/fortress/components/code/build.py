"""The `system.yaml` and `services.yaml` of a node: its hand-written setting with the stack's facts on top."""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import yaml

from ..setting.model import NODE_PORT, EndpointSetting


@dataclass(frozen=True)
class FortressPeerNode:
    """
    A node on another machine, reached through its `api` entrance.

    Attributes:
    ----------
        name (str): Node name, as in its `system.yaml`
        url (str): Public base URL of its `api`
        secret (str): Its `node.secret`
        client_id (str): Client id of the Access service token that lets in
        client_secret (str): Client secret of that token

    """

    name: str
    url: str
    secret: str
    client_id: str
    client_secret: str

    def entry(self) -> dict[str, Any]:
        """The entry of the host's `nodes`."""
        return {
            "name": self.name,
            "endpoint": self.url,
            "secret": self.secret,
            "headers": {
                "CF-Access-Client-Id": self.client_id,
                "CF-Access-Client-Secret": self.client_secret,
            },
        }


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(
        self,
        data: Any,
    ) -> bool:
        return True


class FortressSettingBuild:
    """
    The settings of one node, from `<source>/<key>/` to text.

    The files there hold what the stack cannot know (sources, identities, logs, limits, outside
    secrets as `${NAME}`); everything the stack can work out is written over them.
    `save` writes the text to `<target>/<key>/` on every preview and up.

    """

    SYSTEM: ClassVar[str] = "system.yaml"
    SERVICES: ClassVar[str] = "services.yaml"

    # Per location of a source: the key that says which kind of storage it is
    LOCATIONS: ClassVar[Mapping[str, str]] = {
        "vault": "filesystem",
        "store": "storesystem",
    }

    # The section of services.yaml that each endpoint of a node belongs to
    SECTIONS: ClassVar[Mapping[str, str]] = {
        "mcp": "mcphost",
        "web": "webhost",
    }

    def __init__(
        self,
        key: str,
        source: Path,
        target: Path,
        *,
        region: str,
        team_domain: str,
        users: Mapping[str, str],
    ) -> None:
        self.key: str = key
        self.raw_dir: Path = source / key
        self.rendered_dir: Path = target / key
        self.region: str = region
        self.team_domain: str = team_domain
        self.users: dict[str, str] = dict(users)
        self._system: dict[str, Any] = self._load(self.SYSTEM)
        self._services: dict[str, Any] = self._load(self.SERVICES)

    def _load(
        self,
        name: str,
    ) -> dict[str, Any]:
        _path: Path = self.raw_dir / name
        if not _path.is_file():
            _msg: str = f"Node '{self.key}' lacks {_path}"
            raise FileNotFoundError(_msg)
        # A file of comments only means every default
        _data: Any = yaml.safe_load(_path.read_text(encoding="utf-8")) or {}
        if not isinstance(_data, dict):
            _msg = f"{_path} must be a mapping"
            raise ValueError(_msg)
        return _data

    def save(
        self,
        name: str,
        text: str,
    ) -> str:
        """Write `text` to the node's target folder (owner-only, it holds secrets) and return it."""
        self.rendered_dir.mkdir(parents=True, exist_ok=True)
        _path: Path = self.rendered_dir / name
        _path.touch(mode=0o600)
        _path.write_text(text, encoding="utf-8")
        return text

    def system(
        self,
        *,
        bucket: str | None = None,
    ) -> str:
        """
        `system.yaml`: the node's name, the AWS region of its identities and the bucket of its S3 data.

        An S3 vault or store that leaves them out gets the `bucket` and the region of the stack. The
        prefix is left to the app's own rule, `<kind>/source/<source name>`, as the bucket is the node's.

        """
        _out: dict[str, Any] = copy.deepcopy(self._system)
        _out["node"] = self.key
        for _identity in _out.get("identities") or []:
            if _identity.get("platform") == "aws":
                _identity.setdefault("region", self.region)
        for _source in _out.get("sources") or []:
            for _kind, _discriminator in self.LOCATIONS.items():
                _spec: Any = _source.get(_kind)
                if not isinstance(_spec, dict):
                    continue
                if _spec.get(_discriminator) != "s3":
                    continue
                _spec.setdefault("region", self.region)
                if bucket is not None:
                    _spec.setdefault("bucket", bucket)
        return self._dump(_out, self.SYSTEM)

    def services(
        self,
        *,
        endpoints: Mapping[str, EndpointSetting | None],
        hosts: Mapping[str, str],
        auds: Mapping[str, str],
        secret: str | None = None,
        peers: Sequence[FortressPeerNode] = (),
    ) -> str:
        """
        `services.yaml`: the Access team and people, and per service the port, hosts and audience.

        `endpoints` maps `mcp` / `web` to the node's endpoint, `None` for one it does not have;
        that service is switched off. `hosts` and `auds` hold the public host name and
        Access audience of each endpoint the node has. `secret` is the secret of this node: it is
        set as `node.secret`, and the hosts reach the node with the same secret in `nodes`.
        `peers` are the nodes of other machines, the hosts of this node list them as well.

        """
        _out: dict[str, Any] = copy.deepcopy(self._services)
        _access: dict[str, Any] = dict(_out.get("access") or {})
        _access["team_domain"] = self.team_domain
        _access["users"] = dict(self.users)
        _out["access"] = _access
        for _kind, _endpoint in endpoints.items():
            _section: dict[str, Any] = dict(_out.get(self.SECTIONS[_kind]) or {})
            if _endpoint is None:
                _section["enabled"] = False
            else:
                _section.update(
                    {
                        "port": _endpoint.port,
                        "public_hosts": [hosts[_kind]],
                        "audience": auds[_kind],
                    }
                )
            _out[self.SECTIONS[_kind]] = _section
        if secret is not None:
            self._apply_secret(_out, endpoints, secret, peers)
        return self._dump(_out, self.SERVICES)

    def _apply_secret(
        self,
        out: dict[str, Any],
        endpoints: Mapping[str, EndpointSetting | None],
        secret: str,
        peers: Sequence[FortressPeerNode],
    ) -> None:
        _node: dict[str, Any] = dict(out.get("node") or {})
        _node["secret"] = secret
        out["node"] = _node

        # The node of this machine first, then the nodes of the others
        _host: str = _node.get("host", "127.0.0.1")
        _port: int = _node.get("port", NODE_PORT)
        _local: dict[str, Any] = {
            "name": self.key,
            "endpoint": f"http://{_host}:{_port}",
            "secret": secret,
        }
        _nodes: list[dict[str, Any]] = [_local, *(_p.entry() for _p in peers)]
        for _kind, _endpoint in endpoints.items():
            if _endpoint is not None:
                _section: dict[str, Any] = dict(out[self.SECTIONS[_kind]])
                _section["nodes"] = copy.deepcopy(_nodes)
                out[self.SECTIONS[_kind]] = _section

    def _dump(
        self,
        data: Mapping[str, Any],
        name: str,
    ) -> str:
        _text: str = yaml.dump(
            dict(data),
            Dumper=_Dumper,
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
        )
        return (
            f"# Generated by the fortress module from setting/instances/{self.key}/{name}"
            f" and module.yml; do not edit\n{_text}"
        )

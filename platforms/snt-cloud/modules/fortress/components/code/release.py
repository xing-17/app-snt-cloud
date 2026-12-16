import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import ClassVar

import pulumi
import pulumi_random as random
from pulumi_aws import iam, s3, ssm

from engine.stack import StackComponent, StackFramework

from ..cloudflare.infra import CloudflareUnit
from ..nodes.instance import NodeInstance
from ..setting.model import CodeSetting, EndpointSetting, FortressSetting
from .build import FortressPeerNode, FortressSettingBuild
from .source import CodeArchive, fetch_archive, md5_of

DEPLOY_SCRIPT: Path = Path(__file__).parent / "deploy.sh"


def digest_of(files: Mapping[str, pulumi.Output[str]]) -> pulumi.Output[str]:
    """A digest of the names and text of a node's files, to tell one release of them from another."""
    _names: list[str] = sorted(files)

    def _digest(texts: list[str]) -> str:
        _md5: dict[str, str] = {}
        for _n, _t in zip(_names, texts, strict=True):
            _md5[_n] = hashlib.md5(
                _t.encode(),
                usedforsecurity=False,
            ).hexdigest()

        _encoded: bytes = json.dumps(_md5, sort_keys=True).encode()
        return hashlib.md5(  # change detection, not security
            _encoded,
            usedforsecurity=False,
        ).hexdigest()

    # A hash of a secret is no secret
    # and a release label has to be readable
    return pulumi.Output.unsecret(
        pulumi.Output.all(*[files[_n] for _n in _names]).apply(lambda _t: _digest(list(_t)))
    )


class ReleaseUnit(StackComponent):
    """Renders the settings of every node, and ships them with its own code to each ec2 node that sets `code`."""

    # Hand-written settings in, rendered settings out, one folder per node
    source_dir: ClassVar[Path] = Path(__file__).parent.parent / "setting" / "instances"
    target_dir: ClassVar[Path] = Path(__file__).parent / "instances"

    def __init__(
        self,
        stack: StackFramework,
        setting: FortressSetting,
        cloudflare: CloudflareUnit,
        instances: Mapping[str, NodeInstance],
        name: str = "release",
    ) -> None:
        super().__init__(stack, name)
        self.setting: FortressSetting = setting
        self.files: dict[str, dict[str, pulumi.Output[str]]] = {}
        self.renders: dict[str, FortressSettingBuild] = {}
        self.archives: dict[str, CodeArchive] = {}
        self.code_objects: dict[str, s3.BucketObjectv2] = {}
        self.script_objects: dict[str, s3.BucketObjectv2] = {}
        self.setting_objects: dict[str, list[s3.BucketObjectv2]] = {}
        self.token_objects: dict[str, s3.BucketObjectv2] = {}
        self.read_policies: dict[str, iam.RolePolicy] = {}
        self.deploys: dict[str, ssm.Association] = {}

        self._render_settings(
            setting=setting,
            cloudflare=cloudflare,
            instances=instances,
        )

        # `host: local` and `host: external` nodes
        # copy their folder of components/code/instances by hand
        self._deploy(
            cloudflare=cloudflare,
            instances=instances,
        )

        self.done()

    def _render_settings(
        self,
        setting: FortressSetting,
        cloudflare: CloudflareUnit,
        instances: Mapping[str, NodeInstance],
    ) -> None:
        _users: dict[str, str] = setting.cloudflare.users
        _team: str = setting.cloudflare.team_domain

        # One secret per node, generated once and kept in the stack state so every render carries
        # the same one; the tokens of its hosts are derived from it
        _secrets: dict[str, pulumi.Output[str]] = {}
        for _k in setting.nodes:
            _secrets[_k] = random.RandomBytes(
                f"settings/{_k}/secret",
                length=32,
                opts=self.opts(),
            ).hex

        # The nodes that open their `api`, the hosts of every other node list them
        _api_nodes: list[str] = []
        for _k, _n in setting.nodes.items():
            if _n.api is not None:
                _api_nodes.append(_k)

        # Render the settings for each node
        # base on its configuration and the cloudflare
        for _node_key, _node in setting.nodes.items():
            _render = FortressSettingBuild(
                key=_node_key,
                source=self.source_dir,
                target=self.target_dir,
                region=self.context.region,
                team_domain=_team,
                users=_users,
            )
            self.renders[_node_key] = _render

            # An endpoint the node does not have stays off;
            # the others come from the stack
            _endpoints: dict[str, EndpointSetting | None] = {
                "mcp": _node.mcp,
                "web": _node.web,
            }

            # Determine which endpoints are active for this node
            _live: list[str] = []
            for _k, _e in _endpoints.items():
                if _e is not None:
                    _live.append(_k)

            # Collect the audience values for the live endpoints
            _auds: list[str] = []
            for _k in _live:
                _auds.append(cloudflare.access.apps[f"{_node_key}-{_k}"].aud)

            # Without a host there is nobody to list the other nodes
            _peers: list[str] = [_k for _k in _api_nodes if _k != _node_key] if _live else []
            _peer_values = [
                _v
                for _k in _peers
                for _v in (
                    _secrets[_k],
                    cloudflare.service_tokens[_k].client_id,
                    cloudflare.service_tokens[_k].client_secret,
                )
            ]

            def _build(
                values: list[str],
                render: FortressSettingBuild = _render,
                endpoints: dict[str, EndpointSetting | None] = _endpoints,
                live: list[str] = _live,
                peers: list[str] = _peers,
                hosts: dict[str, str] = cloudflare.hosts[_node_key],
                zone_hosts: dict[str, dict[str, str]] = cloudflare.hosts,
            ) -> str:
                _n: int = len(live)
                _rest: list[str] = values[_n + 1 :]
                _text: str = render.services(
                    endpoints=endpoints,
                    hosts={_k: hosts[_k] for _k in live},
                    auds=dict(zip(live, values[:_n], strict=True)),
                    secret=values[_n],
                    peers=[
                        FortressPeerNode(
                            name=_k,
                            url=f"https://{zone_hosts[_k]['api']}",
                            secret=_rest[3 * _i],
                            client_id=_rest[3 * _i + 1],
                            client_secret=_rest[3 * _i + 2],
                        )
                        for _i, _k in enumerate(peers)
                    ],
                )
                return render.save(render.SERVICES, _text)

            _services: pulumi.Output[str] = pulumi.Output.all(
                *_auds, _secrets[_node_key], *_peer_values
            ).apply(lambda _a, _b=_build: _b(list(_a)))
            _system: pulumi.Output[str] = self._system(instances.get(_node_key), _render)
            self.files[_node_key] = {
                FortressSettingBuild.SYSTEM: _system,
                FortressSettingBuild.SERVICES: _services,
            }
            self.outputs[f"settings/{_node_key}/system"] = pulumi.Output.secret(
                self.files[_node_key][FortressSettingBuild.SYSTEM]
            )
            self.outputs[f"settings/{_node_key}/services"] = pulumi.Output.secret(_services)

    def _system(
        self,
        instance: NodeInstance | None,
        render: FortressSettingBuild,
    ) -> pulumi.Output[str]:
        # A node on ec2 keeps its S3 data in its own bucket
        if instance is None:
            return pulumi.Output.from_input(render.save(render.SYSTEM, render.system()))
        return instance.bucket.bucket.apply(
            lambda _name: render.save(render.SYSTEM, render.system(bucket=_name))
        )

    def _deploy(
        self,
        cloudflare: CloudflareUnit,
        instances: Mapping[str, NodeInstance],
    ) -> None:
        _module_code: str = self.context.module.code
        _bucket_prefix: str = f"modules/{_module_code}"
        _script_md5: str = md5_of(DEPLOY_SCRIPT)
        _fetched: dict[tuple[str, str], CodeArchive] = {}

        for _key, _node in instances.items():
            conf: CodeSetting | None = self.setting.nodes[_key].code
            if conf is None:
                continue

            # Pulumi resource name and output prefix are the same: code/<module>/<node>[/<kind>]
            _pair: str = f"code/{_module_code}/{_key}"

            # Code and script go in the node's own bucket of the `storage` module
            # Only looked up for nodes with `code`, so the others need no `storage`
            _upstream = self.stack.upstream("storage")
            _bucket_name = _upstream.require(f"bucket/{conf.bucket_key}/name")
            _bucket_arn = _upstream.require(f"bucket/{conf.bucket_key}/arn")

            # Nodes on the same repository and ref share one fetch
            if (conf.repo, conf.ref) not in _fetched:
                _fetched[(conf.repo, conf.ref)] = fetch_archive(url=conf.repo, ref=conf.ref)
            _archive: CodeArchive = _fetched[(conf.repo, conf.ref)]
            self.archives[_key] = _archive
            _code_object_key: str = f"{_bucket_prefix}/code/{_key}/{_archive.repo}.tar.gz"
            _script_object_key: str = f"{_bucket_prefix}/deploy/{_key}/deploy.sh"

            self.code_objects[_key] = s3.BucketObjectv2(
                f"{_pair}/archive",
                bucket=_bucket_name,
                key=_code_object_key,
                source=pulumi.FileAsset(str(_archive.path)),
                source_hash=_archive.md5,
                tags={
                    "resource_name": _code_object_key,
                    "resource_key": _key,
                },
                opts=self.opts(),
            )
            self.script_objects[_key] = s3.BucketObjectv2(
                f"{_pair}/script",
                bucket=_bucket_name,
                key=_script_object_key,
                source=pulumi.FileAsset(str(DEPLOY_SCRIPT)),
                source_hash=_script_md5,
                tags={
                    "resource_name": _script_object_key,
                    "resource_key": _key,
                },
                opts=self.opts(),
            )

            # The node's own settings: file name -> text
            _files: Mapping[str, pulumi.Output[str]] = self.files[_key]
            _names: list[str] = sorted(_files)
            _setting_keys: list[str] = [f"{_bucket_prefix}/setting/{_key}/{_n}" for _n in _names]
            _token_key: str = f"{_bucket_prefix}/token/{_key}"

            # Secrets: encrypted at rest, and only this node's role reads them
            self.setting_objects[_key] = [
                s3.BucketObjectv2(
                    f"setting/{_key}/{_n}",
                    bucket=_bucket_name,
                    key=_object_key,
                    content=pulumi.Output.secret(_files[_n]),
                    server_side_encryption="AES256",
                    tags={
                        "resource_name": _object_key,
                        "resource_key": _key,
                    },
                    opts=self.opts(),
                )
                for _n, _object_key in zip(_names, _setting_keys, strict=True)
            ]
            self.token_objects[_key] = s3.BucketObjectv2(
                f"token/{_key}",
                bucket=_bucket_name,
                key=_token_key,
                content=cloudflare.tokens[_key],
                server_side_encryption="AES256",
                tags={
                    "resource_name": _token_key,
                    "resource_key": _key,
                },
                opts=self.opts(),
            )

            # The secrets stay in SSM; the version tells a changed parameter, so the deploy reruns
            _env_name: str = self.setting.nodes[_key].instance.env_parameter  # type: ignore[union-attr]
            _env = ssm.get_parameter_output(
                name=_env_name,
                with_decryption=False,
                opts=pulumi.InvokeOutputOptions(provider=self.stack.provider),
            )
            _env_arn: str = (
                f"arn:aws:ssm:{self.context.region}:{self.context.account_id}:parameter{_env_name}"
            )

            _release = digest_of(
                {
                    **_files,
                    "cloudflared.token": cloudflare.tokens[_key],
                    "env.version": _env.version.apply(str),
                }
            ).apply(lambda _d, _s=_archive.sha: f"{_s[:12]}.{_script_md5[:8]}.{_d[:8]}")

            # The node reads only what this module puts under its prefix, and its own env parameter
            self.read_policies[_key] = iam.RolePolicy(
                f"{_pair}/read",
                name=f"{_node.node_name}-code-read",
                role=_node.node_role.name,
                policy=_bucket_arn.apply(
                    lambda _arn, _p=_env_arn: json.dumps(
                        {
                            "Version": "2012-10-17",
                            "Statement": [
                                {
                                    "Effect": "Allow",
                                    "Action": "s3:GetObject",
                                    "Resource": f"{_arn}/{_bucket_prefix}/*",
                                },
                                {
                                    "Effect": "Allow",
                                    "Action": "ssm:GetParameter",
                                    "Resource": _p,
                                },
                            ],
                        }
                    )
                ),
                opts=self.opts(),
            )

            # The command carries the release label,
            # so a new commit, script, setting or token updates the association,
            # and SSM applies an updated association right away
            _command = pulumi.Output.all(_bucket_name, _release).apply(
                lambda _a, _keys=_setting_keys, _token=_token_key, _pn=_env_name, _c=conf, _sk=_script_object_key, _ck=_code_object_key: (
                    "\n".join(
                        [
                            "set -eu",
                            f"export AWS_DEFAULT_REGION={self.context.region}",
                            f'export EXTRAS="{" ".join(_c.extras)}"',
                            f'export SETTING_URIS="{" ".join(f"s3://{_a[0]}/{_k}" for _k in _keys)}"',
                            f'export TOKEN_URI="s3://{_a[0]}/{_token}"',
                            f'export ENV_PARAMETER="{_pn}"',
                            f"aws s3 cp s3://{_a[0]}/{_sk} /tmp/fortress-deploy.sh"
                            " --only-show-errors",
                            f"bash /tmp/fortress-deploy.sh s3://{_a[0]}/{_ck} {_a[1]}",
                        ]
                    )
                )
            )
            self.deploys[_key] = ssm.Association(
                f"{_pair}/deploy",
                association_name=f"{_node.node_name}-deploy",
                name="AWS-RunShellScript",
                targets=[
                    ssm.AssociationTargetArgs(
                        key="InstanceIds",
                        values=[_node.instance.id],
                    )
                ],
                parameters={
                    "commands": _command,
                    "executionTimeout": "1800",
                },
                wait_for_success_timeout_seconds=1800,
                opts=self.opts(
                    depends_on=[
                        self.code_objects[_key],
                        self.script_objects[_key],
                        *self.setting_objects[_key],
                        self.token_objects[_key],
                        self.read_policies[_key],
                        _node.node_role_ssm,
                    ]
                ),
            )
            self.outputs[f"{_pair}/release"] = _release
            self.outputs[f"{_pair}/sha"] = _archive.sha
            self.outputs[f"{_pair}/archive"] = _bucket_name.apply(
                lambda _name, _ck=_code_object_key: f"s3://{_name}/{_ck}"
            )
            pulumi.log.info(f"Code '{_archive.repo}' {_archive.sha[:12]} of node '{_key}' OK")

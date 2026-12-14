import hashlib
import json
from pathlib import Path
from typing import Any

import pulumi
from pulumi_aws import iam, s3, ssm

from engine.stack import StackComponent, StackFramework

from ..node.infra import NodeUnit
from .source import CodeArchive, fetch_archive, md5_of

DEPLOY_SCRIPT: Path = Path(__file__).parent / "deploy.sh"


def find_settings(
    path: Path,
) -> list[Path]:
    """The yaml files directly in a node's settings directory; none when it is missing."""
    if not path.is_dir():
        return []
    _results: list[Path] = []
    for _p in path.iterdir():
        if _p.suffix in (".yaml", ".yml") and _p.is_file():
            _results.append(_p)
    return sorted(_results)


class CodeUnit(StackComponent):
    """
    The latest source of the Fortress repository and the settings of every node, put on them.

    On every run it fetches the current commit of `ref`, packs it and uploads it once to the
    infra bucket together with `deploy.sh`. Each node also gets the yaml files in its own folder,
    `NodeUnit.home` (`components/node/instances/<node key>/`). An SSM association per node then
    runs the script on it: it creates the user, installs uv, unpacks the code, replaces the settings, runs
    `uv sync` and restarts the service. The association changes with the commit, the script or
    the node's settings, so any of them is rolled out by the next `pulumi up`, and a change to
    one node's settings leaves the others alone.

    """

    def __init__(
        self,
        stack: StackFramework,
        nodes: list[NodeUnit],
        name: str = "code",
    ) -> None:
        super().__init__(stack, name)
        self.code_key: str = "fortress"
        self.conf: dict[str, Any] = self.context.get_resources(["code", "github", self.code_key])
        _prefix: str = self.conf["prefix"].strip("/")
        _extras: list[str] = list(self.conf.get("extras", []))

        # Put code in {{account}}'s infra bucket
        _upstream = stack.upstream("storage")
        _bucket_key: str = self.conf["bucket"]
        _bucket_name = _upstream.require(f"bucket/{_bucket_key}/name")
        _bucket_arn = _upstream.require(f"bucket/{_bucket_key}/arn")

        # Fetch the latest archive of the repository and prepare the deploy script
        self.archive: CodeArchive = fetch_archive(
            url=self.conf["repo"],
            ref=self.conf["ref"],
        )
        _script_md5: str = md5_of(DEPLOY_SCRIPT)
        _code_object_key: str = f"{_prefix}/code/{self.archive.repo}.tar.gz"
        _script_object_key: str = f"{_prefix}/deploy/deploy.sh"

        # Pulumi resource name and
        # output prefix are the same: code/<key>[/<kind>]
        _code: str = f"code/{self.code_key}"
        self.code_object = s3.BucketObjectv2(
            f"{_code}/archive",
            bucket=_bucket_name,
            key=_code_object_key,
            source=pulumi.FileAsset(str(self.archive.path)),
            source_hash=self.archive.md5,
            tags={
                "resource_name": _code_object_key,
                "resource_key": self.code_key,
            },
            opts=self.opts(),
        )
        self.script_object = s3.BucketObjectv2(
            f"{_code}/script",
            bucket=_bucket_name,
            key=_script_object_key,
            source=pulumi.FileAsset(str(DEPLOY_SCRIPT)),
            source_hash=_script_md5,
            tags={
                "resource_name": _script_object_key,
                "resource_key": self.code_key,
            },
            opts=self.opts(),
        )

        self.setting_objects: dict[str, list[s3.BucketObjectv2]] = {}
        self.read_policies: dict[str, iam.RolePolicy] = {}
        self.deploys: dict[str, ssm.Association] = {}
        for _node in nodes:
            _key: str = _node.node_key
            _pair: str = f"{_code}/{_key}"

            # The node's own settings: file name -> md5
            _dir: Path = _node.home
            _files: list[Path] = find_settings(_dir)
            if not _files:
                pulumi.log.warn(f"No settings (*.yaml) in {_dir}: node '{_key}' will not start")

            _setting_md5: dict[str, str] = {_p.name: md5_of(_p) for _p in _files}
            _setting_digest: str = hashlib.md5(  # noqa: S324  # change detection, not security
                json.dumps(
                    _setting_md5,
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            _release: str = f"{self.archive.sha[:12]}.{_script_md5[:8]}.{_setting_digest[:8]}"
            _setting_keys: list[str] = [f"{_prefix}/setting/{_key}/{_n}" for _n in _setting_md5]

            # Secrets: encrypted at rest, and only this node's role reads them
            self.setting_objects[_key] = [
                s3.BucketObjectv2(
                    f"setting/{_key}/{_file.name}",
                    bucket=_bucket_name,
                    key=_object_key,
                    source=pulumi.FileAsset(str(_file)),
                    source_hash=_setting_md5[_file.name],
                    server_side_encryption="AES256",
                    tags={
                        "resource_name": _object_key,
                        "resource_key": _key,
                    },
                    opts=self.opts(),
                )
                for _file, _object_key in zip(_files, _setting_keys, strict=True)
            ]

            # The node reads only what this module puts under its prefix
            self.read_policies[_key] = iam.RolePolicy(
                f"{_pair}/read",
                name=f"{_node.node_name}-code-read",
                role=_node.node_role.name,
                policy=_bucket_arn.apply(
                    lambda _arn: json.dumps(
                        {
                            "Version": "2012-10-17",
                            "Statement": [
                                {
                                    "Effect": "Allow",
                                    "Action": "s3:GetObject",
                                    "Resource": f"{_arn}/{_prefix}/*",
                                }
                            ],
                        }
                    )
                ),
                opts=self.opts(),
            )

            # The command carries the release label,
            # so a new commit, script or setting updates the association,
            # and SSM applies an updated association right away
            _command = _bucket_name.apply(
                lambda _name, _keys=_setting_keys, _label=_release: "\n".join(
                    [
                        "set -eu",
                        f"export AWS_DEFAULT_REGION={self.context.region}",
                        f'export EXTRAS="{" ".join(_extras)}"',
                        f'export SETTING_URIS="{" ".join(f"s3://{_name}/{_k}" for _k in _keys)}"',
                        f"aws s3 cp s3://{_name}/{_script_object_key} /tmp/fortress-deploy.sh"
                        " --only-show-errors",
                        f"bash /tmp/fortress-deploy.sh s3://{_name}/{_code_object_key} {_label}",
                    ]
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
                        self.code_object,
                        self.script_object,
                        *self.setting_objects[_key],
                        self.read_policies[_key],
                        _node.node_role_ssm,
                    ]
                ),
            )
            self.outputs[f"{_pair}/release"] = _release

        self.outputs[f"{_code}/sha"] = self.archive.sha
        self.outputs[f"{_code}/archive"] = _bucket_name.apply(
            lambda _name: f"s3://{_name}/{_code_object_key}"
        )
        pulumi.log.info(f"Code '{self.archive.repo}' {self.archive.sha[:12]} OK")

        self.done()

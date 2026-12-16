import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pulumi
import pytest
import yaml
from fortress.components.code.release import ReleaseUnit
from fortress.components.code.source import CodeArchive
from fortress.module import Stack

from engine.stack.testing import StackTestCase

_OBJECT = "aws:s3/bucketObjectv2:BucketObjectv2"
_POLICY = "aws:iam/rolePolicy:RolePolicy"
_ASSOCIATION = "aws:ssm/association:Association"

_VPC = "organization/vpc/snt-prod-vpc-stack"
_STORAGE = "organization/storage/snt-prod-storage-stack"
_BUCKET = "infra-bucket"
_PREFIX = "modules/fortress"

_RESOURCES: dict[str, Any] = {
    "fortress": {
        "cloudflare": {
            "account_id": "a" * 32,
            "zone_id": "b" * 32,
            "zone": "example.com",
            "team_domain": "team.cloudflareaccess.com",
            "users": {"x-xing": "x.xing@example.com"},
            "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
        },
        "nodes": {
            "snt": {
                "host": "ec2",
                "tunnel": "snt-tunnel",
                "instance": {
                    "vpc_key": "main",
                    "subnet_key": "public-a",
                    "instance_type": "t3.small",
                    "volume_size": 30,
                    "ami_parameter": "/aws/service/ami/test",
                    "env_parameter": "/fortress/snt/env",
                },
                "mcp": {"host": "snt-mcp", "port": 8801},
                "web": {"host": "snt-web", "port": 8802},
                "code": {
                    "repo": "https://github.com/owner/app",
                    "ref": "main",
                    "bucket_key": "infra",
                    "extras": ["mcphost", "aws"],
                },
            },
            "home": {
                "host": "local",
                "tunnel": "home-tunnel",
                "mcp": {"host": "home-mcp", "port": 8811},
            },
        },
    },
}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")

    # The mocked engine returns no token, and nothing may touch the network
    monkeypatch.setattr(
        "fortress.components.cloudflare.infra.get_zero_trust_tunnel_cloudflared_token_output",
        lambda **kw: SimpleNamespace(
            token=pulumi.Output.from_input(kw["tunnel_id"]).apply(lambda _i: f"tok-{_i}")
        ),
    )
    _tarball: Path = tmp_path / "app.tar.gz"
    _tarball.write_bytes(b"archive")
    monkeypatch.setattr(
        "fortress.components.code.release.fetch_archive",
        lambda url, ref: CodeArchive(repo="app", sha="f" * 40, path=_tarball, md5="0" * 32),
    )

    # Hand-written bases of the node settings (folders come from the shared conftest)
    _base: Path = ReleaseUnit.source_dir
    (_base / "snt" / "system.yaml").write_text("alias: snt\n")
    (_base / "snt" / "services.yaml").write_text(
        "node:\n  host: 127.0.0.1\n  port: 8800\nmcphost:\n  nodes:\n    - endpoint: http://127.0.0.1:8800\n"
    )


class _ReleaseCase(StackTestCase):
    module = "fortress"
    resources = _RESOURCES
    upstream_modules = ("vpc", "storage")
    stack_references = {
        _VPC: {
            "vpc/main/id": "vpc-1",
            "vpc/main/subnet/public-a/id": "subnet-1",
        },
        _STORAGE: {
            "bucket/infra/name": _BUCKET,
            "bucket/infra/arn": f"arn:aws:s3:::{_BUCKET}",
        },
    }


class TestSettingsRender(_ReleaseCase):
    def _services(self, node: str) -> dict[str, Any]:
        _stack = self.build(Stack)
        return yaml.safe_load(self.resolve(_stack.release.files[node]["services.yaml"]))

    def test_every_node_gets_both_files(self):
        _stack = self.build(Stack)
        assert sorted(_stack.release.files) == ["home", "snt"]
        for _files in _stack.release.files.values():
            assert sorted(_files) == ["services.yaml", "system.yaml"]

    def test_system_gets_node_name(self):
        _stack = self.build(Stack)
        _system = yaml.safe_load(self.resolve(_stack.release.files["snt"]["system.yaml"]))
        assert _system["node"] == "snt"
        assert _system["alias"] == "snt"

    def test_services_get_entrance_of_the_node(self):
        _services = self._services("snt")
        assert _services["access"]["team_domain"] == "team.cloudflareaccess.com"
        assert _services["access"]["users"] == {"x-xing": "x.xing@example.com"}
        assert _services["mcphost"]["port"] == 8801
        assert _services["mcphost"]["public_hosts"] == ["snt-mcp.example.com"]
        assert _services["webhost"]["port"] == 8802
        assert _services["webhost"]["public_hosts"] == ["snt-web.example.com"]
        # The stack generates the secret of the node, and the host's entry for the node carries it
        _secret = _services["node"]["secret"]
        assert _secret
        assert _services["mcphost"]["nodes"] == [
            {"name": "snt", "endpoint": "http://127.0.0.1:8800", "secret": _secret}
        ]
        assert _services["webhost"]["nodes"] == _services["mcphost"]["nodes"]

    def test_endpoint_the_node_lacks_is_disabled(self):
        _services = self._services("home")
        assert _services["webhost"] == {"enabled": False}
        assert _services["mcphost"]["public_hosts"] == ["home-mcp.example.com"]

    def test_files_are_exported_as_secrets(self):
        _stack = self.build(Stack)
        assert "settings/snt/system" in _stack.outputs
        assert "settings/snt/services" in _stack.outputs


class TestCodeDeploy(_ReleaseCase):
    def test_only_ec2_nodes_get_a_deployment(self):
        _stack = self.build(Stack)
        assert sorted(_stack.release.deploys) == ["snt"]
        assert [_r.name for _r in self.resources_of(_ASSOCIATION)] == ["code/fortress/snt/deploy"]

    def test_archive_and_script_are_staged_in_the_infra_bucket(self):
        self.build(Stack)
        _archive = self.resource("code/fortress/snt/archive", _OBJECT).inputs
        _script = self.resource("code/fortress/snt/script", _OBJECT).inputs
        assert _archive["bucket"] == _BUCKET
        assert _archive["key"] == f"{_PREFIX}/code/snt/app.tar.gz"
        assert _script["key"] == f"{_PREFIX}/deploy/snt/deploy.sh"

    def test_settings_and_token_are_encrypted_objects(self):
        self.build(Stack)
        for _name, _key in (
            ("setting/snt/services.yaml", f"{_PREFIX}/setting/snt/services.yaml"),
            ("setting/snt/system.yaml", f"{_PREFIX}/setting/snt/system.yaml"),
            ("token/snt", f"{_PREFIX}/token/snt"),
        ):
            _inputs = self.resource(_name, _OBJECT).inputs
            assert _inputs["key"] == _key
            assert _inputs["serverSideEncryption"] == "AES256"

    def test_node_reads_only_the_prefix(self):
        self.build(Stack)
        _inputs = self.resource("code/fortress/snt/read", _POLICY).inputs
        _statement = json.loads(_inputs["policy"])["Statement"][0]
        assert _statement["Action"] == "s3:GetObject"
        assert _statement["Resource"] == f"arn:aws:s3:::{_BUCKET}/{_PREFIX}/*"
        _env = json.loads(_inputs["policy"])["Statement"][1]
        assert _env["Action"] == "ssm:GetParameter"
        assert _env["Resource"].endswith(":parameter/fortress/snt/env")
        assert _inputs["role"] == "snt-prod-fortress-snt-role"

    def test_command_hands_everything_to_the_deploy_script(self):
        self.build(Stack)
        _inputs = self.resource("code/fortress/snt/deploy", _ASSOCIATION).inputs
        _command: str = _inputs["parameters"]["commands"]
        assert 'export EXTRAS="mcphost aws"' in _command
        assert f"s3://{_BUCKET}/{_PREFIX}/setting/snt/system.yaml" in _command
        assert f"s3://{_BUCKET}/{_PREFIX}/setting/snt/services.yaml" in _command
        assert f'export TOKEN_URI="s3://{_BUCKET}/{_PREFIX}/token/snt"' in _command
        assert 'export ENV_PARAMETER="/fortress/snt/env"' in _command
        assert f"s3://{_BUCKET}/{_PREFIX}/code/snt/app.tar.gz" in _command
        assert _inputs["targets"][0]["key"] == "InstanceIds"

    def test_release_label_starts_with_the_commit(self):
        _stack = self.build(Stack)
        assert self.resolve(_stack.release.outputs["code/fortress/snt/release"]).startswith(
            "f" * 12 + "."
        )

    def test_no_code_setting_deploys_nothing(self):
        _res = copy.deepcopy(_RESOURCES)
        del _res["fortress"]["nodes"]["snt"]["code"]
        _stack = self.build(Stack, context=self.make_context(resources=_res))
        assert _stack.release.archives == {}
        assert self.resources_of(_ASSOCIATION) == []
        assert sorted(_stack.release.files) == ["home", "snt"]

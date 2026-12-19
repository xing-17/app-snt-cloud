from pathlib import Path

import pytest
import yaml
from fortress.components.code.build import FortressPeerNode, FortressSettingBuild
from fortress.components.setting.model import EndpointSetting


def _render(root: Path, key: str = "main") -> FortressSettingBuild:
    return FortressSettingBuild(
        key,
        root / "setting",
        root / "code",
        region="ap-southeast-2",
        team_domain="team.cloudflareaccess.com",
        users={"a": "a@example.com"},
    )


def _raw(root: Path, key: str = "main") -> None:
    (root / "setting" / key).mkdir(parents=True)
    (root / "setting" / key / "system.yaml").write_text(
        "alias: x\nidentities:\n  - {name: i, platform: aws}\n"
    )
    (root / "setting" / key / "services.yaml").write_text("machine:\n  enabled: true\n")


class TestFortressSettingBuild:
    def test_missing_setting_file_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="system.yaml"):
            _render(tmp_path)

    def test_file_of_comments_means_defaults(self, tmp_path: Path) -> None:
        _raw(tmp_path)
        (tmp_path / "setting" / "main" / "services.yaml").write_text("# nothing\n")
        _services = yaml.safe_load(
            _render(tmp_path).services(endpoints={"mcp": None, "web": None}, hosts={}, auds={})
        )
        assert _services["mcphost"] == {"enabled": False}

    def test_system_gets_node_and_region(self, tmp_path: Path) -> None:
        _raw(tmp_path)
        _system = yaml.safe_load(_render(tmp_path).system())
        assert _system["node"] == "main"
        assert _system["identities"][0]["region"] == "ap-southeast-2"

    def test_s3_vaults_get_bucket_and_region(self, tmp_path: Path) -> None:
        _raw(tmp_path)
        (tmp_path / "setting" / "main" / "system.yaml").write_text(
            "vaults:\n"
            "  - name: cloud\n"
            "    filesystem: s3\n"
            "    prefix: mine\n"
            "    sources:\n"
            "      - {name: src, provider: abs}\n"
            "  - name: own\n"
            "    filesystem: s3\n"
            "    bucket: other-bucket\n"
            "    region: us-east-1\n"
            "  - name: loc\n"
            "    filesystem: local\n"
            "    path: ./local/vault\n"
        )
        _system = yaml.safe_load(_render(tmp_path).system(bucket="data-bucket"))
        _cloud, _own, _loc = _system["vaults"]
        assert _cloud["bucket"] == "data-bucket"
        assert _cloud["region"] == "ap-southeast-2"
        assert _cloud["prefix"] == "mine"
        assert _cloud["sources"] == [{"name": "src", "provider": "abs"}]
        assert (_own["bucket"], _own["region"]) == ("other-bucket", "us-east-1")
        assert _loc == {"name": "loc", "filesystem": "local", "path": "./local/vault"}

    def test_top_level_sources_are_rejected(self, tmp_path: Path) -> None:
        _raw(tmp_path)
        (tmp_path / "setting" / "main" / "system.yaml").write_text(
            "sources:\n  - {name: src, provider: abs}\n"
        )
        with pytest.raises(ValueError, match="vaults"):
            _render(tmp_path).system()

    def test_services_get_endpoints_and_access(self, tmp_path: Path) -> None:
        _raw(tmp_path)
        _services = yaml.safe_load(
            _render(tmp_path).services(
                endpoints={"mcp": EndpointSetting(host="m", port=9000), "web": None},
                hosts={"mcp": "m.example.com"},
                auds={"mcp": "aud"},
            )
        )
        assert _services["machine"] == {"enabled": True}
        assert _services["access"]["users"] == {"a": "a@example.com"}
        assert _services["mcphost"] == {
            "port": 9000,
            "public_hosts": ["m.example.com"],
            "audience": "aud",
        }
        assert _services["webhost"] == {"enabled": False}

    def test_secret_reaches_the_node_and_the_hosts_with_the_peers_after_it(
        self, tmp_path: Path
    ) -> None:
        _raw(tmp_path)
        _services = yaml.safe_load(
            _render(tmp_path).services(
                endpoints={
                    "mcp": EndpointSetting(host="m", port=9000),
                    "web": None,
                },
                hosts={"mcp": "m.example.com"},
                auds={"mcp": "a"},
                secret="s1",  # noqa: S106
                peers=[FortressPeerNode("far", "https://far.example.com", "s2", "cid", "csec")],
            )
        )
        assert _services["node"]["secret"] == "s1"  # noqa: S105
        assert _services["mcphost"]["nodes"] == [
            {"name": "main", "endpoint": "http://127.0.0.1:8800", "secret": "s1"},
            {
                "name": "far",
                "endpoint": "https://far.example.com",
                "secret": "s2",
                "headers": {"CF-Access-Client-Id": "cid", "CF-Access-Client-Secret": "csec"},
            },
        ]
        # A host that is off has no nodes to list
        assert _services["webhost"] == {"enabled": False}

    def test_node_without_hosts_still_gets_its_secret(self, tmp_path: Path) -> None:
        _raw(tmp_path)
        _services = yaml.safe_load(
            _render(tmp_path).services(
                endpoints={"mcp": None, "web": None},
                hosts={},
                auds={},
                secret="s1",  # noqa: S106
            )
        )
        assert _services["node"]["secret"] == "s1"  # noqa: S105
        assert _services["mcphost"] == {"enabled": False}
        assert _services["webhost"] == {"enabled": False}

    def test_save_writes_owner_only_file_in_the_target_folder(self, tmp_path: Path) -> None:
        _raw(tmp_path)
        _r = _render(tmp_path)
        assert _r.raw_dir == tmp_path / "setting" / "main"
        assert _r.rendered_dir == tmp_path / "code" / "main"
        _r.save("system.yaml", "a: 1\n")
        _file = tmp_path / "code" / "main" / "system.yaml"
        assert _file.read_text() == "a: 1\n"
        assert _file.stat().st_mode & 0o777 == 0o600

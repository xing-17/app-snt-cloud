from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import ValidationError

from vpn.components.cliffways.instance._errors import CliffwayInstanceError
from vpn.components.cliffways.instance.instance import CliffwayInstance

_SEED_KEY = "CLIFFWAY_SEED"
_IP = "203.0.113.7"


def _conf(**overrides) -> dict:
    _base = {
        "name": "vpn-sg",
        "region": "ap-southeast-1",
        "availability_zone": "ap-southeast-1a",
    }
    return {**_base, **overrides}


def _make(**overrides) -> CliffwayInstance:
    return CliffwayInstance.from_dict(_conf(**overrides))


@pytest.fixture(autouse=True)
def _seed(monkeypatch):
    monkeypatch.setenv(_SEED_KEY, "test-seed")


class TestFromDict:
    def test_applies_defaults(self):
        _m = _make()
        assert _m.blueprint_id == "ubuntu_24_04"
        assert _m.bundle_id == "nano_3_0"
        assert _m.port == 443
        assert _m.ssh is False
        assert _m.reality_server == "www.microsoft.com"
        assert _m.activate is True
        assert _m.user == "default"

    def test_overrides_defaults(self):
        _m = _make(port=8443, ssh=True, activate=False, reality_server="www.apple.com")
        assert (_m.port, _m.ssh, _m.activate, _m.reality_server) == (
            8443,
            True,
            False,
            "www.apple.com",
        )

    def test_accepts_any_mapping(self):
        assert CliffwayInstance.from_dict(_conf()).name == "vpn-sg"

    @pytest.mark.parametrize("key", ["name", "region", "availability_zone"])
    def test_missing_required_field_is_rejected(self, key: str):
        _data = _conf()
        del _data[key]
        with pytest.raises(ValidationError, match=key):
            CliffwayInstance.from_dict(_data)

    def test_unknown_field_is_rejected(self):
        with pytest.raises(ValidationError):
            _make(unknown="x")

    @pytest.mark.parametrize(
        "overrides",
        [
            {"name": ""},
            {"region": "singapore"},
            {"region": "ap-southeast-1a"},
            {"availability_zone": "ap-southeast-1"},
            {"blueprint_id": ""},
            {"bundle_id": ""},
            {"port": 0},
            {"port": 65536},
        ],
    )
    def test_invalid_value_is_rejected(self, overrides: dict):
        with pytest.raises(ValidationError):
            _make(**overrides)

    @pytest.mark.parametrize("port", [1, 65535])
    def test_port_bounds_are_accepted(self, port: int):
        assert _make(port=port).port == port

    def test_model_is_frozen(self):
        with pytest.raises(ValidationError):
            _make().port = 8443


class TestDerivedNames:
    def test_static_ip_name(self):
        assert _make(name="vpn-sg").static_ip_name == "vpn-sg-ip"

    def test_open_ports_without_ssh(self):
        assert _make(port=8443).open_ports == [8443]

    def test_open_ports_with_ssh(self):
        assert _make(port=8443, ssh=True).open_ports == [8443, 22]


class TestSeed:
    def test_reads_env_var(self, monkeypatch):
        monkeypatch.setenv(_SEED_KEY, "abc")
        assert _make().seed == "abc"

    def test_unset_raises(self, monkeypatch):
        monkeypatch.delenv(_SEED_KEY)
        with pytest.raises(CliffwayInstanceError, match=_SEED_KEY):
            _ = _make().seed

    def test_empty_raises(self, monkeypatch):
        monkeypatch.setenv(_SEED_KEY, "")
        with pytest.raises(CliffwayInstanceError, match=_SEED_KEY):
            _ = _make().seed


class TestCredential:
    def test_is_stable_for_same_seed_and_name(self):
        assert _make().credential.uuid == _make().credential.uuid

    def test_differs_per_name(self):
        assert _make(name="a").credential.uuid != _make(name="b").credential.uuid

    def test_differs_per_seed(self, monkeypatch):
        _first = _make().credential.uuid
        monkeypatch.setenv(_SEED_KEY, "other-seed")
        assert _make().credential.uuid != _first

    def test_is_cached(self):
        _m = _make()
        assert _m.credential is _m.credential

    def test_missing_seed_raises(self, monkeypatch):
        monkeypatch.delenv(_SEED_KEY)
        with pytest.raises(CliffwayInstanceError):
            instance = _make()
            _ = instance.credential


class TestXrayConfig:
    def test_inbound_listens_on_port(self):
        assert _make(port=8443).xray_config["inbounds"][0]["port"] == 8443

    def test_client_uses_credential_uuid_and_vision_flow(self):
        _m = _make()
        _client = _m.xray_config["inbounds"][0]["settings"]["clients"][0]
        assert _client == {"id": _m.credential.uuid, "flow": "xtls-rprx-vision"}

    def test_reality_settings(self):
        _m = _make(reality_server="www.apple.com")
        _stream = _m.xray_config["inbounds"][0]["streamSettings"]
        assert _stream["network"] == "tcp"
        assert _stream["security"] == "reality"
        assert _stream["realitySettings"] == {
            "dest": "www.apple.com:443",
            "serverNames": ["www.apple.com"],
            "privateKey": _m.credential.private_key,
            "shortIds": [_m.credential.short_id],
        }

    def test_outbound_is_freedom(self):
        assert _make().xray_config["outbounds"] == [{"protocol": "freedom"}]

    def test_is_cached(self):
        _m = _make()
        assert _m.xray_config is _m.xray_config


class TestUserData:
    def test_placeholder_is_replaced_with_config_json(self):
        _m = _make()
        assert _m.xray_config_key not in _m.user_data
        assert json.dumps(_m.xray_config, indent=2) in _m.user_data

    def test_keeps_the_rest_of_the_template(self):
        _template = _make().template_path.read_text()
        _prefix, _suffix = _template.split(_make().xray_config_key)
        _data = _make().user_data
        assert _data.startswith(_prefix)
        assert _data.endswith(_suffix)

    def test_embeds_private_key(self):
        _m = _make()
        assert _m.credential.private_key in _m.user_data

    def test_template_file_exists(self):
        assert _make().template_path.is_file()
        assert _make().template_path.name == _make().template_file


class TestGetLink:
    def test_is_a_vless_link_to_ip_and_port(self):
        _m = _make(port=8443)
        _url = urlsplit(_m.get_link(_IP))
        assert _url.scheme == "vless"
        assert _url.username == _m.credential.uuid
        assert _url.hostname == _IP
        assert _url.port == 8443

    def test_fragment_is_the_name(self):
        assert urlsplit(_make(name="vpn-sg").get_link(_IP)).fragment == "vpn-sg"

    def test_query_carries_reality_parameters(self):
        _m = _make(reality_server="www.apple.com")
        _query = {k: v[0] for k, v in parse_qs(urlsplit(_m.get_link(_IP)).query).items()}
        assert _query == {
            "encryption": "none",
            "flow": "xtls-rprx-vision",
            "security": "reality",
            "sni": "www.apple.com",
            "fp": "chrome",
            "pbk": _m.credential.public_key,
            "sid": _m.credential.short_id,
            "type": "tcp",
        }

    def test_host_is_the_ip_not_the_sni(self):
        _m = _make(reality_server="www.apple.com")
        assert "@www.apple.com" not in _m.get_link(_IP)

    def test_never_exposes_private_key(self):
        _m = _make()
        assert _m.credential.private_key not in _m.get_link(_IP)

    def test_different_ip_gives_different_link(self):
        _m = _make()
        assert _m.get_link("203.0.113.7") != _m.get_link("203.0.113.8")

import base64
import hashlib
import hmac
import re
import uuid

import pytest

from vpn.components.cliffways.instance.credential import CliffwayCredential

_B64URL = re.compile(r"^[A-Za-z0-9_-]+$")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class TestCliffwayCredential:
    def test_same_inputs_give_same_credential(self):
        _a = CliffwayCredential("seed", "vpn")
        _b = CliffwayCredential("seed", "vpn")
        assert (_a.uuid, _a.short_id, _a.private_key, _a.public_key) == (
            _b.uuid,
            _b.short_id,
            _b.private_key,
            _b.public_key,
        )

    @pytest.mark.parametrize(
        ("seed", "name"),
        [("other-seed", "vpn"), ("seed", "other-vpn")],
    )
    def test_other_inputs_give_other_credential(self, seed: str, name: str):
        _base = CliffwayCredential("seed", "vpn")
        _other = CliffwayCredential(seed, name)
        assert _other.uuid != _base.uuid
        assert _other.short_id != _base.short_id
        assert _other.private_key != _base.private_key
        assert _other.public_key != _base.public_key

    def test_uuid_is_valid_version_4(self):
        _parsed = uuid.UUID(CliffwayCredential("seed", "vpn").uuid)
        assert _parsed.version == 4
        assert _parsed.variant == uuid.RFC_4122

    def test_short_id_is_16_hex_chars(self):
        assert re.fullmatch(r"[0-9a-f]{16}", CliffwayCredential("seed", "vpn").short_id)

    @pytest.mark.parametrize("attr", ["private_key", "public_key"])
    def test_keys_are_unpadded_urlsafe_base64_of_32_bytes(self, attr: str):
        _value = getattr(CliffwayCredential("seed", "vpn"), attr)
        assert _B64URL.match(_value)
        assert len(_b64decode(_value)) == 32

    def test_values_are_derived_by_hmac_sha256(self):
        _c = CliffwayCredential("seed", "vpn")

        def _digest(purpose: str) -> bytes:
            return hmac.new(b"seed", f"vpn/{purpose}".encode(), hashlib.sha256).digest()

        assert _c.private_key == _b64encode(_digest("private-key"))
        assert _c.short_id == _digest("short-id")[:8].hex()
        assert uuid.UUID(_c.uuid).bytes[:6] == _digest("uuid")[:6]

    def test_public_key_matches_private_key(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

        _c = CliffwayCredential("seed", "vpn")
        _public = (
            X25519PrivateKey.from_private_bytes(_b64decode(_c.private_key))
            .public_key()
            .public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        )
        assert _c.public_key == _b64encode(_public)

    def test_public_key_follows_rfc7748_vector(self, monkeypatch: pytest.MonkeyPatch):
        # RFC 7748 section 6.1, Alice's key pair
        _private = bytes.fromhex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
        _public = bytes.fromhex("8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a")
        monkeypatch.setattr(CliffwayCredential, "_digest", lambda self, purpose: _private)

        _c = CliffwayCredential("seed", "vpn")
        assert _c.private_key == _b64encode(_private)
        assert _c.public_key == _b64encode(_public)

    @pytest.mark.parametrize(
        ("seed", "name", "message"),
        [("", "vpn", "seed"), ("seed", "", "name")],
    )
    def test_empty_input_is_rejected(self, seed: str, name: str, message: str):
        with pytest.raises(ValueError, match=message):
            CliffwayCredential(seed, name)

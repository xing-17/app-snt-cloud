from __future__ import annotations

import base64
import hashlib
import hmac
import uuid as _uuid

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey


class CliffwayCredential:
    """
    Everything a client needs to reach one Reality server, computed from a secret `seed` and
    the VPN `name`; the same pair always gives the same credential, other pairs give others.

    Anyone who learns `seed` can recompute every credential derived from it.

    Attributes:
    ----------
        uuid (str):
            The user id, the "password" of a VLESS client
        short_id (str):
            One of the short ids the Reality server accepts
        private_key (str):
            Reality private key, stays on the server
        public_key (str):
            Reality public key, goes to the client

    """

    def __init__(
        self,
        seed: str,
        name: str,
    ) -> None:
        if not seed:
            raise ValueError("seed must not be empty")
        if not name:
            raise ValueError("name must not be empty")

        self._seed: str = seed
        self._name: str = name
        _private: bytes = self._digest("private-key")
        _public: bytes = (
            X25519PrivateKey.from_private_bytes(_private)
            .public_key()
            .public_bytes(
                encoding=serialization.Encoding.Raw,
                format=serialization.PublicFormat.Raw,
            )
        )
        self._uuid: str = str(_uuid.UUID(bytes=self._digest("uuid")[:16], version=4))
        self._short_id: str = self._digest("short-id")[:8].hex()
        self._public_key: str = self._b64(_public)
        self._private_key: str = self._b64(_private)

    @property
    def uuid(self) -> str:
        return self._uuid

    @property
    def short_id(self) -> str:
        return self._short_id

    @property
    def private_key(self) -> str:
        return self._private_key

    @property
    def public_key(self) -> str:
        return self._public_key

    def _digest(
        self,
        purpose: str,
    ) -> bytes:
        return hmac.new(
            key=self._seed.encode(),
            msg=f"{self._name}/{purpose}".encode(),
            digestmod=hashlib.sha256,
        ).digest()

    @staticmethod
    def _b64(
        raw: bytes,
    ) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

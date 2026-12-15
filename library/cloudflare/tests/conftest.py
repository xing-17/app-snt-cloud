from __future__ import annotations

from typing import Any

import pulumi
import pulumi_cloudflare as cf
import pytest


class FakeResource(pulumi.Resource):
    # Skips `Resource.__init__`, which needs a running engine; `ResourceOptions` only checks the type
    created: list[FakeResource] = []

    def __init__(self, resource_name: str, /, **kwargs: Any) -> None:
        self.resource_name: str = resource_name
        self.kwargs: dict[str, Any] = kwargs
        self.id: str = f"{resource_name}_id"
        self.aud: str = f"{resource_name}_aud"
        self.client_id: str = f"{resource_name}_client_id"
        self.client_secret: str = f"{resource_name}_client_secret"
        self.account_id: str = kwargs.get("account_id", "")
        FakeResource.created.append(self)


@pytest.fixture(autouse=True)
def fake_resources(monkeypatch: pytest.MonkeyPatch) -> list[FakeResource]:
    FakeResource.created = []
    for _cls in (
        "ZeroTrustAccessPolicy",
        "ZeroTrustAccessApplication",
        "ZeroTrustAccessServiceToken",
        "ZeroTrustTunnelCloudflared",
        "ZeroTrustTunnelCloudflaredConfig",
        "DnsRecord",
    ):
        monkeypatch.setattr(cf, _cls, type(_cls, (FakeResource,), {}))
    # `Output.concat` needs a running Pulumi engine; the fakes have plain string ids
    monkeypatch.setattr(pulumi.Output, "concat", staticmethod(lambda *_a: "".join(_a)))
    return FakeResource.created

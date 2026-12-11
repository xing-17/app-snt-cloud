from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from engine.profile import AccountProfile
from engine.workspace import ModulesGraph, NotFoundError

# network <- storage <- app
_UPSTREAMS: dict[str, list[str]] = {"network": [], "storage": ["network"], "app": ["storage"]}


class FakePlatform:
    code = "snt"

    def __init__(self) -> None:
        self._modules: dict[str, Any] = {
            _code: SimpleNamespace(
                code=_code,
                homepath=Path(f"/app/modules/{_code}"),
                profile=SimpleNamespace(upstream_modules=_ups),
            )
            for _code, _ups in _UPSTREAMS.items()
        }
        self.modules_graph = ModulesGraph(self._modules.values())

    def get_account(self, code: str) -> Any:
        if code != "prod":
            raise NotFoundError(f"Account with code '{code}' not found")
        _profile = AccountProfile(
            code="prod",
            account="758600746430",
            region="ap-southeast-2",
            bootstrap={"state_bucket": "snt-cloud-prod-pulumi-states"},  # type: ignore[arg-type]
        )
        return SimpleNamespace(code="prod", profile=_profile)

    def get_module(self, code: str) -> Any:
        if code not in self._modules:
            raise NotFoundError(f"Module with code '{code}' not found")
        return self._modules[code]


class FakeWorkspace:
    def get_platform(self, code: str) -> Any:
        if code != "snt":
            raise NotFoundError(f"Platform with code '{code}' not found")
        return FakePlatform()

from __future__ import annotations

from typing import Any

import pulumi


class StackUpstream:
    """
    Outputs of an upstream stack, read through a `pulumi.StackReference`.

    Args:
    ----------
        module (str):
            Upstream module code, only used to name the reference
        stackname (str):
            Qualified stack name, `StackCoord.qualified_stackname`

    Methods:
    ----------
        get (pulumi.Output):
            e.g. `upstream.get("vpc/main/id")`; resolves to None if the output is absent
        require (pulumi.Output):
            e.g. `upstream.require("vpc/main/id")`; fails the update if the output is absent;
            secrets stay secret

    """

    def __init__(
        self,
        module: str,
        stackname: str,
    ) -> None:
        self.module: str = module
        self.stackname: str = stackname
        self._reference: pulumi.StackReference = pulumi.StackReference(
            f"upstream/{module}",
            stack_name=stackname,
        )

    def get(
        self,
        key: str,
    ) -> pulumi.Output[Any]:
        return self._reference.get_output(key)

    def require(
        self,
        key: str,
    ) -> pulumi.Output[Any]:
        return self._reference.require_output(key)

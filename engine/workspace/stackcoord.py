from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class StackCoord:
    """
    Where a stack lives: a module deployed to an account of a platform.

    Only codes, no Pulumi and no configuration; the single source of stack names.

    Attributes:
    ----------
    platform (str):
        Platform code
    account (str):
        Account code, within the platform
    module (str):
        Module code, within the platform
    project (str):
        The Pulumi project, the module code, property
    stackname (str):
        `<platform>-<account>-<module>-stack`, property; codes may contain `-`,
        so it is not unique across projects or platforms and must not be split
    qualified_stackname (str):
        `organization/<project>/<stackname>`, property; the unique identifier

    """

    platform: str
    account: str
    module: str

    @property
    def project(self) -> str:
        return self.module

    @property
    def stackname(self) -> str:
        return f"{self.platform}-{self.account}-{self.module}-stack"

    @property
    def qualified_stackname(self) -> str:
        # Pulumi self-managed backends have no real organizations;
        # `organization` is the only valid value.
        return f"organization/{self.project}/{self.stackname}"

    def with_module(
        self,
        module: str,
    ) -> StackCoord:
        return replace(self, module=module)

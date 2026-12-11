"""
Engine of the snt cloud platform on AWS.

Every public class of the subpackages is re-exported here, e.g.
`from engine import StackFramework`; the subpackage path works as well.

Subpackages:
----------
    bootstrap:
        account-level bootstrap: the Pulumi state bucket and the parent role
    package:
        package items (PyPI, GitHub) and the store they are fetched into
    profile:
        settings read from the `<kind>.yml` files of an account, platform or module
    pulumi:
        the Pulumi CLI aimed at one stack, resolved from platform, account and module codes
    stack:
        Pulumi stack framework: context, components, outputs and program
    util:
        small helpers for env files, environment variables, paths, pip and time
    workspace:
        the app root and its platforms, accounts and modules

"""

from __future__ import annotations

from .bootstrap import (
    Bootstrap,
    BootstrapContext,
    BootstrapError,
    BootstrapResult,
)
from .package import (
    BasePackageItem,
    GithubRepo,
    PackageItemDef,
    PackageItemFactory,
    PackageItemKey,
    PackageItemKind,
    PackageMetadata,
    PackageStore,
    PYPICode,
    PYPIWheel,
)
from .profile import (
    AccountBootstrap,
    AccountProfile,
    BaseProfile,
    ModuleProfile,
    PlatformProfile,
    ProfileError,
)
from .pulumi import (
    PulumiCommand,
    PulumiError,
    PulumiPlan,
)
from .stack import (
    StackComponent,
    StackContext,
    StackError,
    StackFramework,
    StackOutputError,
    StackOutputs,
    StackProgram,
    StackUpstream,
)
from .util import (
    IEnvfile,
    IEnviron,
    IPath,
    IPip,
    ITime,
)
from .workspace import (
    Account,
    BaseNode,
    DependencyCycleError,
    DuplicateError,
    Module,
    ModulesGraph,
    NodeError,
    NotFoundError,
    Platform,
    StackCoord,
    Workspace,
)

__all__ = [
    "Account",
    "AccountBootstrap",
    "AccountProfile",
    "BaseNode",
    "BasePackageItem",
    "BaseProfile",
    "Bootstrap",
    "BootstrapContext",
    "BootstrapError",
    "BootstrapResult",
    "DependencyCycleError",
    "DuplicateError",
    "GithubRepo",
    "IEnvfile",
    "IEnviron",
    "IPath",
    "IPip",
    "ITime",
    "Module",
    "ModuleProfile",
    "ModulesGraph",
    "NodeError",
    "NotFoundError",
    "PackageItemDef",
    "PackageItemFactory",
    "PackageItemKey",
    "PackageItemKind",
    "PackageMetadata",
    "PackageStore",
    "Platform",
    "PlatformProfile",
    "ProfileError",
    "PYPICode",
    "PYPIWheel",
    "PulumiCommand",
    "PulumiError",
    "PulumiPlan",
    "StackComponent",
    "StackContext",
    "StackCoord",
    "StackError",
    "StackFramework",
    "StackOutputError",
    "StackOutputs",
    "StackProgram",
    "StackUpstream",
    "Workspace",
]

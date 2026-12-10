"""
Engine of the snt cloud platform on AWS.

Subpackages are imported explicitly, e.g. `from engine.stack import StackFramework`;
nothing is re-exported here, so importing `engine` stays free of heavy dependencies.

Subpackages:
----------
    bootstrap:
        account-level bootstrap: the Pulumi state bucket and the parent role
    package:
        package items (PyPI, GitHub) and the store they are fetched into
    profile:
        settings read from the `<kind>.yml` files of an account, platform or module
    stack:
        Pulumi stack framework: context, components, outputs and program
    util:
        small helpers for env files, environment variables, paths, pip and time
    workspace:
        the app root and its platforms, accounts and modules

"""

from __future__ import annotations

__all__ = [
    "bootstrap",
    "package",
    "profile",
    "stack",
    "util",
    "workspace",
]

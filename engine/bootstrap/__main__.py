from __future__ import annotations

import argparse
import sys

from engine.workspace import NodeError, Workspace

from . import Bootstrap, BootstrapContext, BootstrapError, BootstrapResult


def main(argv: list[str] | None = None) -> int:
    """
    `python -m engine.bootstrap -P <platform> -A <account>`

    Status goes to stderr; stdout carries only the Pulumi backend URL,
    so `pulumi login "$(...)"` can consume it.

    """
    _parser = argparse.ArgumentParser(prog="engine.bootstrap")
    _parser.add_argument("-P", "--platform", required=True, help="code in platform.yml")
    _parser.add_argument("-A", "--account", required=True, help="code in account.yml")
    _parser.add_argument(
        "--url",
        action="store_true",
        help="only print the backend URL; no AWS calls, nothing is created",
    )
    _args = _parser.parse_args(argv)

    try:
        _workspace: Workspace = Workspace.load()
        _platform = _workspace.get_platform(_args.platform)
        _account = _platform.get_account(_args.account)
        _context = BootstrapContext(_platform, _account)
        if _args.url:
            print(_context.backend_url)
            return 0
        _result: BootstrapResult = Bootstrap(_context).ensure()
    except (BootstrapError, NodeError) as e:
        print(f"bootstrap failed: {e}", file=sys.stderr)
        return 1

    print(
        f"bucket {_result.state_bucket} ({'created' if _result.created_bucket else 'exists'}), "
        f"role {_result.parent_role_arn} ({'created' if _result.created_role else 'exists'})",
        file=sys.stderr,
    )
    print(_result.backend_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())

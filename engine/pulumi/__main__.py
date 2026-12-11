from __future__ import annotations

import argparse
import sys

from engine.bootstrap import BootstrapError
from engine.workspace import NodeError

from . import PulumiError, PulumiPlan


def main(argv: list[str] | None = None) -> int:
    """
    `python -m engine.pulumi -P <platform> -A <account> -M <module> [--upstream] [--downstream] <pulumi args>`

    Runs the Pulumi CLI on the stack of the module in the account, and with
    `--upstream` / `--downstream` also on the stacks of the modules it depends on /
    that depend on it. Both flags must come before the Pulumi command. Status goes
    to stderr; stdout carries only what Pulumi prints.

    """
    _parser = argparse.ArgumentParser(prog="engine.pulumi")
    _parser.add_argument(
        "-P",
        "--platform",
        required=True,
        help="code in platform.yml",
    )
    _parser.add_argument(
        "-A",
        "--account",
        required=True,
        help="code in account.yml",
    )
    _parser.add_argument(
        "-M",
        "--module",
        required=True,
        help="code in module.yml",
    )
    _parser.add_argument(
        "--upstream",
        action="store_true",
        help="also run on all upstream modules (up, destroy, preview, refresh)",
    )
    _parser.add_argument(
        "--downstream",
        action="store_true",
        help="also run on all downstream modules (up, destroy, preview, refresh)",
    )
    _parser.add_argument(
        "pulumi_args",
        nargs=argparse.REMAINDER,
        help="e.g. up, stack output",
    )
    _args = _parser.parse_args(argv)

    # `make` passes unset variables as empty strings
    if not (_args.platform and _args.account and _args.module and _args.pulumi_args):
        _parser.error("P, A, M and a pulumi command are all required")

    try:
        return PulumiPlan(
            _args.platform,
            _args.account,
            _args.module,
            _args.pulumi_args,
            upstream=_args.upstream,
            downstream=_args.downstream,
        ).run()
    except (BootstrapError, NodeError, PulumiError) as e:
        print(f"pulumi failed: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

"""Dev entry point: `python -m ccpr.schema --write` regenerates the
committed `schemas/*.schema.json` files from the dataclass schemas.

Run with `scripts/` on `sys.path`, e.g. from the repo root:

    PYTHONPATH=scripts python3 -m ccpr.schema --write

This is a development tool, not something a ccpr consumer ever runs;
`test_schema_drift.py` guards against the committed files falling out
of sync with the dataclasses.
"""

import argparse
import sys
from pathlib import Path

from .jsonschema_gen import SCHEMA_REGISTRY, write_schemas

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT_DIR = REPO_ROOT / "schemas"


def build_parser():
    parser = argparse.ArgumentParser(prog="python -m ccpr.schema")
    parser.add_argument(
        "--write",
        action="store_true",
        help="regenerate <out-dir>/<kind>.schema.json for every file kind",
    )
    parser.add_argument(
        "--out-dir",
        default=str(DEFAULT_OUT_DIR),
        help=f"output directory (default: {DEFAULT_OUT_DIR})",
    )
    return parser


def main(argv):
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.write:
        parser.print_help()
        return 0

    write_schemas(args.out_dir)
    print(f"wrote {len(SCHEMA_REGISTRY)} schema file(s) to {args.out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Import the authorized SAGD historical workbook from the command line.

Examples:

    python -m backend.import_sagd_dataset --dry-run --site-id sagd-demo-01
    python -m backend.import_sagd_dataset --apply --site-id sagd-demo-01

The path defaults to ``DRISHYA_SAGD_DATASET_PATH`` or a standard workspace
location. The workbook is not part of the repository.
"""

from __future__ import annotations

import argparse
import json
import sys

from backend.app.config import settings
from backend.core.database import current_site, get_conn, init_database
from backend.services.sagd_import import import_workbook


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", help="Workbook path (default: configured path)")
    parser.add_argument("--site-id", required=True, help="Site that owns the data")
    parser.add_argument("--version", default="v1", help="Dataset version name")
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace the current historical dataset of this site",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Validate only")
    mode.add_argument("--apply", action="store_true", help="Store the records")
    args = parser.parse_args(argv)

    from src.sagd_data import resolve_workbook_path

    try:
        path = resolve_workbook_path(
            explicit_path=args.path or settings.SAGD_DATASET_PATH
        )
    except FileNotFoundError as error:
        print(f"error: {error}", file=sys.stderr)
        print(
            "Set DRISHYA_SAGD_DATASET_PATH or pass --path to the authorized workbook.",
            file=sys.stderr,
        )
        return 2

    init_database()
    token = current_site.set(args.site_id)
    try:
        with get_conn() as db:
            site = db.execute(
                "SELECT site_id FROM sites WHERE site_id=:p0", (args.site_id,)
            ).fetchone()
            if site is None:
                print(f"error: site {args.site_id!r} does not exist", file=sys.stderr)
                return 2
            result = import_workbook(
                db,
                path,
                args.site_id,
                actor="cli",
                version=args.version,
                replace=args.replace,
                dry_run=args.dry_run,
            )
    finally:
        current_site.reset(token)
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

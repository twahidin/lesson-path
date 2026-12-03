"""Operator commands. Run inside the package so it works in the Railway shell too:

    python -m app.cli create-teacher <username> [--password P] [--admin]

The admin normally comes from TLP_ADMIN_USERNAME / TLP_ADMIN_PASSWORD at start-up; this is for
a local database, or for another account by hand.
"""

import argparse
import getpass
import sys

from app import db
from app.services import teachers


def _migrate() -> None:
    conn = db.connect()
    try:
        db.migrate(conn)
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    ct = sub.add_parser("create-teacher", help="create a teacher account")
    ct.add_argument("username")
    ct.add_argument("--password", help="omit to be prompted (preferred; avoids shell history)")
    ct.add_argument("--admin", action="store_true", help="make it an admin (manages teacher accounts)")
    args = parser.parse_args(argv)

    password = args.password
    if password is None:
        password = getpass.getpass("Password: ")
        if getpass.getpass("Repeat password: ") != password:
            print("passwords do not match", file=sys.stderr)
            return 1
    try:
        _migrate()
        teachers.create(args.username, password, is_admin=args.admin)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"created {'admin' if args.admin else 'teacher'} {args.username!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""A consistent copy of the live database, for the admin's download."""

import sqlite3
from pathlib import Path

from app import db


def copy_to(dest: Path) -> None:
    """Write the whole database to `dest` with SQLite's online backup. It reads through its own
    connection and takes no write lock, so it never runs inside `db.transaction()`: the copy is
    a snapshot, and writers carry on while it is taken."""
    src = db.connect()
    try:
        out = sqlite3.connect(dest)
        try:
            src.backup(out)
        finally:
            out.close()
    finally:
        src.close()

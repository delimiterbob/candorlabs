"""SQLite connection, numbered migrations, transactions and backup (DS-01, OS-04)."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from candorlabs.errors import ConfigError, IntegrityError

MIGRATIONS = Path(__file__).parent / "migrations"
DATABASE_NAME = "candorlabs.sqlite"


def resolve_db(option: Path | None) -> Path:
    """`--db`, then the CANDORLABS_DATA_DIR folder, then ./data."""
    return option or Path(os.environ.get("CANDORLABS_DATA_DIR") or "data") / DATABASE_NAME


def synced_folder_warning(path: Path) -> str | None:
    """Warn when results would sit inside a file-sync folder."""
    if any(part.lower().startswith(("onedrive", "dropbox")) for part in path.resolve().parts):
        return (
            f"{path} is inside a synced folder. Sync tools can lock or damage a file that is in use. "
            "Choose a folder outside it. CANDORLABS_DATA_DIR sets it for the database."
        )
    return None


def _migrations() -> list[tuple[int, str]]:
    return [(int(p.name[:4]), p.read_text(encoding="utf-8")) for p in sorted(MIGRATIONS.glob("*.sql"))]


def connect(path: Path, *, create: bool = False) -> sqlite3.Connection:
    """Open a database with foreign keys and WAL. Only `create=True` may make or migrate one."""
    if not create and not path.exists():
        raise ConfigError(f"no database at {path}; run `candorlabs init-db` first")
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, isolation_level=None, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = FULL")
    latest = _migrations()[-1][0]
    current = connection.execute("PRAGMA user_version").fetchone()[0]
    if current > latest:
        connection.close()
        raise IntegrityError(f"database schema {current} is newer than this code ({latest})")
    if current < latest:
        if not create:
            connection.close()
            raise ConfigError("the database needs migration; run `candorlabs init-db`")
        if current:
            backup(connection, path.with_name(f"{path.name}.before-version-{latest}"))
        _migrate(connection, current)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _migrate(connection: sqlite3.Connection, current: int) -> None:
    """Each step completely or not at all. Rebuilding a table needs foreign keys off; they are checked before
    the commit. A backup of the database as it was lies beside it."""
    connection.execute("PRAGMA foreign_keys = OFF")
    try:
        for number, sql in _migrations():
            if number > current:
                connection.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version = {number};")
                if connection.execute("PRAGMA foreign_key_check").fetchone():
                    raise IntegrityError(f"upgrade {number} would break links between stored rows")
                connection.execute("COMMIT")
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        connection.close()
        raise


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """One atomic write. Takes the write lock first, so checks and writes cannot interleave."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    connection.execute("COMMIT")


def backup(connection: sqlite3.Connection, target: Path) -> None:
    """Consistent copy through the SQLite backup API, checked before it replaces anything."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".partial")
    partial.unlink(missing_ok=True)
    copy = sqlite3.connect(partial)
    try:
        connection.backup(copy)
        result = copy.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        copy.close()
    if result != "ok":
        raise IntegrityError(f"backup failed its integrity check: {result}")
    os.replace(partial, target)

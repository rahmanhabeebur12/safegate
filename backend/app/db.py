"""SQLite connection and transaction helpers."""
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(path: str | Path) -> sqlite3.Connection:
    """Open the database in autocommit mode. Group writes with transaction()."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    # FastAPI may open, use and close a request's connection on different worker
    # threads, one after another. No connection is ever shared between requests.
    conn = sqlite3.connect(path, isolation_level=None, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


# Columns added after the first release, so an older database keeps working.
ADDED_COLUMNS = [
    ("content_items", "external_sender", "INTEGER NOT NULL DEFAULT 0"),
    ("tool_calls", "source_label", "TEXT NOT NULL DEFAULT ''"),
    ("tool_calls", "latency_ms", "REAL"),
]


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA.read_text())
    for table, column, definition in ADDED_COLUMNS:
        if column not in {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Commit everything in the block, or nothing if it raises."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise

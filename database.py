"""
database.py
---------------------------------------------------------------------------
SQLite persistence layer for the Unauthorized Motion Detection System.

Responsible for:
  - Creating the `motion_events` table on first run.
  - Inserting a new log row every time motion is detected.
  - Providing read helpers the Flask dashboard uses (total count, recent
    events) for the /api/status and /api/events endpoints.

Every function guards against sqlite3.Error so a locked, missing, or
corrupted database file degrades gracefully instead of crashing the
detection loop or the web server.
---------------------------------------------------------------------------
"""

import sqlite3
import logging
from contextlib import contextmanager

from config import Config

logger = logging.getLogger("database")


@contextmanager
def get_connection():
    """
    Context manager that yields a SQLite connection and guarantees it is
    always closed, even if an exception is raised mid-query.
    """
    conn = None
    try:
        conn = sqlite3.connect(Config.DATABASE_PATH, timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        yield conn
    except sqlite3.Error as exc:
        logger.error("Database connection error: %s", exc)
        raise
    finally:
        if conn is not None:
            conn.close()


def init_db() -> None:
    """
    Creates the motion_events table if it does not already exist.
    Must be called once at application startup (done in app.py).
    """
    create_table_sql = """
        CREATE TABLE IF NOT EXISTS motion_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            image_path TEXT NOT NULL,
            status TEXT NOT NULL
        );
    """
    try:
        with get_connection() as conn:
            conn.execute(create_table_sql)
            conn.commit()
        logger.info("Database initialized successfully at %s", Config.DATABASE_PATH)
    except sqlite3.Error as exc:
        # This is a fatal startup error - without a table, nothing else works.
        logger.critical("Failed to initialize database: %s", exc)
        raise


def insert_event(date: str, time: str, image_path: str, status: str = "Alert") -> bool:
    """
    Inserts a new motion event log row.

    Returns True on success, False on failure (caller should not crash
    the detection loop just because a single log write failed).
    """
    insert_sql = """
        INSERT INTO motion_events (date, time, image_path, status)
        VALUES (?, ?, ?, ?);
    """
    try:
        with get_connection() as conn:
            conn.execute(insert_sql, (date, time, image_path, status))
            conn.commit()
        return True
    except sqlite3.Error as exc:
        logger.error("Failed to insert motion event into database: %s", exc)
        return False


def get_total_events() -> int:
    """Returns the total number of logged motion events. Returns 0 on error."""
    try:
        with get_connection() as conn:
            cursor = conn.execute("SELECT COUNT(*) AS total FROM motion_events;")
            row = cursor.fetchone()
            return int(row["total"]) if row else 0
    except sqlite3.Error as exc:
        logger.error("Failed to fetch total event count: %s", exc)
        return 0


def get_recent_events(limit: int = None) -> list:
    """
    Returns the most recent motion events (newest first) as a list of
    dicts, ready to be serialized to JSON for the dashboard.
    """
    if limit is None:
        limit = Config.RECENT_IMAGES_LIMIT

    query_sql = """
        SELECT id, date, time, image_path, status
        FROM motion_events
        ORDER BY id DESC
        LIMIT ?;
    """
    try:
        with get_connection() as conn:
            cursor = conn.execute(query_sql, (limit,))
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        logger.error("Failed to fetch recent events: %s", exc)
        return []


def get_all_events() -> list:
    """Returns every logged event, oldest first. Useful for exports/audits."""
    try:
        with get_connection() as conn:
            cursor = conn.execute("SELECT * FROM motion_events ORDER BY id ASC;")
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
    except sqlite3.Error as exc:
        logger.error("Failed to fetch all events: %s", exc)
        return []

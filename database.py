"""SQLite storage for print jobs and payment verification settings."""

from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3


DB_PATH = Path(__file__).resolve().parent / "jobs.db"


@contextmanager
def connect():
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db():
    with connect() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                job_code TEXT NOT NULL UNIQUE
                    CHECK(length(job_code) = 4 AND job_code NOT GLOB '*[^0-9]*'),
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                total_pages INTEGER NOT NULL CHECK(total_pages > 0),
                selected_pages INTEGER NOT NULL CHECK(selected_pages > 0),
                page_range TEXT NOT NULL,
                copies INTEGER NOT NULL CHECK(copies > 0),
                duplex BOOLEAN NOT NULL CHECK(duplex IN (0, 1)),
                amount REAL NOT NULL CHECK(amount > 0),
                pin TEXT CHECK(pin IS NULL OR
                    (length(pin) = 4 AND pin NOT GLOB '*[^0-9]*')),
                status TEXT NOT NULL CHECK(status IN
                    ('WAITING_PAYMENT', 'PAID', 'PRINTED', 'EXPIRED')),
                utr TEXT,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                paid_at TIMESTAMP
            );
            CREATE UNIQUE INDEX IF NOT EXISTS unique_waiting_amount
                ON jobs(amount) WHERE status = 'WAITING_PAYMENT';
            CREATE UNIQUE INDEX IF NOT EXISTS unique_active_pin
                ON jobs(pin) WHERE status = 'PAID';
            CREATE TABLE IF NOT EXISTS used_utrs (
                utr TEXT PRIMARY KEY,
                job_id TEXT NOT NULL REFERENCES jobs(id),
                used_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                CHECK(key != 'verification_mode' OR
                    value IN ('MACRODROID', 'MANUAL'))
            );
            INSERT OR IGNORE INTO settings(key, value)
                VALUES ('verification_mode', 'MACRODROID');
        """)
        for key, variable, default in (
            ("upi_vpa", "UPI_VPA", "COLLEGE_UPI@bank"),
            ("upi_name", "UPI_NAME", "PVPSIT_Library"),
        ):
            value = os.getenv(variable, default)
            connection.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value))
            if variable in os.environ:
                connection.execute("UPDATE settings SET value = ? WHERE key = ?", (value, key))

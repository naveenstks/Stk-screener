"""
SQLite history log for scan results.
Stores matched stocks per scan, retains last 7 days.
"""

import sqlite3
import os
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "history.db"


def init_db():
    """Initialize the SQLite database and create tables if needed."""
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS scan_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scanned_at TEXT NOT NULL,
            ticker TEXT NOT NULL,
            exchange TEXT,
            sector TEXT,
            price REAL,
            pe_ratio REAL,
            market_cap REAL,
            volume_ratio REAL,
            rsi REAL,
            ema_9 REAL,
            ema_21 REAL,
            ema_200 REAL,
            signal TEXT
        )
    """)
    conn.commit()
    conn.close()


def save_scan_results(results: list[dict]):
    """Save a list of matched stock dicts to the history DB."""
    if not results:
        return
    init_db()
    now = datetime.now().isoformat(timespec="seconds")
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    for r in results:
        cursor.execute("""
            INSERT INTO scan_results
            (scanned_at, ticker, exchange, sector, price, pe_ratio, market_cap,
             volume_ratio, rsi, ema_9, ema_21, ema_200, signal)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            now,
            r.get("Ticker"),
            r.get("Exchange"),
            r.get("Sector"),
            r.get("Price"),
            r.get("P/E"),
            r.get("Market Cap ($B)"),
            r.get("Volume Ratio"),
            r.get("RSI"),
            r.get("9 EMA"),
            r.get("21 EMA"),
            r.get("200 EMA"),
            r.get("signal"),
        ))
    conn.commit()

    # Prune records older than 7 days
    cutoff = (datetime.now() - timedelta(days=7)).isoformat()
    cursor.execute("DELETE FROM scan_results WHERE scanned_at < ?", (cutoff,))
    conn.commit()
    conn.close()


def load_history(days: int = 7) -> list[dict]:
    """Load scan history for the last N days."""
    if not DB_PATH.exists():
        return []
    init_db()
    cutoff = (datetime.now() - timedelta(days=days)).isoformat()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM scan_results WHERE scanned_at >= ? ORDER BY scanned_at DESC",
        (cutoff,)
    )
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows

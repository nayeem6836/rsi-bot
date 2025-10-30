# db.py - SQLite persistence for trades and metadata
import sqlite3
import logging
from contextlib import contextmanager
from typing import List, Optional, Tuple
from config import DB_FILE
import time

logger = logging.getLogger(__name__)

@contextmanager
def get_connection():
    """Context manager for database connections."""
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE, timeout=10.0)
        yield conn
        conn.commit()
    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(f"Database error: {e}")
        raise
    finally:
        if conn:
            conn.close()

def init_db():
    """Initialize database tables."""
    try:
        with get_connection() as conn:
            cur = conn.cursor()
            
            cur.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    lots INTEGER NOT NULL,
                    contracts INTEGER NOT NULL,
                    price REAL NOT NULL,
                    rsi REAL,
                    reason TEXT,
                    timestamp REAL NOT NULL
                )
            """)
            
            cur.execute("""
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            
            # Create indexes for better query performance
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_trades_timestamp 
                ON trades(timestamp DESC)
            """)
            
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_trades_symbol 
                ON trades(symbol)
            """)
            
            logger.info("Database initialized successfully")
            
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        raise

def write_trade(event_type: str, symbol: str, side: str, lots: int, 
                contracts: int, price: float, rsi: Optional[float], reason: str):
    """Write a trade record to the database."""
    try:
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO trades (event_type, symbol, side, lots, contracts, 
                                  price, rsi, reason, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (event_type, symbol, side, lots, contracts, price, rsi, reason, time.time()))
            
            logger.debug(f"Trade recorded: {event_type} {symbol} {side}")
            
    except Exception as e:
        logger.error(f"Failed to write trade: {e}")
        raise

def read_trades(limit: int = 200) -> List[Tuple]:
    """Read recent trades from the database."""
    try:
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT event_type, symbol, side, lots, contracts, price, rsi, reason, timestamp 
                FROM trades 
                ORDER BY id DESC 
                LIMIT ?
            """, (limit,))
            rows = cur.fetchall()
            return rows
            
    except Exception as e:
        logger.error(f"Failed to read trades: {e}")
        return []

def write_meta(key: str, value: str):
    """Write metadata key-value pair."""
    try:
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute("REPLACE INTO meta (key, value) VALUES (?, ?)", (key, str(value)))
            
    except Exception as e:
        logger.error(f"Failed to write meta: {e}")
        raise

def read_meta(key: str) -> Optional[str]:
    """Read metadata value by key."""
    try:
        with get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT value FROM meta WHERE key = ?", (key,))
            r = cur.fetchone()
            return r[0] if r else None
            
    except Exception as e:
        logger.error(f"Failed to read meta: {e}")
        return None
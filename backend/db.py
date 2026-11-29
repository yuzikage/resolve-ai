import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, language TEXT NOT NULL,
    opening_balance_inr INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS banks (
    id TEXT PRIMARY KEY, name TEXT NOT NULL,
    consecutive_errors INTEGER NOT NULL DEFAULT 0, circuit_open INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    bank_id TEXT NOT NULL REFERENCES banks(id), merchant_id TEXT NOT NULL,
    amount_inr INTEGER NOT NULL CHECK(amount_inr > 0), type TEXT NOT NULL,
    age_days INTEGER NOT NULL, bank_script_json TEXT NOT NULL, merchant_status TEXT NOT NULL,
    signature TEXT, claim_type TEXT NOT NULL DEFAULT 'NONE', outcome TEXT NOT NULL DEFAULT 'NONE',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, bank_cursor INTEGER NOT NULL DEFAULT 0,
    bank_status TEXT, scenario_id TEXT NOT NULL, reversed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    txn_id TEXT REFERENCES transactions(id), kind TEXT NOT NULL,
    amount_inr INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS one_credit_per_txn ON ledger(txn_id)
WHERE kind = 'PROVISIONAL_CREDIT';
CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY, txn_id TEXT NOT NULL UNIQUE REFERENCES transactions(id),
    category TEXT NOT NULL, summary TEXT NOT NULL, evidence_json TEXT NOT NULL,
    rbi_compensation_due_inr INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'OPEN'
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    txn_id TEXT NOT NULL REFERENCES transactions(id), language TEXT NOT NULL,
    text TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS agent_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, txn_id TEXT NOT NULL REFERENCES transactions(id),
    stage TEXT NOT NULL, tool TEXT NOT NULL, detail_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS failure_events (
    id INTEGER PRIMARY KEY, bank_id TEXT NOT NULL REFERENCES banks(id),
    txn_id TEXT NOT NULL UNIQUE REFERENCES transactions(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS merchant_orders (
    txn_id TEXT PRIMARY KEY REFERENCES transactions(id),
    fulfillment TEXT NOT NULL,
    status TEXT NOT NULL,
    due_at TEXT
);
CREATE TABLE IF NOT EXISTS merchant_receipts (
    reference TEXT PRIMARY KEY,
    txn_id TEXT NOT NULL REFERENCES merchant_orders(txn_id),
    kind TEXT NOT NULL,
    amount_inr INTEGER NOT NULL CHECK(amount_inr > 0),
    UNIQUE(txn_id, kind)
);
CREATE TABLE IF NOT EXISTS merchant_ledger (
    id INTEGER PRIMARY KEY,
    txn_id TEXT NOT NULL REFERENCES merchant_orders(txn_id),
    kind TEXT NOT NULL,
    amount_inr INTEGER NOT NULL CHECK(amount_inr != 0),
    UNIQUE(txn_id, kind)
);
"""

USERS = [("u1", "Asha", "hi", 1000), ("u2", "Dhruv", "gu", 1000), ("u3", "Meera", "en", 1000)]
BANKS = [("bank-a", "Bank A"), ("bank-x", "Bank X")]


class CheckoutPaused(ValueError):
    pass


def overdue_order(conn, user_id):
    row = conn.execute("""
        SELECT o.txn_id FROM merchant_orders o JOIN transactions t ON t.id = o.txn_id
        WHERE t.user_id = ? AND o.status = 'OVERDUE' ORDER BY t.rowid LIMIT 1
    """, (user_id,)).fetchone()
    return row[0] if row else None


def require_checkout(conn, user_id):
    if order_id := overdue_order(conn, user_id):
        raise CheckoutPaused(f"New simulated checkouts are paused until bill {order_id} is resolved.")


@contextmanager
def connect(*, write=False):
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


def seed(conn):
    for user in USERS:
        inserted = conn.execute("INSERT OR IGNORE INTO users VALUES (?, ?, ?, ?)", user)
        if inserted.rowcount:
            conn.execute(
                "INSERT INTO ledger(user_id, kind, amount_inr) VALUES (?, 'OPENING', ?)",
                (user[0], user[3]),
            )
    conn.executemany("INSERT OR IGNORE INTO banks(id, name) VALUES (?, ?)", BANKS)


def initialize():
    with connect() as conn:
        conn.executescript(SCHEMA)
        seed(conn)


def reset():
    with connect(write=True) as conn:
        for name in ("merchant_ledger", "merchant_receipts", "merchant_orders",
                     "failure_events", "agent_events", "notifications", "cases",
                     "ledger", "transactions", "banks", "users"):
            conn.execute(f"DELETE FROM {name}")
        seed(conn)


def transaction(conn, txn_id):
    row = conn.execute("SELECT * FROM transactions WHERE id = ?", (txn_id,)).fetchone()
    if row is None:
        raise KeyError(txn_id)
    return dict(row)

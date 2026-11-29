import sqlite3

import pytest

from backend import ledger


def test_duplicate_credit_is_rejected_by_database(database, sample_txn):
    with database.connect(write=True) as conn:
        ledger.add_provisional_credit(conn, sample_txn)
        with pytest.raises(sqlite3.IntegrityError):
            ledger.add_provisional_credit(conn, sample_txn)
        assert ledger.balance(conn, "u1") == 1300


def test_reconcile_creates_receivable_and_is_idempotent(database, sample_txn):
    with database.connect(write=True) as conn:
        ledger.add_provisional_credit(conn, sample_txn)
        conn.execute("INSERT INTO ledger(user_id, kind, amount_inr) VALUES ('u1', 'RECONCILE_DEBIT', -1200)")
        assert ledger.reconcile(conn, sample_txn) == {"credited": 300, "debit": 100, "receivable": 200}
        assert ledger.balance(conn, "u1") == 0
        assert ledger.reconcile(conn, database.transaction(conn, "test")) == {"already_reversed": True}
        assert conn.execute("SELECT amount_inr FROM ledger WHERE kind = 'RECEIVABLE'").fetchone()[0] == 200

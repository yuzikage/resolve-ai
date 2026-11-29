from datetime import datetime, timedelta, timezone

INDIA = timezone(timedelta(hours=5, minutes=30))


def balance(conn, user_id):
    return conn.execute(
        """SELECT COALESCE(SUM(amount_inr), 0) FROM ledger
           WHERE user_id = ? AND kind != 'RECEIVABLE'""", (user_id,)
    ).fetchone()[0]


def credits_today(conn, user_id):
    now = datetime.now(INDIA)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = midnight.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return conn.execute(
        """SELECT COUNT(*) FROM ledger WHERE user_id = ? AND kind = 'PROVISIONAL_CREDIT'
           AND created_at >= ?""", (user_id, start),
    ).fetchone()[0]


def credit_amount(conn, txn_id):
    row = conn.execute(
        "SELECT amount_inr FROM ledger WHERE txn_id = ? AND kind = 'PROVISIONAL_CREDIT'",
        (txn_id,),
    ).fetchone()
    return row[0] if row else 0


def add_provisional_credit(conn, txn):
    conn.execute(
        """INSERT INTO ledger(user_id, txn_id, kind, amount_inr)
           VALUES (?, ?, 'PROVISIONAL_CREDIT', ?)""",
        (txn["user_id"], txn["id"], txn["amount_inr"]),
    )


def adjust_credit(conn, txn):
    adjusted = conn.execute(
        "SELECT 1 FROM ledger WHERE txn_id = ? AND kind IN ('RECONCILE_DEBIT', 'RECEIVABLE')",
        (txn["id"],),
    ).fetchone()
    if adjusted:
        return {"already_reversed": True}
    credited = credit_amount(conn, txn["id"])
    debit = min(max(0, balance(conn, txn["user_id"])), credited)
    receivable = credited - debit
    entries = [(txn["user_id"], txn["id"], kind, amount)
               for kind, amount in (("RECONCILE_DEBIT", -debit), ("RECEIVABLE", receivable))
               if amount]
    conn.executemany(
        "INSERT INTO ledger(user_id, txn_id, kind, amount_inr) VALUES (?, ?, ?, ?)", entries,
    )
    return {"credited": credited, "debit": debit, "receivable": receivable}


def reconcile(conn, txn):
    if txn["reversed"]:
        return {"already_reversed": True}
    result = adjust_credit(conn, txn)
    conn.execute("UPDATE transactions SET reversed = 1 WHERE id = ?", (txn["id"],))
    return result

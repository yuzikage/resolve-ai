import json

from . import config, db, ledger, tools
from .simulator import SCENARIOS


def state(time_scale):
    with db.connect() as conn:
        counts = dict(conn.execute("SELECT outcome, COUNT(*) FROM transactions GROUP BY outcome").fetchall())
        wallets = [{**dict(row), "balance": ledger.balance(conn, row["id"])}
                   for row in conn.execute("SELECT id, name, language FROM users ORDER BY id")]
        scenarios = [{
            "id": key, "label": spec["label"], "checkout": spec["checkout"], "focus": spec["focus"],
            "customer_id": spec["transactions"][0]["user_id"],
            "amounts_inr": [txn["amount_inr"] for txn in spec["transactions"]],
        } for key, spec in SCENARIOS.items()]
        return {
            "counts": {key: counts.get(key, 0) for key in ("AUTO_CREDITED", "INFORMED", "ESCALATED")},
            "banks": [dict(row) for row in conn.execute("SELECT * FROM banks ORDER BY name")],
            "cases": [dict(row) for row in conn.execute(
                "SELECT id, txn_id, category, status FROM cases ORDER BY id DESC LIMIT 20"
            )],
            "wallets": wallets, "scenarios": scenarios, "systemic_alert": tools.systemic_alert(conn),
            "limits": {
                "credit_cap_inr": config.CREDIT_CAP_INR,
                "daily_credits": config.MAX_PROVISIONAL_CREDITS_PER_USER_PER_DAY,
            },
            "time_scale": time_scale,
        }


def events(after=0):
    with db.connect() as conn:
        return [tools.event_payload(row) for row in conn.execute(
            "SELECT * FROM agent_events WHERE id > ? ORDER BY id", (after,),
        )]


def customer(user_id, voice_languages=()):
    with db.connect() as conn:
        user = conn.execute("SELECT id, name, language FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            raise KeyError("Unknown customer")
        payments = [dict(row) for row in conn.execute("""
            SELECT t.id, t.scenario_id, t.merchant_id, t.amount_inr, t.outcome, t.reversed,
                   c.id AS case_id, c.category AS case_category, o.status AS merchant_order_status
            FROM transactions AS t LEFT JOIN cases AS c ON c.txn_id = t.id
            LEFT JOIN merchant_orders AS o ON o.txn_id = t.id
            WHERE t.user_id = ? ORDER BY t.rowid DESC
        """, (user_id,))]
        wallet_entries = [dict(row) for row in conn.execute("""
            SELECT id, txn_id, kind, amount_inr FROM ledger
            WHERE user_id = ? AND kind IN ('PROVISIONAL_CREDIT', 'RECONCILE_DEBIT')
            ORDER BY id
        """, (user_id,))]
        return {
            **dict(user), "balance": ledger.balance(conn, user_id),
            "overdue_order": db.overdue_order(conn, user_id), "voice_languages": list(voice_languages),
            "payments": payments, "wallet_entries": wallet_entries,
            "notifications": [dict(row) for row in conn.execute(
                "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC", (user_id,),
            )],
        }


def case_file(case_id):
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
        if not row:
            raise KeyError("Unknown case")
        result = dict(row)
        evidence = json.loads(result.pop("evidence_json"))
        evidence["timeline"] = [tools.event_payload(event) for event in conn.execute(
            "SELECT * FROM agent_events WHERE txn_id = ? ORDER BY id", (result["txn_id"],),
        )]
        return {**result, "evidence": evidence}


def set_language(user_id, language):
    if language not in {"en", "hi", "gu"}:
        raise ValueError("Unknown language")
    with db.connect(write=True) as conn:
        changed = conn.execute("UPDATE users SET language = ? WHERE id = ?", (language, user_id))
        if not changed.rowcount:
            raise KeyError("Unknown customer")
    return {"language": language}

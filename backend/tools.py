import json
from dataclasses import asdict

from . import config, db, ledger, policy
from .simulator import BankTechnicalError, MerchantAdapter, UdirAdapter

BANK = UdirAdapter()
MERCHANT = MerchantAdapter()
CASE_SUMMARIES = {
    "OVER_LIMIT": "Payment amount exceeds the temporary credit cap.",
    "RATE_LIMITED": "The customer reached the daily temporary credit limit.",
    "BANK_UNAVAILABLE": "The simulated bank stopped responding and its circuit opened.",
    "AMBIGUOUS": "A specialist needs to verify the payment evidence.",
    "GOODS_NOT_DELIVERED": "The customer reported goods that were not delivered.",
    "FRAUD": "The customer reported a potentially fraudulent payment.",
    "CHARGEBACK_LIMIT": "A specialist should review the chargeback limit. The bank may use RGNB.",
}


def log(conn, txn_id, stage, tool, result):
    conn.execute(
        "INSERT INTO agent_events(txn_id, stage, tool, detail_json) VALUES (?, ?, ?, ?)",
        (txn_id, stage, tool, json.dumps(result, ensure_ascii=False)),
    )
    return result


def detect(txn_id, trigger):
    with db.connect(write=True) as conn:
        txn = db.transaction(conn, txn_id)
        return log(conn, txn_id, "DETECT", "detect", {
            "trigger": trigger, "amount_inr": txn["amount_inr"], "user_id": txn["user_id"],
            "scenario_id": txn["scenario_id"],
        })


def detected_failure(conn, txn, result):
    inserted = conn.execute(
        "INSERT OR IGNORE INTO failure_events(bank_id, txn_id) VALUES (?, ?)",
        (txn["bank_id"], txn["id"]),
    )
    if not inserted.rowcount:
        return
    count = conn.execute(
        """SELECT COUNT(*) FROM failure_events WHERE bank_id = ?
           AND created_at >= datetime('now', ?)""",
        (txn["bank_id"], f"-{config.SYSTEMIC_ALERT_WINDOW_SECONDS} seconds"),
    ).fetchone()[0]
    if count == config.SYSTEMIC_ALERT_FAILURES:
        bank = conn.execute("SELECT name FROM banks WHERE id = ?", (txn["bank_id"],)).fetchone()
        log(conn, txn["id"], "LEARN", "systemic_alert",
            {"bank_id": txn["bank_id"], "bank": bank["name"], "failures": count, "status": result["status"]})


def systemic_alert(conn):
    row = conn.execute("""
        SELECT banks.name AS bank, COUNT(*) AS failures
        FROM failure_events JOIN banks ON banks.id = failure_events.bank_id
        WHERE failure_events.created_at >= datetime('now', ?)
        GROUP BY banks.id HAVING COUNT(*) >= ?
        ORDER BY MAX(failure_events.id) DESC LIMIT 1
    """, (f"-{config.SYSTEMIC_ALERT_WINDOW_SECONDS} seconds", config.SYSTEMIC_ALERT_FAILURES)).fetchone()
    return dict(row) if row else None


def get_txn_status(txn_id):
    with db.connect(write=True) as conn:
        txn = db.transaction(conn, txn_id)
        bank = conn.execute("SELECT * FROM banks WHERE id = ?", (txn["bank_id"],)).fetchone()
        if bank["circuit_open"]:
            result = {"status": "BANK_ERROR", "circuit_open": True, "skipped": True}
        else:
            try:
                result = BANK.get_status(conn, txn)
            except BankTechnicalError:
                errors = bank["consecutive_errors"] + 1
                opened = errors >= config.CIRCUIT_BREAKER_CONSECUTIVE_ERRORS
                conn.execute("UPDATE banks SET consecutive_errors = ?, circuit_open = ? WHERE id = ?",
                             (errors, opened, txn["bank_id"]))
                result = {"status": "BANK_ERROR", "consecutive_errors": errors, "circuit_open": opened}
            else:
                conn.execute("UPDATE banks SET consecutive_errors = 0 WHERE id = ?", (txn["bank_id"],))
        conn.execute("UPDATE transactions SET bank_status = ?, signature = ? WHERE id = ?",
                     (result["status"], result.get("reason"), txn_id))
        logged = log(conn, txn_id, "INVESTIGATE", "get_txn_status", result)
        if result["status"] == "FAILED" or result.get("consecutive_errors"):
            detected_failure(conn, txn, result)
        return logged


def cross_check_merchant(txn_id):
    with db.connect(write=True) as conn:
        txn = db.transaction(conn, txn_id)
        result = MERCHANT.get_order_status(txn)
        result["mismatch"] = policy.mismatch(txn["bank_status"], result["status"])
        return log(conn, txn_id, "INVESTIGATE", "cross_check_merchant", result)


def evaluate(conn, txn):
    bank = conn.execute("SELECT circuit_open FROM banks WHERE id = ?", (txn["bank_id"],)).fetchone()
    merchant = MERCHANT.get_order_status(txn)["status"]
    return policy.evaluate(txn, {
        "bank_status": txn["bank_status"], "merchant_status": merchant,
        "credits_today": ledger.credits_today(conn, txn["user_id"]),
        "existing_credit": bool(ledger.credit_amount(conn, txn["id"])),
        "circuit_open": bool(bank["circuit_open"]),
    })


def check_credit_eligibility(txn_id):
    with db.connect(write=True) as conn:
        return log(conn, txn_id, "DECIDE", "check_credit_eligibility",
                   asdict(evaluate(conn, db.transaction(conn, txn_id))))


def issue_provisional_credit(txn_id):
    with db.connect(write=True) as conn:
        txn = db.transaction(conn, txn_id)
        decision = evaluate(conn, txn)
        if decision.action != policy.CREDIT:
            result = {"error": "Credit declined", **asdict(decision)}
        else:
            ledger.add_provisional_credit(conn, txn)
            conn.execute("UPDATE transactions SET outcome = 'AUTO_CREDITED' WHERE id = ?", (txn_id,))
            result = {"amount_inr": txn["amount_inr"], "balance": ledger.balance(conn, txn["user_id"])}
        return log(conn, txn_id, "ACT", "issue_provisional_credit", result)


def reconcile(txn_id):
    with db.connect(write=True) as conn:
        result = ledger.reconcile(conn, db.transaction(conn, txn_id))
        return log(conn, txn_id, "ACT", "reconcile", result)


def notify_customer(user_id, txn_id, message, language):
    with db.connect(write=True) as conn:
        return record_notification(conn, user_id, txn_id, message, language)


def record_notification(conn, user_id, txn_id, message, language):
    txn = db.transaction(conn, txn_id)
    if txn["user_id"] != user_id:
        return log(conn, txn_id, "ACT", "notify_customer", {"error": "Wrong customer"})
    added = conn.execute(
        "INSERT INTO notifications(user_id, txn_id, language, text) VALUES (?, ?, ?, ?)",
        (user_id, txn_id, language, message),
    )
    return log(conn, txn_id, "ACT", "notify_customer", {"notification_id": added.lastrowid, "language": language})


def open_case(txn_id, summary=None, *, refresh=False):
    with db.connect(write=True) as conn:
        action = "refresh_case_evidence" if refresh else "open_case"
        txn = db.transaction(conn, txn_id)
        decision = evaluate(conn, txn)
        if decision.action != policy.INFORM_AND_CASE:
            return log(conn, txn_id, "ESCALATE", action, {"error": "Case declined"})
        category = decision.case_category
        timeline = [event_payload(row) for row in conn.execute(
            "SELECT * FROM agent_events WHERE txn_id = ? ORDER BY id", (txn_id,),
        )]
        entries = [dict(row) for row in conn.execute("SELECT * FROM ledger WHERE txn_id = ?", (txn_id,))]
        evidence = {
            "bank_status": txn["bank_status"], "merchant_status": MERCHANT.get_order_status(txn)["status"],
            "timeline": timeline, "ledger": entries, "reasons": decision.reasons,
        }
        case_id = conn.execute("""
            INSERT INTO cases(txn_id, category, summary, evidence_json, rbi_compensation_due_inr)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(txn_id) DO UPDATE SET category = excluded.category, summary = excluded.summary,
                evidence_json = excluded.evidence_json,
                rbi_compensation_due_inr = excluded.rbi_compensation_due_inr
            RETURNING id
        """, (txn_id, category, summary or CASE_SUMMARIES[category],
              json.dumps(evidence), policy.rbi_compensation_due(txn))).fetchone()[0]
        conn.execute("UPDATE transactions SET outcome = 'ESCALATED' WHERE id = ?", (txn_id,))
        return log(conn, txn_id, "ESCALATE", action, {"case_id": case_id, "category": category})


def mark_informed(txn_id):
    with db.connect(write=True) as conn:
        conn.execute("UPDATE transactions SET outcome = 'INFORMED' WHERE id = ? AND outcome = 'NONE'", (txn_id,))


def event_payload(row):
    result = dict(row)
    result["detail"] = json.loads(result.pop("detail_json"))
    return result

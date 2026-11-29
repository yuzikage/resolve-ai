import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, db, ledger, policy, tools
from .merchant_messages import TEXT

SCENARIOS = json.loads(Path(__file__).with_name("merchant_scenarios.json").read_text(encoding="utf-8"))

ACTIONS = {
    "protect": "Verify and issue temporary credits",
    "original_paid": "Original payment arrives",
    "reverse": "Bank confirms reversal",
    "overdue": "Advance past due date",
    "replacement_paid": "Pay again in simulation",
    "duplicate": "Second payment arrives",
    "dispute": "Send to specialist",
}

STEPS = {
    ("M1", "CHECKING"): ("protect", "original_paid", "reverse"),
    ("M1", "PROTECTED"): ("original_paid", "reverse"),
    ("M1", "DUE"): ("overdue", "replacement_paid", "dispute"),
    ("M1", "OVERDUE"): ("replacement_paid", "dispute"),
    ("M2", "CHECKING"): ("original_paid",),
    ("M3", "CHECKING"): ("original_paid",),
    ("M3", "PAID"): ("duplicate",),
    ("M4", "CANCELLED_PENDING"): ("reverse",),
    ("M5", "CHECKING"): ("dispute",),
}


class Conflict(ValueError):
    pass


def write_status(conn, txn_id, status, *, due_at=None):
    conn.execute("UPDATE merchant_orders SET status = ?, due_at = ? WHERE txn_id = ?",
                 (status, due_at, txn_id))


def customer_note(conn, txn, key, case_id=None):
    user_id = txn["user_id"]
    language = conn.execute("SELECT language FROM users WHERE id = ?", (user_id,)).fetchone()[0]
    message = TEXT[language][key].format(
        amount=f'{txn["amount_inr"]:,}', merchant=txn["merchant_id"], case_id=case_id,
    )
    tools.record_notification(conn, user_id, txn["id"], message, language)


def milestone(conn, txn_id, stage, title, detail):
    tools.log(conn, txn_id, stage, "merchant_journey", {"title": title, "description": detail})


def create(scenario_id):
    spec = SCENARIOS[scenario_id]
    user_id = spec["customer_id"]
    with db.connect(write=True) as conn:
        db.require_checkout(conn, user_id)
        number = conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE scenario_id = ?", (scenario_id,),
        ).fetchone()[0] + 1
        txn_id = f"{scenario_id}-{number}"
        status = "CANCELLED_PENDING" if spec["fulfillment"] == "CANCELLED" else "CHECKING"
        conn.execute("""
            INSERT INTO transactions(id, user_id, bank_id, merchant_id, amount_inr, type, age_days,
                bank_script_json, merchant_status, signature, bank_status, scenario_id, outcome)
            VALUES (?, ?, 'bank-a', ?, ?, 'P2M', 0, '["DEBIT_CONFIRMED"]', 'UNPAID',
                'DEBITED_NOT_CREDITED', 'DEBIT_CONFIRMED', ?, 'INFORMED')
        """, (txn_id, user_id, spec["merchant"], spec["amount_inr"], scenario_id))
        conn.execute("INSERT INTO merchant_orders(txn_id, fulfillment, status) VALUES (?, ?, ?)",
                     (txn_id, spec["fulfillment"], status))
        milestone(conn, txn_id, "DETECT", "Checkout flagged", spec["story"])
        customer_note(conn, db.transaction(conn, txn_id), "cancelled_pending" if status == "CANCELLED_PENDING" else "checking")
    return txn_id


def merchant_amount(conn, txn_id, kind):
    row = conn.execute("SELECT amount_inr FROM merchant_ledger WHERE txn_id = ? AND kind = ?",
                       (txn_id, kind)).fetchone()
    return row[0] if row else 0


def merchant_entry(conn, txn_id, kind, amount):
    conn.execute("INSERT INTO merchant_ledger(txn_id, kind, amount_inr) VALUES (?, ?, ?)",
                 (txn_id, kind, amount))


def protect(conn, txn, order):
    txn_id, amount = txn["id"], txn["amount_inr"]
    verified = (order["fulfillment"] == "DELIVERED" and txn["merchant_status"] == "UNPAID"
                and txn["bank_status"] == "DEBIT_CONFIRMED")
    if not verified:
        raise Conflict("Temporary credits require a verified debit and a delivered, unpaid order.")
    if amount > config.MERCHANT_ADVANCE_CAP_INR or amount * 2 > config.MERCHANT_COMBINED_ADVANCE_CAP_INR:
        raise Conflict("The bill exceeds the merchant advance or combined exposure cap.")
    circuit_open = conn.execute("SELECT circuit_open FROM banks WHERE id = ?", (txn["bank_id"],)).fetchone()[0]
    decision = policy.evaluate(txn, {
        "bank_status": txn["bank_status"], "merchant_status": txn["merchant_status"],
        "merchant_checkout_verified": verified, "circuit_open": bool(circuit_open),
        "existing_credit": bool(ledger.credit_amount(conn, txn_id)),
        "credits_today": ledger.credits_today(conn, txn["user_id"]),
    })
    if decision.action != policy.CREDIT:
        raise Conflict(decision.reasons[0])
    ledger.add_provisional_credit(conn, txn)
    merchant_entry(conn, txn_id, "ADVANCE", amount)
    write_status(conn, txn_id, "PROTECTED")
    conn.execute("UPDATE transactions SET outcome = 'AUTO_CREDITED' WHERE id = ?", (txn_id,))
    milestone(conn, txn_id, "ACT", "Both sides credited temporarily",
              "The simulated bank debit and the delivered, unpaid order passed the limits. The original payment is still being checked.")
    customer_note(conn, txn, "protected")


def record_receipt(conn, txn, kind):
    reference = f'{txn["id"]}-{kind.lower()}'
    conn.execute(
        "INSERT INTO merchant_receipts(reference, txn_id, kind, amount_inr) VALUES (?, ?, ?, ?)",
        (reference, txn["id"], kind, txn["amount_inr"]),
    )
    return reference


def settle_payment(conn, txn, *, replacement=False):
    txn_id, amount = txn["id"], txn["amount_inr"]
    kind = "REPLACEMENT" if replacement else "ORIGINAL"
    if replacement:
        milestone(conn, txn_id, "DECIDE", "Customer approved the replacement payment",
                  f"The customer authorized a new simulated payment of Rs {amount:,} on this bill.")
    ref = record_receipt(conn, txn, kind)
    merchant_entry(conn, txn_id, "PAYMENT", amount)
    if advance := merchant_amount(conn, txn_id, "ADVANCE"):
        merchant_entry(conn, txn_id, "ADVANCE_OFFSET", -advance)
    if not replacement:
        wallet_adjustment = ledger.adjust_credit(conn, txn)
        if wallet_adjustment.get("credited"):
            milestone(conn, txn_id, "ACT", "Customer wallet credit adjusted",
                      "The original payment settled. Any uncollected wallet amount is tracked separately.")
        conn.execute("UPDATE transactions SET bank_status = 'SUCCESS' WHERE id = ?", (txn_id,))
    conn.execute("UPDATE transactions SET merchant_status = 'PAID' WHERE id = ?", (txn_id,))
    write_status(conn, txn_id, "PAID")
    title = "Authorized replacement payment settled" if replacement else "Original payment matched to bill"
    milestone(conn, txn_id, "ACT", title,
              f"Verified simulated receipt {ref}. The merchant keeps one payment for the bill.")
    if advance:
        milestone(conn, txn_id, "ACT", "Merchant advance settled", "The matched payment offset the temporary advance.")
    customer_note(conn, txn, "replacement_paid" if replacement else "original_paid")


def bank_reversal(conn, txn, order):
    txn_id = txn["id"]
    wallet_adjustment = ledger.reconcile(conn, txn)
    conn.execute("UPDATE transactions SET bank_status = 'REVERSED' WHERE id = ?", (txn_id,))
    if order["fulfillment"] == "CANCELLED":
        write_status(conn, txn_id, "CANCELLED")
        milestone(conn, txn_id, "ACT", "Debit reversed for cancelled order", "The merchant did not dispatch the order. The customer owes nothing on this bill.")
        customer_note(conn, txn, "cancelled")
        return
    deadline = datetime.now(timezone.utc) + timedelta(hours=config.MERCHANT_REPAYMENT_GRACE_HOURS)
    write_status(conn, txn_id, "DUE", due_at=deadline.isoformat())
    milestone(conn, txn_id, "ACT", "Bank returned the original debit",
              "The delivered meal is still unpaid. Any customer wallet credit is adjusted, and a replacement payment needs customer approval.")
    if wallet_adjustment.get("receivable"):
        milestone(conn, txn_id, "ACT", "Uncollected wallet amount recorded",
                  "This amount is separate from the restaurant bill.")
    customer_note(conn, txn, "due")


def specialist_case(conn, txn, order, category):
    txn_id = txn["id"]
    receipts = [dict(row) for row in conn.execute("SELECT * FROM merchant_receipts WHERE txn_id = ?", (txn_id,))]
    entries = [dict(row) for row in conn.execute("SELECT * FROM merchant_ledger WHERE txn_id = ?", (txn_id,))]
    reason = ("Two different payment references matched the same bill." if category == "DUPLICATE_PAYMENT"
              else "The customer disputes the merchant’s claim that this bill is due.")
    evidence = {
        "bank_status": txn["bank_status"], "merchant_status": txn["merchant_status"],
        "fulfillment": order["fulfillment"], "receipts": receipts, "ledger": entries, "reasons": [reason],
    }
    case_id = conn.execute("""
        INSERT INTO cases(txn_id, category, summary, evidence_json, rbi_compensation_due_inr)
        VALUES (?, ?, ?, ?, 0) RETURNING id
    """, (txn_id, category, reason, json.dumps(evidence))).fetchone()[0]
    conn.execute("UPDATE transactions SET outcome = 'ESCALATED' WHERE id = ?", (txn_id,))
    milestone(conn, txn_id, "ESCALATE", f"Specialist case #{case_id}", reason)
    return case_id


def apply(txn_id, action):
    with db.connect(write=True) as conn:
        txn = db.transaction(conn, txn_id)
        order = conn.execute("SELECT * FROM merchant_orders WHERE txn_id = ?", (txn_id,)).fetchone()
        if order is None:
            raise KeyError(txn_id)
        if action not in STEPS.get((txn["scenario_id"], order["status"]), ()):
            raise Conflict("That step is unavailable for the current bill status.")
        if action == "protect":
            protect(conn, txn, order)
        elif action == "original_paid":
            settle_payment(conn, txn)
        elif action == "reverse":
            bank_reversal(conn, txn, order)
        elif action == "overdue":
            write_status(conn, txn_id, "OVERDUE", due_at=order["due_at"])
            milestone(conn, txn_id, "DECIDE", "Grace period elapsed in simulation",
                      "New simulated checkouts are paused. The customer can pay the existing bill or ask for help.")
            customer_note(conn, txn, "overdue")
        elif action == "replacement_paid":
            settle_payment(conn, txn, replacement=True)
        elif action == "duplicate":
            record_receipt(conn, txn, "DUPLICATE")
            case_id = specialist_case(conn, txn, order, "DUPLICATE_PAYMENT")
            write_status(conn, txn_id, "DUPLICATE_REVIEW")
            customer_note(conn, txn, "duplicate", case_id)
        elif action == "dispute":
            order_view = dict(order) | {"fulfillment": "DISPUTED"}
            case_id = specialist_case(conn, txn, order_view, "MERCHANT_DISPUTE")
            conn.execute("UPDATE merchant_orders SET fulfillment = 'DISPUTED' WHERE txn_id = ?", (txn_id,))
            write_status(conn, txn_id, "DISPUTED")
            customer_note(conn, txn, "disputed")


def overview():
    with db.connect() as conn:
        users = {row["id"]: row["name"] for row in conn.execute("SELECT id, name FROM users")}
        orders = dict(conn.execute("""
            SELECT t.scenario_id, o.txn_id FROM merchant_orders o JOIN transactions t ON t.id = o.txn_id
            ORDER BY t.rowid
        """).fetchall())
        return [
            {**spec, "id": key, "customer": users[spec["customer_id"]], "latest_order": orders.get(key)}
            for key, spec in SCENARIOS.items()
        ]


def read(txn_id):
    with db.connect() as conn:
        txn = db.transaction(conn, txn_id)
        row = conn.execute("SELECT * FROM merchant_orders WHERE txn_id = ?", (txn_id,)).fetchone()
        if row is None:
            raise KeyError(txn_id)
        order = dict(row)
        customer = dict(conn.execute("SELECT name, language FROM users WHERE id = ?", (txn["user_id"],)).fetchone())
        customer["wallet_balance"] = ledger.balance(conn, txn["user_id"])
        customer["checkout_paused"] = bool(db.overdue_order(conn, txn["user_id"]))
        customer["wallet_entries"] = [dict(entry) for entry in conn.execute("""
            SELECT id, kind, amount_inr FROM ledger WHERE txn_id = ? ORDER BY id
        """, (txn_id,))]
        entries = [dict(entry) for entry in conn.execute("""
            SELECT id, kind, amount_inr FROM merchant_ledger WHERE txn_id = ? ORDER BY id
        """, (txn_id,))]
        receipts = [dict(receipt) for receipt in conn.execute("""
            SELECT reference, kind, amount_inr FROM merchant_receipts WHERE txn_id = ? ORDER BY rowid
        """, (txn_id,))]
        case = conn.execute("SELECT id, category, summary, evidence_json FROM cases WHERE txn_id = ?", (txn_id,)).fetchone()
        if case:
            case = dict(case)
            case["evidence"] = json.loads(case.pop("evidence_json"))
        return {
            **order, "merchant": txn["merchant_id"], "amount_inr": txn["amount_inr"],
            "bank_status": txn["bank_status"], "merchant_status": txn["merchant_status"],
            "reversed": bool(txn["reversed"]), "grace_hours": config.MERCHANT_REPAYMENT_GRACE_HOURS,
            "customer": customer, "merchant_entries": entries, "receipts": receipts,
            "settlement_balance": sum(entry["amount_inr"] for entry in entries),
            "advance_outstanding": sum(entry["amount_inr"] for entry in entries if entry["kind"] != "PAYMENT"),
            "case": case,
            "actions": [{"id": key, "label": ACTIONS[key]} for key in STEPS.get((txn["scenario_id"], order["status"]), ())],
            "timeline": [tools.event_payload(event) for event in conn.execute("""
                SELECT * FROM agent_events WHERE txn_id = ? AND tool = 'merchant_journey' ORDER BY id
            """, (txn_id,))],
            "notifications": [dict(note) for note in conn.execute("""
                SELECT id, text, language, created_at FROM notifications WHERE txn_id = ? ORDER BY id
            """, (txn_id,))],
        }

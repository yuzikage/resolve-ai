import pytest
from fastapi.testclient import TestClient

from backend import config, db, merchant, policy
from backend.main import app


@pytest.fixture
def client(database, monkeypatch):
    monkeypatch.setattr(config, "NO_LLM", True)
    with TestClient(app) as http:
        yield http


def start(client, scenario):
    response = client.post(f"/api/merchant/scenarios/{scenario}/run")
    assert response.status_code == 201
    return response.json()


def step(client, order, action):
    response = client.post(f'/api/merchant/orders/{order["txn_id"]}/{action}')
    assert response.status_code == 200, response.text
    return response.json()


def test_restaurant_original_payment_reconciles_both_sides_once(client):
    order = start(client, "M1")
    assert order["settlement_balance"] == 0
    assert order["customer"]["wallet_balance"] == 1000
    order = step(client, order, "protect")
    assert order["status"] == "PROTECTED"
    assert order["customer"]["wallet_balance"] == 1300
    assert order["advance_outstanding"] == order["settlement_balance"] == 300
    order = step(client, order, "original_paid")
    assert order["status"] == "PAID" and not order["reversed"]
    assert order["customer"]["wallet_balance"] == 1000
    assert order["settlement_balance"] == 300 and order["advance_outstanding"] == 0
    assert [entry["amount_inr"] for entry in order["merchant_entries"]] == [300, 300, -300]
    assert len(order["receipts"]) == 1
    assert client.post(f'/api/merchant/orders/{order["txn_id"]}/original_paid').status_code == 409


def test_restaurant_reversal_grace_hold_and_authorized_repayment(client):
    order = start(client, "M1")
    assert client.post(f'/api/merchant/orders/{order["txn_id"]}/overdue').status_code == 409
    order = step(client, order, "protect")
    order = step(client, order, "reverse")
    assert order["status"] == "DUE" and order["due_at"]
    assert order["customer"]["wallet_balance"] == 1000
    assert not order["customer"]["checkout_paused"]
    assert order["advance_outstanding"] == 300
    order = step(client, order, "overdue")
    assert order["customer"]["checkout_paused"]
    assert client.post("/api/scenarios/S2/run").status_code == 409
    assert client.post("/api/merchant/scenarios/M4/run").status_code == 409
    assert client.get("/api/customer/u3").json()["overdue_order"] == order["txn_id"]
    assert start(client, "M2")["customer"]["name"] == "Asha"
    order = step(client, order, "replacement_paid")
    assert order["status"] == "PAID" and order["reversed"]
    assert order["settlement_balance"] == 300 and order["advance_outstanding"] == 0
    assert order["receipts"][0]["kind"] == "REPLACEMENT"
    assert not order["customer"]["checkout_paused"]
    assert client.get("/api/customer/u3").json()["overdue_order"] is None
    assert client.post("/api/scenarios/S2/run").status_code == 202


def test_dispute_lifts_only_its_hold_and_keeps_the_advance_outstanding(client):
    order = start(client, "M1")
    for action in ("protect", "reverse", "overdue", "dispute"):
        order = step(client, order, action)
    assert order["status"] == "DISPUTED"
    assert not order["customer"]["checkout_paused"]
    assert order["advance_outstanding"] == 300
    assert order["case"]["category"] == "MERCHANT_DISPUTE"
    assert not order["actions"]


def test_spent_customer_credit_is_separate_from_the_due_bill(client):
    order = step(client, start(client, "M1"), "protect")
    with db.connect(write=True) as conn:
        conn.execute("""
            INSERT INTO ledger(user_id, kind, amount_inr) VALUES ('u3', 'RECONCILE_DEBIT', -1250)
        """)
    order = step(client, order, "reverse")
    wallet = order["customer"]
    assert wallet["wallet_balance"] == 0
    assert [(entry["kind"], entry["amount_inr"]) for entry in wallet["wallet_entries"]][-2:] == [
        ("RECONCILE_DEBIT", -50), ("RECEIVABLE", 250),
    ]
    assert order["amount_inr"] == 300 and order["status"] == "DUE"
    order = step(client, order, "replacement_paid")
    assert order["receipts"][0]["amount_inr"] == 300
    assert order["customer"]["wallet_entries"] == wallet["wallet_entries"]


def test_dual_advance_respects_cap_and_needs_bank_evidence(client, monkeypatch):
    order = start(client, "M1")
    path = f'/api/merchant/orders/{order["txn_id"]}/protect'
    monkeypatch.setattr(config, "MERCHANT_COMBINED_ADVANCE_CAP_INR", 599)
    assert client.post(path).status_code == 409
    monkeypatch.setattr(config, "MERCHANT_COMBINED_ADVANCE_CAP_INR", 600)
    with db.connect(write=True) as conn:
        conn.execute("UPDATE transactions SET bank_status = 'PENDING' WHERE id = ?", (order["txn_id"],))
    assert client.post(path).status_code == 409
    current = client.get(f'/api/merchant/orders/{order["txn_id"]}').json()
    assert current["status"] == "CHECKING"
    assert not current["merchant_entries"] and not current["customer"]["wallet_entries"]


def test_grocery_shop_matches_payment_without_an_advance(client):
    order = step(client, start(client, "M2"), "original_paid")
    assert order["status"] == "PAID" and order["settlement_balance"] == 250
    assert [row["kind"] for row in order["merchant_entries"]] == ["PAYMENT"]
    assert not order["customer"]["wallet_entries"]
    assert order["notifications"][-1]["language"] == "hi"


def test_salon_duplicate_adds_second_reference_to_case_without_paying_bill_twice(client):
    order = step(client, start(client, "M3"), "original_paid")
    order = step(client, order, "duplicate")
    assert order["status"] == "DUPLICATE_REVIEW" and order["settlement_balance"] == 350
    assert len({receipt["reference"] for receipt in order["case"]["evidence"]["receipts"]}) == 2
    assert order["case"]["category"] == "DUPLICATE_PAYMENT"
    assert not order["customer"]["checkout_paused"]
    assert order["notifications"][-1]["language"] == "gu"


def test_cancelled_and_disputed_orders_do_not_create_payment_requests(client):
    cancelled = step(client, start(client, "M4"), "reverse")
    assert cancelled["status"] == "CANCELLED" and not cancelled["actions"]
    assert not cancelled["due_at"] and not cancelled["merchant_entries"]
    disputed = step(client, start(client, "M5"), "dispute")
    assert disputed["status"] == "DISPUTED"
    assert disputed["case"]["evidence"]["fulfillment"] == "DISPUTED"
    assert not disputed["merchant_entries"] and not disputed["customer"]["checkout_paused"]
    assert client.post("/api/sim/reset").status_code == 200
    assert all(item["latest_order"] is None for item in client.get("/api/merchant/scenarios").json())


def test_confirmed_debit_only_allows_credit_with_merchant_verification(database):
    order_id = merchant.create("M1")
    with db.connect() as conn:
        txn = db.transaction(conn, order_id)
    evidence = {
        "bank_status": "DEBIT_CONFIRMED", "merchant_status": "UNPAID", "credits_today": 0,
        "circuit_open": False, "existing_credit": False,
    }
    assert policy.evaluate(txn, evidence).action == policy.INFORM_ONLY
    assert policy.evaluate(txn, evidence | {"merchant_checkout_verified": True}).action == policy.CREDIT

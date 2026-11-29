import pytest

from backend import policy

TXN = {"type": "P2M", "amount_inr": 500, "signature": "DEBITED_NOT_CREDITED",
       "claim_type": "NONE", "age_days": 0}
CTX = {"bank_status": "FAILED", "merchant_status": "UNPAID", "credits_today": 0,
       "circuit_open": False, "existing_credit": False}


@pytest.mark.parametrize(("txn", "ctx", "action", "category"), [
    ({}, {}, "CREDIT", None),
    ({"type": "P2P"}, {}, "INFORM_ONLY", None),
    ({"amount_inr": 501}, {}, "INFORM_AND_CASE", "OVER_LIMIT"),
    ({"claim_type": "FRAUD"}, {}, "INFORM_AND_CASE", "FRAUD"),
    ({"claim_type": "GOODS_NOT_DELIVERED"}, {}, "INFORM_AND_CASE", "GOODS_NOT_DELIVERED"),
    ({"claim_type": "CHARGEBACK_LIMIT"}, {}, "INFORM_AND_CASE", "CHARGEBACK_LIMIT"),
    ({"signature": None}, {}, "INFORM_ONLY", None),
    ({}, {"bank_status": "PENDING"}, "INFORM_ONLY", None),
    ({}, {"merchant_status": "NOT_VISIBLE"}, "INFORM_ONLY", None),
    ({}, {"credits_today": 2}, "INFORM_AND_CASE", "RATE_LIMITED"),
    ({}, {"circuit_open": True}, "INFORM_AND_CASE", "BANK_UNAVAILABLE"),
    ({}, {"existing_credit": True}, "INFORM_ONLY", None),
    ({"amount_inr": 1200}, {"bank_status": "SUCCESS", "merchant_status": "FAILED"}, "INFORM_AND_CASE", "AMBIGUOUS"),
    ({"age_days": 5}, {"bank_status": "PENDING"}, "INFORM_ONLY", None),
    ({"age_days": 6}, {"bank_status": "PENDING"}, "INFORM_AND_CASE", "AMBIGUOUS"),
])
def test_evaluate(txn, ctx, action, category):
    result = policy.evaluate(TXN | txn, CTX | ctx)
    assert (result.action, result.case_category) == (action, category)
    assert result.reasons


@pytest.mark.parametrize(("kind", "age", "expected"), [("P2P", 1, 0), ("P2P", 3, 200), ("P2M", 4, 0), ("P2M", 6, 100)])
def test_compensation(kind, age, expected):
    assert policy.rbi_compensation_due({"type": kind, "age_days": age}) == expected

from dataclasses import dataclass

from . import config

CREDIT = "CREDIT"
INFORM_ONLY = "INFORM_ONLY"
INFORM_AND_CASE = "INFORM_AND_CASE"


@dataclass(frozen=True)
class Decision:
    action: str
    reasons: list[str]
    case_category: str | None = None


def tat_days(txn):
    return config.TAT_P2P_DAYS if txn["type"] == "P2P" else config.TAT_P2M_DAYS


def rbi_compensation_due(txn):
    return max(0, txn["age_days"] - tat_days(txn)) * config.COMPENSATION_PER_DAY_INR


def mismatch(bank, merchant):
    return (bank == "SUCCESS" and merchant in {"UNPAID", "FAILED"}
            or bank == "FAILED" and merchant == "PAID")


def evaluate(txn, ctx):
    def case(category, reason):
        return Decision(INFORM_AND_CASE, [reason], category)

    if ctx["existing_credit"] or txn.get("reversed"):
        return Decision(INFORM_ONLY, ["Payment already handled"])
    claim = txn["claim_type"]
    if claim != "NONE":
        return case(claim, "Claim requires specialist review")
    if mismatch(ctx["bank_status"], ctx["merchant_status"]):
        return case("AMBIGUOUS", "Bank and merchant statuses disagree")
    if txn["amount_inr"] > config.CREDIT_CAP_INR:
        return case("OVER_LIMIT", "Amount exceeds the provisional credit cap")
    if ctx["circuit_open"]:
        return case("BANK_UNAVAILABLE", "Bank circuit is open")
    bank_confirmed = (ctx["bank_status"] == "FAILED"
                      or ctx.get("merchant_checkout_verified") and ctx["bank_status"] == "DEBIT_CONFIRMED")
    safe = (txn["type"] == "P2M" and bank_confirmed
            and txn["signature"] in config.SAFE_FAILURE_SIGNATURES
            and ctx["merchant_status"] in {"UNPAID", "FAILED"})
    if safe:
        if ctx["credits_today"] >= config.MAX_PROVISIONAL_CREDITS_PER_USER_PER_DAY:
            return case("RATE_LIMITED", "Daily provisional credit limit reached")
        return Decision(CREDIT, ["Simulated bank and merchant signals agree"])
    if txn["age_days"] > tat_days(txn):
        return case("AMBIGUOUS", "Sources are inconclusive past the RBI window")
    return Decision(INFORM_ONLY, ["Waiting for conclusive evidence"])

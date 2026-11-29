from . import db, ledger, messages, policy, tools


def context(txn_id):
    with db.connect() as conn:
        txn = db.transaction(conn, txn_id)
        language = conn.execute("SELECT language FROM users WHERE id = ?", (txn["user_id"],)).fetchone()[0]
        return txn, language


class Event:
    def __init__(self, txn_id, trigger):
        self.txn_id = txn_id
        self.trigger = trigger
        self.txn, self.language = context(txn_id)
        self.results = {}
        self.notification = None
        tools.detect(txn_id, trigger)

    def call(self, name):
        if name not in self.results:
            self.results[name] = getattr(tools, name)(self.txn_id)
        return self.results[name]

    def next_tool(self):
        for name in ("get_txn_status", "cross_check_merchant", "check_credit_eligibility"):
            if name == "cross_check_merchant" and self.txn["type"] != "P2M":
                continue
            if name not in self.results:
                return name
        decision = self.results["check_credit_eligibility"]["action"]
        if decision == policy.CREDIT and "issue_provisional_credit" not in self.results:
            return "issue_provisional_credit"
        if decision == policy.INFORM_AND_CASE and "open_case" not in self.results:
            return "open_case"
        if "error" in self.results.get("issue_provisional_credit", {}) and "open_case" not in self.results:
            if self.results["issue_provisional_credit"]["action"] == policy.INFORM_AND_CASE:
                return "open_case"
        return "notify_customer" if self.notification is None else None

    def template(self):
        bank = self.results["get_txn_status"]["status"]
        case = self.results.get("open_case", {})
        credit = self.results.get("issue_provisional_credit", {})
        with db.connect() as conn:
            txn = db.transaction(conn, self.txn_id)
            credited = ledger.credit_amount(conn, self.txn_id)
        if txn["reversed"] and credited:
            return "RECONCILED", None
        if "balance" in credit or credited:
            return "CREDITED", None
        if "case_id" in case:
            merchant = self.results.get("cross_check_merchant", {})
            return messages.case_template(case["category"], bank, merchant), case["case_id"]
        if bank == "BANK_ERROR":
            return "CHECKING", None
        return "INFORM", None

    def notify(self, text=None):
        if self.notification is None:
            key, case_id = self.template()
            if key in {"INFORM", "CHECKING"}:
                tools.mark_informed(self.txn_id)
                status = self.results["get_txn_status"]["status"]
                if self.trigger == "poll" and status == self.txn["bank_status"]:
                    self.notification = {"unchanged": True}
                    return self.notification
            if not text or key in messages.EXACT_TEMPLATES:
                text = messages.render(key, self.txn, self.language, case_id)
            self.notification = tools.notify_customer(self.txn["user_id"], self.txn_id, text, self.language)
        return self.notification

    def result(self):
        bank = self.results["get_txn_status"]
        decision = self.results["check_credit_eligibility"]
        waiting = (decision["action"] == policy.INFORM_ONLY and self.template()[0] in {"INFORM", "CHECKING"})
        follow_up = (self.trigger == "payment" and bank["status"] == "PENDING"
                     and self.results.get("open_case", {}).get("category") == "OVER_LIMIT")
        return {"poll": waiting and bank["status"] in {"PENDING", "BANK_ERROR"} or follow_up,
                "case_follow_up": follow_up, "notification": self.notification}


def finish(event):
    while name := event.next_tool():
        if name == "notify_customer":
            event.notify()
        else:
            event.call(name)
    return event.result()


async def run(txn_id, trigger, customer_message=None):
    if trigger == "case follow-up":
        tools.detect(txn_id, trigger)
        bank = tools.get_txn_status(txn_id)
        case = tools.open_case(txn_id, refresh=True)
        waiting = bank["status"] == "PENDING"
        notification = None
        if bank["status"] == "FAILED" and case.get("category") == "OVER_LIMIT":
            txn, language = context(txn_id)
            text = messages.render("OVER_LIMIT_CONFIRMED", txn, language, case["case_id"])
            notification = tools.notify_customer(txn["user_id"], txn_id, text, language)
        return {"poll": waiting, "case_follow_up": waiting, "notification": notification}
    return finish(Event(txn_id, trigger))


def handle_reversal(txn_id):
    txn, language = context(txn_id)
    result = tools.reconcile(txn_id)
    if result.get("credited"):
        tools.notify_customer(txn["user_id"], txn_id, messages.render("RECONCILED", txn, language), language)

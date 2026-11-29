import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from . import config, db

SCENARIOS = json.loads(Path(__file__).with_name("scenarios.json").read_text(encoding="utf-8"))


class BankTechnicalError(Exception):
    pass


class UdirAdapter:
    def get_status(self, conn, txn):
        script = json.loads(txn["bank_script_json"])
        cursor = txn["bank_cursor"]
        reply = script[min(cursor, len(script) - 1)]
        conn.execute("UPDATE transactions SET bank_cursor = ? WHERE id = ?", (cursor + 1, txn["id"]))
        if reply == "TECHNICAL_ERROR":
            raise BankTechnicalError
        result = {"status": reply} if isinstance(reply, str) else reply
        return {**result, "as_of": datetime.now(timezone.utc).isoformat()}


class MerchantAdapter:
    def get_order_status(self, txn):
        return {"status": txn["merchant_status"] if txn["type"] == "P2M" else "NOT_VISIBLE"}


class ReversalWebhook:
    def __init__(self, handler):
        self.handler = handler

    async def fire(self, txn_id, delay, scale):
        await asyncio.sleep(delay / scale)
        self.handler(txn_id)


class ScenarioRunner:
    def __init__(self, handle_event, handle_reversal):
        self.handle_event = handle_event
        self.webhook = ReversalWebhook(handle_reversal)
        self.time_scale = config.TIME_SCALE
        self.tasks = set()
        self.locks = {}
        self.control = asyncio.Lock()

    def spawn(self, coro):
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    async def drain(self):
        while self.tasks:
            await asyncio.gather(*self.tasks)

    async def stop(self):
        tasks = tuple(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def reset(self):
        async with self.control:
            await self.stop()
            self.locks.clear()
            self.time_scale = config.TIME_SCALE
            db.reset()

    async def start(self, scenario_id, *, pace=None):
        specs = SCENARIOS[scenario_id]["transactions"]
        scales = {
            "walkthrough": config.WALKTHROUGH_TIME_SCALE,
            "standard": config.TIME_SCALE,
            "fast": config.FAST_TIME_SCALE,
        }
        async with self.control:
            with db.connect(write=True) as conn:
                for spec in specs:
                    db.require_checkout(conn, spec["user_id"])
                count = conn.execute(
                    "SELECT COUNT(*) FROM transactions WHERE scenario_id = ?", (scenario_id,),
                ).fetchone()[0]
                ids = []
                for index, spec in enumerate(specs, start=count + 1):
                    txn_id = f"{scenario_id}-{index}"
                    conn.execute("""
                        INSERT INTO transactions(id, user_id, bank_id, merchant_id, amount_inr,
                            type, age_days, bank_script_json, merchant_status, claim_type, scenario_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (txn_id, spec["user_id"], spec.get("bank_id", "bank-a"),
                          spec.get("merchant_id", "Demo Store"), spec["amount_inr"],
                          spec.get("type", "P2M"), spec.get("age_days", 0),
                          json.dumps(spec["bank_script"]), spec.get("merchant_status", "UNPAID"),
                          spec.get("claim_type", "NONE"), scenario_id))
                    ids.append(txn_id)
            scale = scales.get(pace, self.time_scale)
            self.spawn(self.run(list(zip(ids, specs)), scale, walkthrough=pace == "walkthrough"))
        return ids

    async def event(self, txn_id, trigger, customer_message=None):
        lock = self.locks.setdefault(txn_id, asyncio.Lock())
        async with lock:
            return await self.handle_event(txn_id, trigger, customer_message)

    async def run(self, rows, scale, *, walkthrough=False):
        for txn_id, spec in rows:
            if walkthrough:
                await asyncio.sleep(config.WALKTHROUGH_CHECKOUT_SECONDS)
            result = await self.event(txn_id, "payment")
            while result["poll"]:
                scenario_id = txn_id.split("-", 1)[0]
                delay = config.PENDING_POLL_AFTER_SECONDS
                if config.DEMO_MODE:
                    delay = config.DEMO_POLL_SECONDS_BY_SCENARIO.get(scenario_id, config.DEMO_POLL_AFTER_SECONDS)
                await asyncio.sleep(delay / scale)
                trigger = "case follow-up" if result.get("case_follow_up") else "poll"
                result = await self.event(txn_id, trigger)
            if spec.get("fire_webhook", True) and "webhook_after" in spec:
                self.spawn(self.webhook.fire(txn_id, spec["webhook_after"], scale))

    async def chat(self, user_id, text):
        async with self.control:
            with db.connect() as conn:
                row = conn.execute("SELECT id FROM transactions WHERE user_id = ? ORDER BY rowid DESC LIMIT 1",
                                   (user_id,)).fetchone()
                if row is None:
                    raise KeyError(user_id)
                if conn.execute("SELECT 1 FROM merchant_orders WHERE txn_id = ?", (row["id"],)).fetchone():
                    raise ValueError("Open Merchant journeys to view or resolve this bill.")
            task = self.spawn(self.event(row["id"], "customer message", text))
        return await task

import asyncio

from backend import config, db, ledger, pipeline, tools
from backend.simulator import ScenarioRunner


def test_s1_informs_then_credits_and_reconciles(database):
    async def scenario():
        runner = ScenarioRunner(pipeline.run, pipeline.handle_reversal)
        runner.time_scale = 100
        txn_id, = await runner.start("S1")
        await runner.drain()
        return txn_id

    txn_id = asyncio.run(scenario())
    with db.connect() as conn:
        assert ledger.balance(conn, "u1") == 1000
        assert db.transaction(conn, txn_id)["outcome"] == "AUTO_CREDITED"
        assert [tuple(row) for row in conn.execute(
            "SELECT kind, amount_inr FROM ledger WHERE txn_id = ? ORDER BY id", (txn_id,),
        )] == [("PROVISIONAL_CREDIT", 300), ("RECONCILE_DEBIT", -300)]
        assert conn.execute("SELECT COUNT(*) FROM notifications WHERE language = 'hi'").fetchone()[0] == 3


def test_s2_opens_one_case_without_credit(database):
    async def scenario():
        runner = ScenarioRunner(pipeline.run, pipeline.handle_reversal)
        runner.time_scale = 1000
        await runner.start("S2")
        await runner.drain()

    asyncio.run(scenario())
    with db.connect() as conn:
        assert [row[0] for row in conn.execute("SELECT category FROM cases")] == ["OVER_LIMIT"]
        assert conn.execute("SELECT COUNT(*) FROM ledger WHERE kind = 'PROVISIONAL_CREDIT'").fetchone()[0] == 0
        opening, confirmed = [row[0] for row in conn.execute("SELECT text FROM notifications ORDER BY id")]
        case_id = conn.execute("SELECT id FROM cases").fetchone()[0]
        assert "waiting for the bank" in opening
        assert "bank confirmed" in confirmed
        assert f"Rs {config.CREDIT_CAP_INR:,} wallet credit limit" in confirmed
        assert all(f"#{case_id}" in note for note in (opening, confirmed))
        assert '"bank_status": "FAILED"' in conn.execute("SELECT evidence_json FROM cases").fetchone()[0]
        actions = [row[0] for row in conn.execute(
            "SELECT tool FROM agent_events WHERE stage = 'ESCALATE' ORDER BY id",
        )]
        assert actions == ["open_case", "refresh_case_evidence"]


def test_s6_refuses_third_credit(database):
    async def scenario():
        runner = ScenarioRunner(pipeline.run, pipeline.handle_reversal)
        ids = await runner.start("S6")
        await runner.drain()
        return ids

    ids = asyncio.run(scenario())
    with db.connect() as conn:
        assert [db.transaction(conn, txn_id)["outcome"] for txn_id in ids] == [
            "AUTO_CREDITED", "AUTO_CREDITED", "ESCALATED",
        ]
        assert ledger.balance(conn, "u2") == 1200
        assert conn.execute("SELECT txn_id, category FROM cases").fetchone()[:] == (ids[-1], "RATE_LIMITED")
        text, language = conn.execute(
            "SELECT text, language FROM notifications WHERE txn_id = ?", (ids[-1],),
        ).fetchone()
        assert language == "gu"
        assert f"{config.MAX_PROVISIONAL_CREDITS_PER_USER_PER_DAY} ક્રેડિટ" in text


def test_s5_opens_circuit_and_skips_subsequent_bank_calls(database):
    async def scenario():
        runner = ScenarioRunner(pipeline.run, pipeline.handle_reversal)
        runner.time_scale = 100
        txn_id, = await runner.start("S5")
        await runner.drain()
        return txn_id

    txn_id = asyncio.run(scenario())
    with db.connect() as conn:
        statuses = [tools.event_payload(row)["detail"] for row in conn.execute(
            "SELECT * FROM agent_events WHERE tool = 'get_txn_status' ORDER BY id",
        )]
        assert [item["status"] for item in statuses] == ["BANK_ERROR"] * 3
        assert [item["circuit_open"] for item in statuses] == [False, False, True]
        assert conn.execute("SELECT category FROM cases").fetchone()[0] == "BANK_UNAVAILABLE"
        checking, escalated = [row[0] for row in conn.execute("SELECT text FROM notifications ORDER BY id")]
        assert "अभी जवाब नहीं" in checking
        assert "हमारी टीम मामला #" in escalated
    assert tools.get_txn_status(txn_id)["skipped"]
    with db.connect() as conn:
        assert db.transaction(conn, txn_id)["bank_cursor"] == 3


def test_s3_preserves_both_sides_of_the_mismatch(database):
    async def scenario():
        runner = ScenarioRunner(pipeline.run, pipeline.handle_reversal)
        await runner.start("S3")
        await runner.drain()

    asyncio.run(scenario())
    with db.connect() as conn:
        case = conn.execute("SELECT category, evidence_json FROM cases").fetchone()
        assert case["category"] == "AMBIGUOUS"
        assert '"bank_status": "SUCCESS"' in case["evidence_json"]
        assert '"merchant_status": "FAILED"' in case["evidence_json"]
        assert ledger.balance(conn, "u3") == 1000
        text = conn.execute("SELECT text FROM notifications").fetchone()[0]
        assert "went through, but the shop says it failed" in text


def test_s4_polls_and_bank_alert_counts_distinct_failures(database):
    async def scenario():
        runner = ScenarioRunner(pipeline.run, pipeline.handle_reversal)
        runner.time_scale = 100
        for scenario_id in ("S4", "S4", "S5"):
            await runner.start(scenario_id)
            await runner.drain()

    asyncio.run(scenario())
    with db.connect() as conn:
        assert ledger.balance(conn, "u2") == 1500
        triggers = [tools.event_payload(row)["detail"]["trigger"] for row in conn.execute(
            "SELECT * FROM agent_events WHERE stage = 'DETECT' AND txn_id = 'S4-1' ORDER BY id"
        )]
        assert triggers == ["payment", "poll", "poll"]
        assert tools.systemic_alert(conn) == {"bank": "Bank X", "failures": 3}
        assert conn.execute("SELECT COUNT(*) FROM agent_events WHERE stage = 'LEARN'").fetchone()[0] == 1

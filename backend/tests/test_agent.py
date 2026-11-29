import asyncio
import json

import httpx
import pytest

from backend import agent, config, db, llm
from backend.simulator import ScenarioRunner


def test_partial_model_run_does_not_advance_bank_script_twice(database, monkeypatch):
    class Partial:
        async def respond(self, messages, tools, expected):
            if expected != "get_txn_status":
                raise TimeoutError
            return {"role": "assistant", "tool_calls": [{
                "id": "call", "type": "function",
                "function": {"name": expected, "arguments": "{}"},
            }]}

    monkeypatch.setattr(config, "NO_LLM", False)
    monkeypatch.setattr(llm, "create", lambda *args: Partial())

    async def scenario():
        runner = ScenarioRunner(agent.run, agent.pipeline.handle_reversal)
        runner.time_scale = 100
        txn_id, = await runner.start("S1")
        await runner.drain()
        return txn_id

    txn_id = asyncio.run(scenario())
    with db.connect() as conn:
        txn = db.transaction(conn, txn_id)
        assert txn["bank_cursor"] == 2
        assert txn["outcome"] == "AUTO_CREDITED"
        assert conn.execute("SELECT COUNT(*) FROM notifications WHERE txn_id = ?", (txn_id,)).fetchone()[0] == 3


def test_recorded_response_replays_without_a_client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RECORD", True)
    monkeypatch.setattr(config, "OPENROUTER_MODEL", config.FAST_MODEL)
    monkeypatch.setattr(config, "OPENROUTER_FALLBACK_MODELS", config.AGENT_MODEL)

    def respond(request):
        assert request.url.path == "/api/v1/chat/completions"
        payload = json.loads(request.content)
        assert payload["models"] == [config.FAST_MODEL, config.AGENT_MODEL]
        assert "model" not in payload
        return httpx.Response(200, json={"choices": [{"message": {"content": "Updated the customer."}}]})

    async def record():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            live = llm.RealLLM(client, "test-key", tmp_path / "record.jsonl", 1)
            expected = await live.respond([], [], None)
        replay = llm.ReplayLLM(tmp_path / "record.jsonl", 1)
        assert await replay.respond([], [], None) == expected

    asyncio.run(record())


def test_openrouter_model_selection_stays_free():
    assert llm.model_selection("openrouter/free", "") == {"model": "openrouter/free"}
    assert llm.model_selection(config.FAST_MODEL, config.FAST_MODEL) == {"model": config.FAST_MODEL}
    with pytest.raises(ValueError, match="free variant"):
        llm.model_selection(config.FAST_MODEL, "google/gemma-4-31b-it")


def test_model_cannot_replace_an_explicit_case_update(database, monkeypatch):
    class GenericMessageModel:
        async def respond(self, conversation, tools, expected):
            if expected is None:
                return {"role": "assistant", "content": "Updated the customer."}
            arguments = {"message": "Your case needs a closer look."} if expected == "notify_customer" else {}
            return {"role": "assistant", "tool_calls": [{
                "id": expected, "type": "function",
                "function": {"name": expected, "arguments": json.dumps(arguments)},
            }]}

    monkeypatch.setattr(config, "NO_LLM", False)
    monkeypatch.setattr(llm, "create", lambda *args: GenericMessageModel())

    async def scenario():
        runner = ScenarioRunner(agent.run, agent.pipeline.handle_reversal)
        runner.time_scale = 100
        await runner.start("S2")
        await runner.drain()

    asyncio.run(scenario())
    with db.connect() as conn:
        opening, confirmed = [row[0] for row in conn.execute("SELECT text FROM notifications ORDER BY id")]
        assert "waiting for the bank" in opening
        assert "wallet credit limit" in confirmed


def test_customer_updates_reject_wrong_script_and_unsupported_time():
    assert agent.valid_message("हम जाँच कर रहे हैं।", "hi", "हम जाँच कर रहे हैं।")
    assert not agent.valid_message("We are checking.", "hi", "हम जाँच कर रहे हैं।")
    assert not agent.valid_message("તમારી ચુકવણી 3 દિવસમાં પાછી આવશે.", "gu", "તમારી ચુકવણી તપાસાઈ રહી છે.")


def test_offline_replay_executes_tools_and_recovers_after_missing_responses(database, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "NO_LLM", False)
    monkeypatch.setattr(config, "REPLAY", True)
    monkeypatch.setattr(llm, "RECORDINGS", tmp_path)

    def reject_network(*args, **kwargs):
        raise AssertionError("Replay must not contact a model provider")

    monkeypatch.setattr(httpx.AsyncClient, "post", reject_network)
    order = ["get_txn_status", "cross_check_merchant", "check_credit_eligibility", "notify_customer"]
    rows = [{"event": 1, "response": {"role": "assistant", "tool_calls": [{
        "id": name, "type": "function", "function": {
            "name": name, "arguments": json.dumps({"message": "हम जाँच कर रहे हैं।"})
            if name == "notify_customer" else "{}",
        },
    }]}} for name in order]
    rows.append({"event": 1, "response": {"role": "assistant", "content": "Updated the customer."}})
    (tmp_path / "S1_S1-1.jsonl").write_text(
        "\n".join(json.dumps(row) for row in rows), encoding="utf-8",
    )

    async def scenario():
        runner = ScenarioRunner(agent.run, agent.pipeline.handle_reversal)
        runner.time_scale = 100
        await runner.start("S1")
        await runner.drain()

    asyncio.run(scenario())
    with db.connect() as conn:
        first = conn.execute("SELECT text FROM notifications ORDER BY id LIMIT 1").fetchone()[0]
        assert first == "हम जाँच कर रहे हैं।"
        assert db.transaction(conn, "S1-1")["outcome"] == "AUTO_CREDITED"

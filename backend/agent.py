import asyncio
import json
import logging
import re

import httpx

from . import config, db, llm, messages, pipeline, policy
from .prompts import SYSTEM

logger = logging.getLogger(__name__)
DESCRIPTIONS = {
    "get_txn_status": "Read the simulated bank status.",
    "cross_check_merchant": "Read the simulated merchant order status.",
    "check_credit_eligibility": "Evaluate the deterministic credit policy.",
    "issue_provisional_credit": "Apply a temporary credit if deterministic policy allows it.",
    "open_case": "Open a specialist case under the category selected by policy.",
    "notify_customer": "Send a single customer update in the requested language.",
}
FUNCTIONS = [
    {"type": "function", "function": {
        "name": name, "description": description, "parameters": {
            "type": "object",
            "properties": {"message": {"type": "string"}} if name == "notify_customer" else {},
            "required": ["message"] if name == "notify_customer" else [],
            "additionalProperties": False,
        },
    }}
    for name, description in DESCRIPTIONS.items()
]
SCRIPTS = {"hi": re.compile(r"[\u0900-\u097f]"), "gu": re.compile(r"[\u0a80-\u0aff]")}
DISALLOWED = re.compile(r"\b(refund\w*|guarantee\w*)\b|\u2014|https?://", re.I)


def valid_message(value, language, approved):
    if not isinstance(value, str) or not value.strip() or len(value) > config.LLM_MAX_MESSAGE_LENGTH:
        return False
    if DISALLOWED.search(value) or set(re.findall(r"\d+", value)) - set(re.findall(r"\d+", approved)):
        return False
    if language == "en" and not re.search(r"[a-zA-Z]", value):
        return False
    return all(bool(script.search(value)) == (lang == language) for lang, script in SCRIPTS.items())


async def loop(model, event, trigger, customer_message):
    txn = event.txn
    conversation = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": json.dumps({
            "trigger": trigger, "transaction": {key: txn[key] for key in
                ("id", "type", "amount_inr", "merchant_id", "age_days")},
            "language": {"hi": "Hindi", "gu": "Gujarati", "en": "English"}[event.language],
            "tat_days": policy.tat_days(txn), "customer_message": customer_message,
        }, ensure_ascii=False)},
    ]
    for _ in range(config.AGENT_MAX_STEPS):
        expected = event.next_tool()
        approved = None
        if expected == "notify_customer":
            key, case_id = event.template()
            approved = messages.render(key, txn, event.language, case_id)
            instruction = ("Use this approved notification verbatim." if key in messages.EXACT_TEMPLATES
                           else "Rephrase this approved message in the same language and preserve its facts.")
            conversation.append({"role": "user", "content": json.dumps({
                "instruction": instruction,
                "approved_notification": approved,
            }, ensure_ascii=False)})
        response = await model.respond(conversation, FUNCTIONS, expected)
        if expected is None:
            return
        calls = response.get("tool_calls", [])
        if len(calls) != 1 or calls[0]["function"]["name"] != expected:
            raise ValueError("Unexpected tool call")
        call = calls[0]
        arguments = json.loads(call["function"]["arguments"])
        if expected == "notify_customer":
            candidate = arguments.get("message")
            result = event.notify(candidate if valid_message(candidate, event.language, approved) else None)
        else:
            result = event.call(expected)
        conversation.extend((response, {"role": "tool", "tool_call_id": call["id"],
                                         "content": json.dumps(result, ensure_ascii=False)}))


async def run(txn_id, trigger, customer_message=None):
    if trigger == "case follow-up":
        return await pipeline.run(txn_id, trigger, customer_message)
    event = pipeline.Event(txn_id, trigger)
    if not config.NO_LLM:
        with db.connect() as conn:
            number = conn.execute(
                "SELECT COUNT(*) FROM agent_events WHERE txn_id = ? AND stage = 'DETECT'", (txn_id,),
            ).fetchone()[0]
        try:
            async with httpx.AsyncClient(timeout=config.LLM_TIMEOUT_SECONDS) as client:
                model = llm.create(client, event.txn, number)
                await asyncio.wait_for(loop(model, event, trigger, customer_message), config.LLM_TIMEOUT_SECONDS)
        except (httpx.HTTPError, TimeoutError, ValueError, OSError, TypeError, KeyError, IndexError, AttributeError) as exc:
            reason = f"HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
            logger.info("LLM fallback for %s (%s)", txn_id, reason)
            with db.connect(write=True) as conn:
                pipeline.tools.log(conn, txn_id, "ACT", "template_fallback", {"reason": reason})
    return pipeline.finish(event)

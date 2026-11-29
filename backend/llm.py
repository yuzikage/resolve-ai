import json
import os
from pathlib import Path
from typing import Protocol

import httpx

from . import config

RECORDINGS = Path(__file__).with_name("recordings")


def model_selection(primary, fallbacks):
    models = list(dict.fromkeys(
        model for value in [primary, *fallbacks.split(",")] if (model := value.strip())
    ))
    if not models or any(model != "openrouter/free" and not model.endswith(":free") for model in models):
        raise ValueError("OpenRouter models must use a free variant")
    return {"model": models[0]} if len(models) == 1 else {"models": models}


class LLM(Protocol):
    async def respond(self, messages, tools, expected): ...


class ReplayLLM:
    def __init__(self, path, event):
        lines = path.read_text(encoding="utf-8").splitlines()
        self.responses = iter(row["response"] for line in lines if (row := json.loads(line))["event"] == event)

    async def respond(self, messages, tools, expected):
        response = next(self.responses, None)
        if response is None:
            raise ValueError("Replay has no further response")
        return response


class RealLLM:
    def __init__(self, client, api_key, path, event):
        self.client = client
        self.api_key = api_key
        self.path = path
        self.event = event

    async def respond(self, messages, tools, expected):
        payload = {
            **model_selection(config.OPENROUTER_MODEL, config.OPENROUTER_FALLBACK_MODELS),
            "messages": messages,
            "provider": {"require_parameters": True},
            "max_tokens": config.LLM_MAX_OUTPUT_TOKENS,
        }
        if expected:
            payload.update(tools=tools, tool_choice={"type": "function", "function": {"name": expected}})
        response = await self.client.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": "Bearer " + self.api_key, "X-Title": "Resolve AI"},
            json=payload,
        )
        response.raise_for_status()
        message = response.json()["choices"][0]["message"]
        result = {"role": "assistant", "content": message.get("content")}
        if calls := message.get("tool_calls"):
            result["tool_calls"] = [
                {"id": call["id"], "type": "function", "function": call["function"]} for call in calls
            ]
        if config.RECORD:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"event": self.event, "response": result}, ensure_ascii=False) + "\n")
        return result


def create(client, txn, event):
    path = RECORDINGS / f'{txn["scenario_id"]}_{txn["id"]}.jsonl'
    if config.REPLAY:
        return ReplayLLM(path, event)
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise ValueError("OpenRouter key is missing")
    if config.RECORD and event == 1:
        path.unlink(missing_ok=True)
    return RealLLM(client, key, path, event)

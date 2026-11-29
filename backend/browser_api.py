import json
from urllib.parse import parse_qs, urlsplit

from . import config, db, merchant, pipeline, read_models
from .simulator import SCENARIOS, ScenarioRunner

db.initialize()
runner = ScenarioRunner(pipeline.run, pipeline.handle_reversal)


async def route(path, body):
    url = urlsplit(path)
    parts = url.path.strip("/").split("/")
    if body is None:
        if parts == ["state"]:
            return read_models.state(runner.time_scale)
        if parts == ["events"]:
            after = int(parse_qs(url.query).get("after", [0])[0])
            return read_models.events(after)
        if len(parts) == 2 and parts[0] == "customer":
            return read_models.customer(parts[1])
        if len(parts) == 2 and parts[0] == "cases":
            return read_models.case_file(int(parts[1]))
        if parts == ["merchant", "scenarios"]:
            return merchant.overview()
        if len(parts) == 3 and parts[:2] == ["merchant", "orders"]:
            return merchant.read(parts[2])
    else:
        if parts == ["sim", "reset"]:
            await runner.reset()
            return {"reset": True}
        if parts == ["sim", "speed"]:
            runner.time_scale = config.FAST_TIME_SCALE if body["fast"] else config.TIME_SCALE
            return {"time_scale": runner.time_scale}
        if len(parts) == 3 and parts[0] == "scenarios" and parts[2] == "run":
            if parts[1] not in SCENARIOS:
                raise KeyError("Unknown scenario")
            return {"transaction_ids": await runner.start(parts[1], pace=body.get("pace"))}
        if len(parts) == 3 and parts[0] == "customer":
            if parts[2] == "language":
                return read_models.set_language(parts[1], body["language"])
            if parts[2] == "message":
                text = body["text"].strip()
                if not 0 < len(text) <= config.CUSTOMER_MESSAGE_MAX_LENGTH:
                    raise ValueError("Enter a message")
                return (await runner.chat(parts[1], text))["notification"]
        if len(parts) == 4 and parts[:2] == ["merchant", "scenarios"] and parts[3] == "run":
            return merchant.read(merchant.create(parts[2]))
        if len(parts) == 4 and parts[:2] == ["merchant", "orders"]:
            merchant.apply(parts[2], parts[3])
            return merchant.read(parts[2])
    raise KeyError("Unknown simulator operation")


async def dispatch(raw):
    request = json.loads(raw)
    try:
        return json.dumps({"data": await route(request["path"], request.get("body"))}, ensure_ascii=False)
    except KeyError as error:
        return json.dumps({"error": str(error.args[0])})
    except ValueError as error:
        return json.dumps({"error": str(error)})

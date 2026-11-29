from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import agent, config, db, merchant, pipeline, read_models, voice
from .simulator import SCENARIOS, ScenarioRunner


@asynccontextmanager
async def lifespan(app):
    db.initialize()
    runner = ScenarioRunner(agent.run, pipeline.handle_reversal)
    app.state.runner = runner
    try:
        yield
    finally:
        await runner.stop()


app = FastAPI(title="Resolve AI", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware,
                   allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


@app.post("/api/sim/reset")
async def reset(request: Request):
    await request.app.state.runner.reset()
    return {"reset": True}


class ScenarioRun(BaseModel):
    pace: Literal["walkthrough", "standard", "fast"] | None = None


@app.post("/api/scenarios/{scenario_id}/run", status_code=202)
async def run(scenario_id: str, request: Request, payload: ScenarioRun | None = None):
    if scenario_id not in SCENARIOS:
        raise HTTPException(404, "Unknown scenario")
    pace = payload.pace if payload else None
    try:
        return {"transaction_ids": await request.app.state.runner.start(scenario_id, pace=pace)}
    except db.CheckoutPaused as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/merchant/scenarios")
async def merchant_scenarios():
    return merchant.overview()


@app.post("/api/merchant/scenarios/{scenario_id}/run", status_code=201)
async def merchant_start(scenario_id: str):
    if scenario_id not in merchant.SCENARIOS:
        raise HTTPException(404, "Unknown merchant scenario")
    try:
        return merchant.read(merchant.create(scenario_id))
    except db.CheckoutPaused as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/merchant/orders/{txn_id}")
async def merchant_order(txn_id: str):
    try:
        return merchant.read(txn_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown merchant bill") from exc


@app.post("/api/merchant/orders/{txn_id}/{action}")
async def merchant_action(txn_id: str, action: str):
    try:
        merchant.apply(txn_id, action)
        return merchant.read(txn_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown merchant bill") from exc
    except merchant.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc


class Speed(BaseModel):
    fast: bool


@app.post("/api/sim/speed")
async def set_speed(payload: Speed, request: Request):
    runner = request.app.state.runner
    runner.time_scale = config.FAST_TIME_SCALE if payload.fast else config.TIME_SCALE
    return {"time_scale": runner.time_scale}


@app.get("/api/state")
async def state(request: Request):
    return read_models.state(request.app.state.runner.time_scale)

@app.get("/api/events")
async def events(after: int = Query(0, ge=0)):
    return read_models.events(after)

@app.get("/api/customer/{user_id}")
async def customer(user_id: str):
    try:
        return read_models.customer(user_id, voice.enabled_languages())
    except KeyError as exc:
        raise HTTPException(404, "Unknown customer") from exc

@app.get("/api/cases/{case_id}")
async def case_file(case_id: int):
    try:
        return read_models.case_file(case_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown case") from exc

class Language(BaseModel):
    language: Literal["en", "hi", "gu"]


@app.post("/api/customer/{user_id}/language")
async def set_language(user_id: str, payload: Language):
    try:
        return read_models.set_language(user_id, payload.language)
    except KeyError as exc:
        raise HTTPException(404, "Unknown customer") from exc

class CustomerMessage(BaseModel):
    text: str = Field(min_length=1, max_length=config.CUSTOMER_MESSAGE_MAX_LENGTH)


@app.post("/api/customer/{user_id}/message")
async def customer_message(user_id: str, payload: CustomerMessage, request: Request):
    text = payload.text.strip()
    if not text:
        raise HTTPException(422, "Enter a message")
    runner = request.app.state.runner
    try:
        result = await runner.chat(user_id, text)
    except KeyError as exc:
        raise HTTPException(404, "Run a payment scenario for this customer first") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return result["notification"]


@app.get("/api/tts")
async def tts(lang: Literal["en", "hi", "gu"], text: str = Query(min_length=1, max_length=config.VOICE_MAX_TEXT_LENGTH)):
    with db.connect() as conn:
        known = conn.execute(
            "SELECT 1 FROM notifications WHERE text = ? AND language = ? LIMIT 1", (text, lang),
        ).fetchone()
    if not known:
        raise HTTPException(404, "Unknown notification")
    try:
        return FileResponse(await voice.speech(text, lang), media_type="audio/mpeg")
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Speech provider unavailable") from exc

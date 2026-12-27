"""Run from backend/: uv run uvicorn main:app"""

import asyncio
import contextlib
import logging
from collections import OrderedDict
from collections.abc import AsyncIterator

from fastapi import Depends, FastAPI, Request, Response
from sqlalchemy import text

from api.brands.routes import router as brands_router
from api.cases.routes import router as cases_router
from api.cases.writer import Writer
from api.conversations.agent import Agent
from api.conversations.routes import router as conversations_router
from api.conversations.speech import router as speech_router
from api.evaluation.routes import router as evaluation_router
from api.evaluation.service import Evaluations
from api.ndrs.poller import Poller
from api.ndrs.routes import router as ndrs_router
from api.operations.outcomes import OutcomeTracker
from api.operations.routes import router as operations_router
from core.config import Settings
from core.db import make_engine, make_sessions
from core.deps import same_origin
from core.door import Door
from core.live import Changes
from integrations.ai.sarvam import SarvamClient
from integrations.ai.speech import Speech
from integrations.tms.client import TMSClient


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.load()
    engine = make_engine(settings.database_url.get_secret_value())
    async with TMSClient(settings.tms_base_url, settings.tms_api_key) as tms:
        app.state.sessions = make_sessions(engine)
        app.state.changes = Changes()
        app.state.changes.watch(app.state.sessions)
        app.state.changes.close_on_exit()
        app.state.tenant_id = settings.tms_tenant_id
        app.state.frontend_origins = settings.origins
        app.state.tms = tms
        app.state.delivered_statuses = settings.delivered_statuses
        app.state.human_cost_per_chat = settings.human_cost_per_chat_inr
        app.state.poller = Poller(tms, app.state.sessions, settings.tms_tenant_id)
        app.state.writer = Writer(tms, app.state.sessions, settings.tms_tenant_id)
        ai = SarvamClient(settings.sarvam_api_key) if settings.sarvam_api_key else None
        if ai is None:
            logging.getLogger(__name__).warning(
                "SARVAM_API_KEY is not set: the chat only understands buttons"
            )
        app.state.speech = Speech(settings.sarvam_api_key) if settings.sarvam_api_key else None
        app.state.spoken = OrderedDict()  # audio of replies that were read out before
        app.state.agent = Agent(tms, app.state.sessions, settings.tms_tenant_id, app.state.writer, ai)
        app.state.evaluations = (
            Evaluations(settings.tms_base_url, app.state.sessions, ai, shared=(settings.tms_api_key, tms))
            if settings.eval_endpoints
            else None
        )
        tracker = OutcomeTracker(tms, app.state.sessions, settings.tms_tenant_id, settings.delivered_statuses)
        tasks = [
            asyncio.create_task(tracker.run_forever()),
            asyncio.create_task(app.state.poller.run_forever()),
            asyncio.create_task(app.state.writer.run_forever()),
            asyncio.create_task(app.state.agent.run_forever()),
        ]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if app.state.evaluations:
                await app.state.evaluations.aclose()
            if ai:
                await ai.aclose()
            if app.state.speech:
                await app.state.speech.aclose()
            await engine.dispose()


app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan, dependencies=[Depends(same_origin)])
app.add_middleware(Door)
app.include_router(ndrs_router)
app.include_router(cases_router)
app.include_router(conversations_router)
app.include_router(speech_router)
app.include_router(operations_router)
app.include_router(evaluation_router)
app.include_router(brands_router)


@app.get("/health")
async def health(request: Request, response: Response) -> dict[str, str]:
    try:
        async with request.app.state.sessions() as session:
            await session.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - any failure means the database is unavailable
        response.status_code = 503
        return {"database": "unavailable"}
    return {"database": "ok"}

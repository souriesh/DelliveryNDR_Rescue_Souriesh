"""Run from backend/: uv run uvicorn main:app"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request, Response
from sqlalchemy import text

from api.ndrs.poller import Poller
from api.ndrs.routes import router as ndrs_router
from core.config import Settings
from core.db import make_engine, make_sessions
from integrations.tms.client import TMSClient


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.load()
    engine = make_engine(settings.database_url.get_secret_value())
    async with TMSClient(settings.tms_base_url, settings.tms_api_key) as tms:
        app.state.sessions = make_sessions(engine)
        app.state.tenant_id = settings.tms_tenant_id
        app.state.poller = Poller(tms, app.state.sessions, settings.tms_tenant_id)
        polling = asyncio.create_task(app.state.poller.run_forever())
        try:
            yield
        finally:
            polling.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await polling
            await engine.dispose()


app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan)
app.include_router(ndrs_router)


@app.get("/health")
async def health(request: Request, response: Response) -> dict[str, str]:
    try:
        async with request.app.state.sessions() as session:
            await session.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - any failure means the database is unavailable
        response.status_code = 503
        return {"database": "unavailable"}
    return {"database": "ok"}

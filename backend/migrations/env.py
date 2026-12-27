"""Run from backend/: uv run alembic upgrade head"""

import asyncio

from alembic import context
from sqlalchemy import Connection

import api.brands.models
import api.cases.models
import api.conversations.models
import api.ndrs.models
import api.operations.models  # noqa: F401 - registers the tables
from core.config import Settings
from core.db import Base, make_engine


def migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def main() -> None:
    # Tests pass their own URL. Everything else uses the configured database.
    url = context.config.attributes.get("url") or Settings.load().database_url.get_secret_value()
    engine = make_engine(url)
    async with engine.connect() as connection:
        await connection.run_sync(migrate)
    await engine.dispose()


asyncio.run(main())

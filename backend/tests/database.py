"""A real PostgreSQL test database, separate from the development one.

Needs the container: docker compose up -d --wait
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable
from functools import cache
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

import api.brands.models
import api.cases.models
import api.conversations.models
import api.ndrs.models
import api.operations.models  # noqa: F401 - registers the tables
from core.config import Settings
from core.db import Base, Sessions, make_engine, make_sessions

BACKEND = Path(__file__).resolve().parent.parent


@cache
def test_url() -> str:
    url = make_url(Settings.load().database_url.get_secret_value())
    return url.set(database=f"{url.database}_test").render_as_string(hide_password=False)


def alembic_config() -> Config:
    config = Config(BACKEND / "alembic.ini")
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    config.attributes["url"] = test_url()
    return config


@cache
def prepare() -> None:
    """Create the test database if needed, and build its tables with the real migrations."""

    async def create() -> None:
        url = make_url(test_url())
        assert url.database and url.database.endswith("_test")
        engine = create_async_engine(
            url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
        )
        async with engine.connect() as connection:
            found = await connection.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
            )
            if not found:
                await connection.execute(text(f'CREATE DATABASE "{url.database}"'))
        await engine.dispose()

    asyncio.run(create())
    command.upgrade(alembic_config(), "head")


@contextlib.asynccontextmanager
async def clean_sessions() -> AsyncIterator[Sessions]:
    engine = make_engine(test_url())
    async with engine.begin() as connection:
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        await connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY"))
    try:
        yield make_sessions(engine)
    finally:
        await engine.dispose()


def with_database[T](test: Callable[[Sessions], Awaitable[T]]) -> T:
    """Run an async test body against empty tables."""
    prepare()

    async def main() -> T:
        async with clean_sessions() as sessions:
            return await test(sessions)

    return asyncio.run(main())

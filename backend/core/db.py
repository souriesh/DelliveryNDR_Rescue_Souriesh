from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

Sessions = async_sessionmaker[AsyncSession]


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> AsyncEngine:
    # hide_parameters: database errors otherwise quote the values, including phone numbers.
    return create_async_engine(url, hide_parameters=True, pool_pre_ping=True, connect_args={"timeout": 5})


def make_sessions(engine: AsyncEngine) -> Sessions:
    return async_sessionmaker(engine, expire_on_commit=False)

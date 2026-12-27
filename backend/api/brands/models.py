from datetime import datetime

from sqlalchemy import DateTime, Identity, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base


class BrandSetting(Base):
    """One saved change. Rows are only ever added: the highest version counts, the others are the history."""

    __tablename__ = "brand_settings"
    # Two people who edit the same version cannot both save it.
    __table_args__ = (UniqueConstraint("tenant_id", "brand_key", "version"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text)
    brand_key: Mapped[str] = mapped_column(Text)  # the name without differences in case and spaces
    brand: Mapped[str] = mapped_column(Text)
    version: Mapped[int]
    tone: Mapped[str] = mapped_column(Text)
    actions: Mapped[list[str]] = mapped_column(ARRAY(Text))
    languages: Mapped[list[str]] = mapped_column(ARRAY(Text))  # the first one is where a chat starts
    operator: Mapped[str] = mapped_column(Text)  # the name they typed. It proves nothing
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

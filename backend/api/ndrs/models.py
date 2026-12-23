from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Identity, Numeric, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base


class IngestionRun(Base):
    """One pass over the feed. Counters are updated in the same transaction as each page."""

    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)  # full or tail
    status: Mapped[str] = mapped_column(Text)  # running, completed, failed or interrupted
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pages: Mapped[int] = mapped_column(server_default="0")
    fetched: Mapped[int] = mapped_column(server_default="0")
    accepted: Mapped[int] = mapped_column(server_default="0")
    duplicate: Mapped[int] = mapped_column(server_default="0")
    quarantined: Mapped[int] = mapped_column(server_default="0")
    error: Mapped[str | None] = mapped_column(Text)


class NDREvent(Base):
    """A valid NDR. An AWB can have several: each failed attempt gets its own NDR ID."""

    __tablename__ = "ndr_events"
    __table_args__ = (UniqueConstraint("tenant_id", "ndr_id"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text)
    ndr_id: Mapped[str] = mapped_column(Text)
    awb: Mapped[str] = mapped_column(Text, index=True)
    brand: Mapped[str] = mapped_column(Text)
    reason_code: Mapped[str] = mapped_column(Text)
    courier_remark: Mapped[str | None] = mapped_column(Text)
    attempt_no: Mapped[int]
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payment_mode: Mapped[str] = mapped_column(Text)
    cod_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # Customer data: never log it, return it from an open endpoint, or send it to an AI provider.
    customer_name: Mapped[str] = mapped_column(Text)
    phone: Mapped[str] = mapped_column(Text)
    preferred_language: Mapped[str | None] = mapped_column(Text)
    address_line1: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    pincode: Mapped[str] = mapped_column(Text)
    warnings: Mapped[list[str]] = mapped_column(ARRAY(Text))
    first_run_id: Mapped[int] = mapped_column(ForeignKey("ingestion_runs.id"))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class QuarantinedNDR(Base):
    """A record that failed validation. Holds IDs and reasons, never the record itself.

    The TMS stays the source: a record that is fixed there is accepted by the next scan,
    which also sets resolved_at here.
    """

    __tablename__ = "ndr_quarantine"
    __table_args__ = (UniqueConstraint("tenant_id", "fingerprint"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(Text)  # hash, so repeated scans update one row
    ndr_id: Mapped[str | None] = mapped_column(Text, index=True)
    awb: Mapped[str | None] = mapped_column(Text)
    reasons: Mapped[list[str]] = mapped_column(ARRAY(Text))
    times_seen: Mapped[int] = mapped_column(server_default="1")
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_run_id: Mapped[int] = mapped_column(ForeignKey("ingestion_runs.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

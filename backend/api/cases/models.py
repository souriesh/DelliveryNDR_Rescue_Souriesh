from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Identity, Index, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base


class RescueCase(Base):
    """What the customer chose for one NDR. Created on the first request, not at ingestion."""

    __tablename__ = "rescue_cases"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text)
    ndr_event_id: Mapped[int] = mapped_column(ForeignKey("ndr_events.id"), unique=True)
    # open: nothing chosen. writing: saved here, not yet confirmed by the TMS.
    # resolved: the TMS confirmed it. operations: a person must act. opted_out: STOP before any choice.
    status: Mapped[str] = mapped_column(Text, server_default="open")
    # Never changed once set. Holds a corrected address, so it is customer data.
    resolution: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    handoff_reason: Mapped[str | None] = mapped_column(Text)
    # When the TMS is failing: how often in a row, why, and when to try again.
    failures: Mapped[int] = mapped_column(server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    next_try_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class TMSOperation(Base):
    """One write to the TMS. Saved with its idempotency key before anything is sent."""

    __tablename__ = "tms_operations"
    __table_args__ = (
        UniqueConstraint("case_id", "kind"),
        # A case gets one reattempt or one RTO, never both and never two.
        Index(
            "uq_tms_operations_final",
            "case_id",
            unique=True,
            postgresql_where=text("kind IN ('reattempt', 'rto')"),
        ),
        Index("ix_tms_operations_pending", "case_id", postgresql_where=text("status = 'pending'")),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)  # also the order of sending
    case_id: Mapped[int] = mapped_column(ForeignKey("rescue_cases.id"))
    kind: Mapped[str] = mapped_column(Text)  # address, payment_mode, reattempt, rto or opt_out
    params: Mapped[dict[str, str]] = mapped_column(JSONB)  # can hold an address: customer data
    idempotency_key: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(Text, server_default="pending")  # then succeeded, failed or cancelled
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OptOut(Base):
    """A phone number that must never be messaged again, whichever shipment it is about."""

    __tablename__ = "opt_outs"
    __table_args__ = (UniqueConstraint("tenant_id", "phone"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text)
    phone: Mapped[str] = mapped_column(Text)
    case_id: Mapped[int] = mapped_column(ForeignKey("rescue_cases.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditEvent(Base):
    """Who did what, in order. Rows are only ever added, and never hold customer data.

    About a case or a chat.
    """

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("rescue_cases.id"), index=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"), index=True)
    operator: Mapped[str | None] = mapped_column(Text)  # the name they typed
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor: Mapped[str] = mapped_column(Text)  # operator, customer or system. Older rows: console
    event: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict[str, str]] = mapped_column(JSONB)

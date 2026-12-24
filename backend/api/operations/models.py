from datetime import datetime

from sqlalchemy import DateTime, Identity, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base


class ShipmentCheck(Base):
    """What the TMS last said about a shipment. The only evidence that a parcel was delivered."""

    __tablename__ = "shipment_checks"
    __table_args__ = (UniqueConstraint("tenant_id", "awb"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Text)
    awb: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)  # exactly as the TMS wrote it
    status_since: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # when we first saw it
    events: Mapped[list[str]] = mapped_column(ARRAY(Text))  # timeline event names, without their details
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

import enum

from sqlalchemy import Column, DateTime, ForeignKey, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.models.base import BaseModel, get_utc_now


class PaymentMethod(str, enum.Enum):
    CASH = "cash"
    CARD = "card"


class Payment(BaseModel):
    """One settled bill: a table session paid in cash or by card, recorded by a cashier."""

    __tablename__ = "payments"

    restaurant_id = Column(UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = Column(UUID(as_uuid=True), ForeignKey("table_sessions.id", ondelete="CASCADE"), nullable=False, unique=True)
    table_id = Column(UUID(as_uuid=True), ForeignKey("tables.id", ondelete="SET NULL"), nullable=True, index=True)
    method = Column(String(10), nullable=False)
    subtotal = Column(Numeric(10, 2), nullable=False)
    service_charge = Column(Numeric(10, 2), nullable=False)
    tax_amount = Column(Numeric(10, 2), nullable=False)
    total_amount = Column(Numeric(10, 2), nullable=False)
    amount_received = Column(Numeric(10, 2), nullable=True)
    change_due = Column(Numeric(10, 2), nullable=True)
    received_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    paid_at = Column(DateTime(timezone=True), default=get_utc_now, nullable=False, index=True)

    session = relationship("TableSession")
    table = relationship("Table")
    received_by = relationship("User")

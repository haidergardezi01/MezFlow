import enum

from sqlalchemy import Column, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.models.base import BaseModel


class ServiceRequestKind(str, enum.Enum):
    WAITER = "waiter"
    WATER = "water"
    OTHER = "other"


class ServiceRequestStatus(str, enum.Enum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    DONE = "done"


class ServiceRequest(BaseModel):
    """A diner asking for help from the table (call waiter, water refill, other)."""

    __tablename__ = "service_requests"

    restaurant_id = Column(UUID(as_uuid=True), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = Column(UUID(as_uuid=True), ForeignKey("table_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    table_id = Column(UUID(as_uuid=True), ForeignKey("tables.id", ondelete="CASCADE"), nullable=False, index=True)
    diner_id = Column(UUID(as_uuid=True), ForeignKey("diners.id", ondelete="SET NULL"), nullable=True)
    kind = Column(String(20), nullable=False)
    note = Column(String(200), nullable=True)
    status = Column(String(20), nullable=False, default=ServiceRequestStatus.OPEN.value, index=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    done_at = Column(DateTime(timezone=True), nullable=True)

    table = relationship("Table")
    diner = relationship("Diner")
    acknowledged_by = relationship("User")

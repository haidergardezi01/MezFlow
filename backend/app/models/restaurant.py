from sqlalchemy import Column, String, Boolean, Text, Numeric, JSON
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class Restaurant(BaseModel):
    __tablename__ = "restaurants"

    name = Column(String(255), nullable=False)
    slug = Column(String(100), unique=True, nullable=False, index=True)
    clerk_org_id = Column(String(128), unique=True, nullable=True, index=True)
    address = Column(Text, nullable=True)
    phone = Column(String(50), nullable=True)
    currency = Column(String(10), default="PKR", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    # Billing and opening hours (Management Console settings)
    tax_rate = Column(Numeric(5, 2), default=0, server_default="0", nullable=False)  # percent, e.g. 16.00
    service_charge_rate = Column(Numeric(5, 2), default=0, server_default="0", nullable=False)  # percent
    # {"mon": {"open": "12:00", "close": "23:00", "closed": false}, ...}
    operating_hours = Column(JSON, nullable=True)

    # Relationships
    tables = relationship("Table", back_populates="restaurant", cascade="all, delete-orphan")
    categories = relationship("MenuCategory", back_populates="restaurant", cascade="all, delete-orphan")
    menu_items = relationship("MenuItem", back_populates="restaurant", cascade="all, delete-orphan")
    users = relationship("User", back_populates="restaurant", cascade="all, delete-orphan")

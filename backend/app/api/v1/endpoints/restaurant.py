"""Restaurant settings: tax, service charge and opening hours (Management Console)."""
import re
from decimal import Decimal
from typing import Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_manager, require_staff
from app.models.restaurant import Restaurant
from app.models.user import User
from app.services.audit import record_audit_log

router = APIRouter()

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class DayHours(BaseModel):
    open: str = "12:00"
    close: str = "23:00"
    closed: bool = False

    @field_validator("open", "close")
    @classmethod
    def _time(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("Use 24-hour time like 09:30 or 23:00.")
        return v


class RestaurantSettings(BaseModel):
    id: UUID
    name: str
    slug: str
    address: Optional[str] = None
    phone: Optional[str] = None
    currency: str
    tax_rate: Decimal
    service_charge_rate: Decimal
    operating_hours: Dict[str, DayHours]


class RestaurantSettingsUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=255)
    address: Optional[str] = Field(None, max_length=500)
    phone: Optional[str] = Field(None, max_length=50)
    tax_rate: Optional[Decimal] = Field(None, ge=0, le=50)
    service_charge_rate: Optional[Decimal] = Field(None, ge=0, le=50)
    operating_hours: Optional[Dict[str, DayHours]] = None

    @field_validator("operating_hours")
    @classmethod
    def _days(cls, v):
        if v is None:
            return v
        unknown = set(v) - set(DAYS)
        if unknown:
            raise ValueError(f"Unknown day(s): {', '.join(sorted(unknown))}. Use mon..sun.")
        return v


def _hours(raw) -> Dict[str, DayHours]:
    raw = raw or {}
    return {d: DayHours(**raw[d]) if d in raw else DayHours() for d in DAYS}


def _view(r: Restaurant) -> RestaurantSettings:
    return RestaurantSettings(
        id=r.id, name=r.name, slug=r.slug, address=r.address, phone=r.phone, currency=r.currency,
        tax_rate=Decimal(str(r.tax_rate or 0)), service_charge_rate=Decimal(str(r.service_charge_rate or 0)),
        operating_hours=_hours(r.operating_hours),
    )


async def _mine(db: AsyncSession, user: User) -> Restaurant:
    r = (await db.execute(select(Restaurant).where(Restaurant.id == user.restaurant_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    return r


@router.get("/settings", response_model=RestaurantSettings)
async def get_settings(current_user: User = Depends(require_staff()), db: AsyncSession = Depends(get_db)):
    return _view(await _mine(db, current_user))


@router.patch("/settings", response_model=RestaurantSettings)
async def update_settings(
    data: RestaurantSettingsUpdate,
    current_user: User = Depends(require_manager()),
    db: AsyncSession = Depends(get_db),
):
    r = await _mine(db, current_user)
    changes = data.model_dump(exclude_unset=True)
    before = {k: str(getattr(r, k)) for k in changes if k != "operating_hours"}
    for key, value in changes.items():
        if key == "operating_hours":
            value = {d: h for d, h in ((d, data.operating_hours[d].model_dump()) for d in data.operating_hours)}
            value = {**(r.operating_hours or {}), **value}
        setattr(r, key, value)
    await record_audit_log(
        db, r.id, "SETTINGS_UPDATED", user_id=current_user.id, resource_type="restaurant", resource_id=str(r.id),
        details={"before": before, "after": {k: str(v) for k, v in changes.items()}},
    )
    await db.commit()
    await db.refresh(r)
    return _view(r)

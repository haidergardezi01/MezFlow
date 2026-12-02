from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional, Dict, Any
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.stations import normalize_station


# -----------------------------------------------------------------------------
# Modifier Option Schemas
# -----------------------------------------------------------------------------
class ModifierOptionBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    name_ur: Optional[str] = Field(None, max_length=100)
    price_delta: Decimal = Field(default=Decimal("0.00"), ge=Decimal("-100000.00"), le=Decimal("100000.00"))
    is_default: bool = False
    is_available: bool = True
    sort_order: int = 0


class ModifierOptionCreate(ModifierOptionBase):
    pass


class ModifierOptionUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    name_ur: Optional[str] = Field(None, max_length=100)
    price_delta: Optional[Decimal] = Field(None, ge=Decimal("-100000.00"), le=Decimal("100000.00"))
    is_default: Optional[bool] = None
    is_available: Optional[bool] = None
    sort_order: Optional[int] = None


class ModifierOptionResponse(ModifierOptionBase):
    id: UUID
    group_id: UUID
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


# -----------------------------------------------------------------------------
# Item Modifier Group Schemas
# -----------------------------------------------------------------------------
class ModifierGroupBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    name_ur: Optional[str] = Field(None, max_length=100)
    selection_type: str = Field(default="single", pattern="^(single|multiple)$", description="'single' or 'multiple'")
    min_selections: int = Field(default=0, ge=0, le=20)
    max_selections: int = Field(default=1, ge=1, le=20)
    is_required: bool = False
    sort_order: int = 0


class ModifierGroupCreate(ModifierGroupBase):
    @model_validator(mode="after")
    def _consistent(self):
        return normalize_group_rules(self)


class ModifierGroupUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    name_ur: Optional[str] = Field(None, max_length=100)
    selection_type: Optional[str] = Field(None, pattern="^(single|multiple)$")
    min_selections: Optional[int] = Field(None, ge=0, le=20)
    max_selections: Optional[int] = Field(None, ge=1, le=20)
    is_required: Optional[bool] = None
    sort_order: Optional[int] = None


HEAT_LEVELS = ("none", "mild", "medium", "hot", "very hot")
DISH_FIELDS = ("ingredients", "flavor", "texture", "heat_level", "portion_size")


def clean_dish_details(v):
    """Restaurant-supplied facts for 'Explain this dish', plus which of them may be shared."""
    if v is None:
        return None
    if not isinstance(v, dict):
        raise ValueError("Dish details must be an object.")
    out = {}
    ing = v.get("ingredients")
    if ing is not None:
        if isinstance(ing, str):
            ing = [p for p in ing.split(",")]
        if not isinstance(ing, list) or len(ing) > 30:
            raise ValueError("Ingredients must be a list of up to 30 items.")
        out["ingredients"] = [str(x).strip()[:60] for x in ing if str(x).strip()]
    for key in ("flavor", "texture", "portion_size"):
        if v.get(key) is not None:
            text = str(v[key]).strip()
            if len(text) > 120:
                raise ValueError(f"{key.replace('_', ' ').title()} must be 120 characters or less.")
            out[key] = text
    if v.get("heat_level"):
        heat = str(v["heat_level"]).strip().lower()
        if heat not in HEAT_LEVELS:
            raise ValueError(f"Spice level must be one of: {', '.join(HEAT_LEVELS)}.")
        out["heat_level"] = heat
    shared = v.get("shared")
    if shared is not None:
        if not isinstance(shared, list) or any(s not in DISH_FIELDS for s in shared):
            raise ValueError(f"Shared fields must be from: {', '.join(DISH_FIELDS)}.")
        out["shared"] = list(dict.fromkeys(shared))
    return out


def normalize_group_rules(g):
    """One rule set for a choice group, so the customer pop-up and the server agree.

    single choice -> at most 1; required -> at least 1; min never above max.
    """
    if g.selection_type == "single":
        g.max_selections = 1
    if g.is_required and g.min_selections < 1:
        g.min_selections = 1
    if not g.is_required:
        g.min_selections = 0
    if g.min_selections > g.max_selections:
        raise ValueError("Minimum choices cannot be more than maximum choices.")
    return g


class ModifierGroupResponse(ModifierGroupBase):
    id: UUID
    restaurant_id: UUID
    item_id: UUID
    options: List[ModifierOptionResponse] = []
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


# -----------------------------------------------------------------------------
# Menu Item Schemas
# -----------------------------------------------------------------------------
class MenuItemBase(BaseModel):
    name: str = Field(..., max_length=150)
    name_ur: Optional[str] = Field(None, max_length=150)
    description: Optional[str] = None
    description_ur: Optional[str] = None
    price: Decimal = Field(..., ge=Decimal("0.00"))
    image_url: Optional[str] = Field(None, max_length=500)
    is_available: bool = True
    expected_prep_minutes: int = Field(default=15, ge=1)
    kitchen_station: str = Field(default="hot_kitchen", max_length=50)
    dietary_tags: Optional[List[str]] = Field(default_factory=list)
    sort_order: int = 0
    structured_attributes: Optional[Dict[str, Any]] = None


class MenuItemCreate(MenuItemBase):
    category_id: UUID

    @field_validator("structured_attributes", mode="before")
    @classmethod
    def _details(cls, v):
        return clean_dish_details(v)

    # Checked only on input: a response must never fail because of an old stored value
    @field_validator("kitchen_station", mode="before")
    @classmethod
    def _station(cls, v):
        return normalize_station(v)


class MenuItemUpdate(BaseModel):
    category_id: Optional[UUID] = None
    name: Optional[str] = Field(None, max_length=150)
    name_ur: Optional[str] = Field(None, max_length=150)
    description: Optional[str] = None
    description_ur: Optional[str] = None
    price: Optional[Decimal] = Field(None, ge=Decimal("0.00"))
    image_url: Optional[str] = Field(None, max_length=500)
    is_available: Optional[bool] = None
    expected_prep_minutes: Optional[int] = Field(None, ge=1)
    kitchen_station: Optional[str] = Field(None, max_length=50)
    dietary_tags: Optional[List[str]] = None
    sort_order: Optional[int] = None
    structured_attributes: Optional[Dict[str, Any]] = None

    @field_validator("structured_attributes", mode="before")
    @classmethod
    def _details(cls, v):
        return clean_dish_details(v)

    @field_validator("kitchen_station", mode="before")
    @classmethod
    def _station(cls, v):
        return None if v is None else normalize_station(v)


class MenuItemResponse(MenuItemBase):
    id: UUID
    restaurant_id: UUID
    category_id: UUID
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class MenuItemDetailResponse(MenuItemResponse):
    modifier_groups: List[ModifierGroupResponse] = []


# -----------------------------------------------------------------------------
# Menu Category Schemas
# -----------------------------------------------------------------------------
class MenuCategoryBase(BaseModel):
    name: str = Field(..., max_length=100)
    name_ur: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None
    description_ur: Optional[str] = None
    icon_name: Optional[str] = Field(None, max_length=50)
    sort_order: int = 0
    is_active: bool = True
    default_station: str = "hot_kitchen"


class MenuCategoryCreate(MenuCategoryBase):
    @field_validator("default_station", mode="before")
    @classmethod
    def _station(cls, v):
        return normalize_station(v or "hot_kitchen")


class MenuCategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    name_ur: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None
    description_ur: Optional[str] = None
    icon_name: Optional[str] = Field(None, max_length=50)
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None
    default_station: Optional[str] = None

    @field_validator("default_station", mode="before")
    @classmethod
    def _station(cls, v):
        return None if v is None else normalize_station(v)


class MenuCategoryResponse(MenuCategoryBase):
    id: UUID
    restaurant_id: UUID
    items: List[MenuItemDetailResponse] = []
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


# -----------------------------------------------------------------------------
# Public Catalog & Real-Time Payloads
# -----------------------------------------------------------------------------
class PublicMenuResponse(BaseModel):
    restaurant_id: UUID
    restaurant_name: str
    currency: str = "PKR"
    categories: List[MenuCategoryResponse]


class AvailabilityToggleRequest(BaseModel):
    is_available: bool


class MenuRealtimeEvent(BaseModel):
    event: str  # "ITEM_AVAILABILITY_CHANGED", "MENU_ITEM_UPDATED", "CATEGORY_UPDATED"
    item_id: Optional[UUID] = None
    category_id: Optional[UUID] = None
    is_available: Optional[bool] = None
    price: Optional[Decimal] = None
    name: Optional[str] = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

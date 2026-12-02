"""Module 4/6: prep clock, delay flag, Delayed filter and category -> station mapping."""
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.base import get_utc_now
from app.models.menu import MenuCategory, MenuItem
from app.models.order import Order, OrderItem, OrderStatus
from app.models.table import Table, TableStatus
from app.services.kds_service import prep_timing
from tests.conftest import DEMO_RESTAURANT_A_ID, TestSessionLocal


async def _hdr(client, email="kitchen@mezflow.com", pw="kitchen123"):
    res = await client.post("/api/v1/auth/login", json={"username": email, "password": pw})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _order(status, placed_ago, prep_ago=None, ready_ago=None, target=10):
    now = get_utc_now()
    return Order(
        status=status,
        placed_at=now - timedelta(minutes=placed_ago),
        preparing_started_at=now - timedelta(minutes=prep_ago) if prep_ago is not None else None,
        ready_at=now - timedelta(minutes=ready_ago) if ready_ago is not None else None,
        target_prep_minutes=target,
    ), now


def test_clock_runs_from_start_of_preparation():
    # Waited 30 min but only cooking for 3 min with a 10 min target: not delayed
    order, now = _order(OrderStatus.PREPARING, placed_ago=30, prep_ago=3)
    elapsed, urgency = prep_timing(order, now)
    assert 175 <= elapsed <= 185 and urgency == "NORMAL"


def test_warning_at_80_percent_and_delayed_after_target():
    assert prep_timing(*_order(OrderStatus.PREPARING, 9, prep_ago=8.5))[1] == "WARNING"
    assert prep_timing(*_order(OrderStatus.PREPARING, 12, prep_ago=11))[1] == "DELAYED"


def test_target_is_per_order_not_fixed_15_minutes():
    # A 40 minute dish is fine at 20 minutes (old code flagged everything at 15)
    assert prep_timing(*_order(OrderStatus.PREPARING, 20, prep_ago=20, target=40))[1] == "NORMAL"
    # A 5 minute drink is late at 6 minutes
    assert prep_timing(*_order(OrderStatus.PREPARING, 6, prep_ago=6, target=5))[1] == "DELAYED"


def test_waiting_ticket_counts_from_placement_and_ready_ticket_stops():
    assert prep_timing(*_order(OrderStatus.NEW, 11))[1] == "DELAYED"
    elapsed, urgency = prep_timing(*_order(OrderStatus.READY, 30, prep_ago=20, ready_ago=12))
    assert 475 <= elapsed <= 485 and urgency == "NORMAL"


async def _seed(status, prep_ago, target):
    async with TestSessionLocal() as s:
        num = 20000 + uuid.uuid4().int % 900000  # far from other tests' table numbers
        table = Table(restaurant_id=DEMO_RESTAURANT_A_ID, table_number=num, name=f"T{num}",
                      qr_code_token=f"pt_{uuid.uuid4().hex[:10]}", capacity=2, status=TableStatus.OCCUPIED)
        s.add(table)
        await s.flush()
        now = get_utc_now()
        order = Order(restaurant_id=DEMO_RESTAURANT_A_ID, table_id=table.id, order_number=num,
                      display_number=f"ORD-{num}", status=status, subtotal=Decimal("100"), tax_amount=Decimal("0"),
                      total_amount=Decimal("100"), placed_at=now - timedelta(minutes=prep_ago + 1),
                      preparing_started_at=now - timedelta(minutes=prep_ago), target_prep_minutes=target)
        s.add(order)
        await s.flush()
        s.add(OrderItem(order_id=order.id, item_name="Karahi", kitchen_station="hot_kitchen", quantity=1,
                        unit_price=Decimal("100"), total_price=Decimal("100"), status="PREPARING"))
        await s.commit()
        return str(order.id)


@pytest.mark.asyncio
async def test_delayed_filter_returns_only_late_tickets(client: AsyncClient):
    hdr = await _hdr(client)
    late = await _seed(OrderStatus.PREPARING, prep_ago=30, target=10)
    on_time = await _seed(OrderStatus.PREPARING, prep_ago=2, target=10)
    res = await client.get("/api/v1/kds/orders/active?status=delayed", headers=hdr)
    assert res.status_code == 200
    ids = {o["id"] for o in res.json()}
    assert late in ids and on_time not in ids
    assert all(o["urgency_level"] == "DELAYED" for o in res.json())
    summary = (await client.get("/api/v1/kds/summary", headers=hdr)).json()
    assert summary["delayed"] >= 1


@pytest.mark.asyncio
async def test_category_station_is_used_for_new_dishes_and_can_reroute(client: AsyncClient):
    hdr = await _hdr(client, "manager@mezflow.com", "manager123")
    cat = await client.post("/api/v1/menu/categories", headers=hdr,
                            json={"name": f"BBQ {uuid.uuid4().hex[:4]}", "default_station": "grill"})
    assert cat.status_code == 201 and cat.json()["default_station"] == "grill"
    cat_id = cat.json()["id"]
    dish = await client.post("/api/v1/menu/items", headers=hdr,
                             json={"category_id": cat_id, "name": "Tikka", "price": "900.00"})
    assert dish.status_code == 201 and dish.json()["kitchen_station"] == "grill"
    # An explicit station on the dish still wins
    own = await client.post("/api/v1/menu/items", headers=hdr,
                            json={"category_id": cat_id, "name": "Lassi", "price": "200.00", "kitchen_station": "beverage"})
    assert own.json()["kitchen_station"] == "beverage"
    # Re-mapping the category moves its dishes
    upd = await client.patch(f"/api/v1/menu/categories/{cat_id}", headers=hdr, json={"default_station": "fry"})
    assert upd.status_code == 200 and upd.json()["default_station"] == "fry"
    async with TestSessionLocal() as s:
        stations = (await s.execute(select(MenuItem.kitchen_station).where(MenuItem.category_id == uuid.UUID(cat_id)))).scalars().all()
    assert set(stations) == {"fry"}


@pytest.mark.asyncio
async def test_odd_stored_station_does_not_break_the_public_menu(client: AsyncClient):
    async with TestSessionLocal() as s:
        cat = (await s.execute(select(MenuCategory).where(MenuCategory.restaurant_id == DEMO_RESTAURANT_A_ID))).scalars().first()
        s.add(MenuItem(restaurant_id=DEMO_RESTAURANT_A_ID, category_id=cat.id, name="Legacy Oven Dish",
                       price=Decimal("100"), kitchen_station="tandoor"))
        await s.commit()
    assert (await client.get(f"/api/v1/restaurants/{DEMO_RESTAURANT_A_ID}/menu")).status_code == 200

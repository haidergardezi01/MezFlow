"""Module 12: dashboard numbers come from real orders and payments; CSV export."""
import csv
import io
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.base import get_utc_now
from app.models.menu import MenuCategory, MenuItem
from app.models.order import Order, OrderItem, OrderStatus
from app.models.restaurant import Restaurant
from app.models.table import Table, TableStatus
from app.core.security import get_password_hash
from app.models.user import User, UserRole
from tests.conftest import TestSessionLocal

API = "/api/v1"


@pytest.fixture
async def shop():
    """A fresh restaurant with two categories and a manager, so numbers are exact."""
    async with TestSessionLocal() as s:
        r = Restaurant(name="Report Cafe", slug=f"report-{uuid.uuid4().hex[:8]}", currency="PKR", is_active=True)
        s.add(r)
        await s.flush()
        grill = MenuCategory(restaurant_id=r.id, name="Grill", default_station="grill")
        drinks = MenuCategory(restaurant_id=r.id, name="Drinks", default_station="beverage")
        s.add_all([grill, drinks])
        await s.flush()
        tikka = MenuItem(restaurant_id=r.id, category_id=grill.id, name="Tikka", price=Decimal("1000"), kitchen_station="grill")
        lassi = MenuItem(restaurant_id=r.id, category_id=drinks.id, name="Lassi", price=Decimal("200"), kitchen_station="beverage")
        t = Table(restaurant_id=r.id, table_number=1, name="Table 1", qr_code_token=f"rp_{uuid.uuid4().hex}", status=TableStatus.AVAILABLE)
        email = f"rep-{uuid.uuid4().hex[:6]}@mezflow.com"
        s.add_all([tikka, lassi, t, User(restaurant_id=r.id, email=email, hashed_password=get_password_hash("Manager123"),
                                         role=UserRole.MANAGER, is_active=True, is_verified=True)])
        await s.commit()
        return {"r": r.id, "grill": grill.id, "drinks": drinks.id, "tikka": tikka.id, "lassi": lassi.id, "table": t.id, "email": email}


async def _order(shop, n, status, lines, prep=None, target=10, days_ago=0, accept_after=2):
    """lines: [(item_key, qty)] ; prep: minutes from start of cooking to ready."""
    placed = get_utc_now() - timedelta(days=days_ago, minutes=60)
    async with TestSessionLocal() as s:
        o = Order(restaurant_id=shop["r"], table_id=shop["table"], order_number=n, display_number=f"ORD-{n:03d}",
                  status=status, subtotal=Decimal("0"), tax_amount=Decimal("0"), total_amount=Decimal("0"),
                  placed_at=placed, target_prep_minutes=target,
                  confirmed_at=placed + timedelta(minutes=accept_after) if status != OrderStatus.NEW else None)
        if prep is not None:
            o.preparing_started_at = placed + timedelta(minutes=accept_after)
            o.ready_at = o.preparing_started_at + timedelta(minutes=prep)
        if status == OrderStatus.DISPATCHED:
            o.dispatched_at = (o.ready_at or placed) + timedelta(minutes=1)
        s.add(o)
        await s.flush()
        total = Decimal("0")
        for key, qty in lines:
            price = Decimal("1000") if key == "tikka" else Decimal("200")
            s.add(OrderItem(order_id=o.id, item_id=shop[key], item_name=key.title(), kitchen_station="grill" if key == "tikka" else "beverage",
                            quantity=qty, unit_price=price, total_price=price * qty, status="READY"))
            total += price * qty
        o.subtotal = o.total_amount = total
        await s.commit()


async def _hdr(client, email, pw="Manager123"):
    res = await client.post(f"{API}/auth/login", json={"username": email, "password": pw})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.asyncio
async def test_summary_numbers_are_exact(client: AsyncClient, shop):
    await _order(shop, 1, OrderStatus.DISPATCHED, [("tikka", 2), ("lassi", 1)], prep=8)    # on time
    await _order(shop, 2, OrderStatus.DISPATCHED, [("tikka", 1)], prep=14)                 # late (target 10)
    await _order(shop, 3, OrderStatus.CANCELLED, [("tikka", 1)])                            # excluded from sales
    await _order(shop, 4, OrderStatus.PREPARING, [("lassi", 3)], accept_after=4)           # still cooking
    await _order(shop, 5, OrderStatus.DISPATCHED, [("lassi", 1)], prep=5, days_ago=40)     # outside range
    h = await _hdr(client, shop["email"])
    res = await client.get(f"{API}/reports/summary", headers=h)
    assert res.status_code == 200, res.text
    r = res.json()
    assert r["orders"] == 4 and r["orders_served"] == 2 and r["orders_cancelled"] == 1 and r["orders_open"] == 1
    assert r["items_sold"] == 7                         # 3 + 1 + 3
    assert Decimal(r["food_sales"]) == Decimal("3800")  # 2200 + 1000 + 600
    assert r["avg_prep_minutes"] == 11.0                # (8 + 14) / 2
    assert r["delayed_orders"] == 1 and r["delayed_rate"] == 0.5
    assert r["avg_accept_minutes"] == pytest.approx(2.7, abs=0.1)  # (2 + 2 + 4) / 3
    assert len(r["by_day"]) == 7 and sum(d["orders"] for d in r["by_day"]) == 3
    cats = {c["label"]: c for c in r["by_category"]}
    assert cats["Grill"]["items"] == 3 and Decimal(cats["Grill"]["sales"]) == Decimal("3000")
    assert cats["Drinks"]["items"] == 4
    assert r["top_dishes"][0]["label"] in ("Tikka", "Lassi")

    only_drinks = (await client.get(f"{API}/reports/summary?category_id={shop['drinks']}", headers=h)).json()
    assert only_drinks["orders"] == 2 and Decimal(only_drinks["food_sales"]) == Decimal("800")

    today = datetime.now(ZoneInfo("Asia/Karachi")).date()
    wide = (await client.get(f"{API}/reports/summary?from={today - timedelta(days=60)}&to={today}", headers=h)).json()
    assert wide["orders"] == 5


@pytest.mark.asyncio
async def test_summary_validation_and_access(client: AsyncClient, shop):
    h = await _hdr(client, shop["email"])
    assert (await client.get(f"{API}/reports/summary?from=2026-05-10&to=2026-05-01", headers=h)).status_code == 422
    assert (await client.get(f"{API}/reports/summary?from=2020-01-01&to=2026-05-01", headers=h)).status_code == 422
    other_cat = (await client.get(f"{API}/reports/summary?category_id={uuid.uuid4()}", headers=h))
    assert other_cat.status_code == 404
    kitchen = await _hdr(client, "kitchen@mezflow.com", "kitchen123")
    assert (await client.get(f"{API}/reports/summary", headers=kitchen)).status_code == 403
    assert (await client.get(f"{API}/reports/orders.csv", headers=kitchen)).status_code == 403
    # Another restaurant's manager sees none of these orders
    await _order(shop, 9, OrderStatus.DISPATCHED, [("tikka", 1)], prep=5)
    other = await _hdr(client, "manager-b@mezflow.com", "manager123")
    b = (await client.get(f"{API}/reports/summary", headers=other)).json()
    assert all(d["label"] != "Tikka" for d in b["top_dishes"])


@pytest.mark.asyncio
async def test_csv_export(client: AsyncClient, shop):
    await _order(shop, 1, OrderStatus.DISPATCHED, [("tikka", 2), ("lassi", 1)], prep=12)
    await _order(shop, 2, OrderStatus.CANCELLED, [("lassi", 1)])
    h = await _hdr(client, shop["email"])
    res = await client.get(f"{API}/reports/orders.csv", headers=h)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    assert "attachment" in res.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(res.text.lstrip("﻿"))))
    assert [r["order"] for r in rows] == ["ORD-001", "ORD-002"]
    first = rows[0]
    assert first["items"] == "3" and first["food_total"] == "2200.00" and first["delayed"] == "yes"
    assert "2x Tikka" in first["dishes"] and first["prep_minutes"] == "12.0"
    assert rows[1]["status"] == "CANCELLED"

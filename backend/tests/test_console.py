"""Module 10: management console rules (categories, tables, audit coverage)."""
import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.table import Table, TableStatus
from tests.conftest import DEMO_RESTAURANT_A_ID, TestSessionLocal

API = "/api/v1"


async def _mgr(client, email="manager@mezflow.com"):
    res = await client.post(f"{API}/auth/login", json={"username": email, "password": "manager123"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _actions(resource_id):
    async with TestSessionLocal() as s:
        return (await s.execute(select(AuditLog.action).where(AuditLog.resource_id == str(resource_id)))).scalars().all()


@pytest.mark.asyncio
async def test_category_edit_delete_rules(client: AsyncClient):
    mh = await _mgr(client)
    cat = (await client.post(f"{API}/menu/categories", headers=mh, json={"name": f"Soups {uuid.uuid4().hex[:4]}"})).json()
    ren = await client.patch(f"{API}/menu/categories/{cat['id']}", headers=mh, json={"name": "Hot Soups"})
    assert ren.status_code == 200 and ren.json()["name"] == "Hot Soups"
    dish = (await client.post(f"{API}/menu/items", headers=mh,
                              json={"category_id": cat["id"], "name": "Chicken Corn", "price": "450.00"})).json()
    # A category with dishes cannot vanish (its dishes would stay orderable but hidden)
    blocked = await client.delete(f"{API}/menu/categories/{cat['id']}", headers=mh)
    assert blocked.status_code == 409 and "dish" in blocked.json()["detail"]
    assert (await client.delete(f"{API}/menu/items/{dish['id']}", headers=mh)).status_code == 204
    assert (await client.delete(f"{API}/menu/categories/{cat['id']}", headers=mh)).status_code == 204
    menu = (await client.get(f"{API}/restaurants/{DEMO_RESTAURANT_A_ID}/menu")).json()
    assert all(c["id"] != cat["id"] for c in menu["categories"])
    assert {"MENU_CATEGORY_CREATED", "MENU_CATEGORY_UPDATED", "MENU_CATEGORY_DELETED"} <= set(await _actions(cat["id"]))
    assert {"MENU_ITEM_CREATED", "MENU_ITEM_DELETED"} <= set(await _actions(dish["id"]))
    # Other restaurant's manager cannot touch it
    other = await _mgr(client, "manager-b@mezflow.com")
    assert (await client.patch(f"{API}/menu/categories/{cat['id']}", headers=other, json={"name": "x"})).status_code == 404


@pytest.mark.asyncio
async def test_dish_edit_is_audited_and_cannot_move_to_foreign_category(client: AsyncClient):
    mh = await _mgr(client)
    menu = (await client.get(f"{API}/restaurants/{DEMO_RESTAURANT_A_ID}/menu")).json()
    cat_id = menu["categories"][0]["id"]
    dish = (await client.post(f"{API}/menu/items", headers=mh,
                              json={"category_id": cat_id, "name": "Audit Dish", "price": "300.00"})).json()
    upd = await client.patch(f"{API}/menu/items/{dish['id']}", headers=mh, json={"price": "350.00", "expected_prep_minutes": 9})
    assert upd.status_code == 200 and Decimal(upd.json()["price"]) == Decimal("350.00")
    assert "MENU_ITEM_UPDATED" in await _actions(dish["id"])
    other_mgr = await _mgr(client, "manager-b@mezflow.com")
    foreign_cat = (await client.post(f"{API}/menu/categories", headers=other_mgr, json={"name": f"B cat {uuid.uuid4().hex[:4]}"})).json()
    bad = await client.patch(f"{API}/menu/items/{dish['id']}", headers=mh, json={"category_id": foreign_cat["id"]})
    assert bad.status_code == 400


@pytest.mark.asyncio
async def test_table_edit_and_safe_delete(client: AsyncClient):
    mh = await _mgr(client)
    num = 9900 + uuid.uuid4().int % 90
    t = (await client.post(f"{API}/tables", headers=mh, json={"table_number": num, "capacity": 4, "status": "awaiting_cleanup"})).json()
    assert t["status"] == "available"  # a new table always starts free
    upd = await client.patch(f"{API}/tables/{t['id']}", headers=mh, json={"name": "Patio 1", "capacity": 6, "status": "occupied"})
    assert upd.status_code == 200 and upd.json()["name"] == "Patio 1" and upd.json()["capacity"] == 6
    assert upd.json()["status"] == "available"  # status cannot be forced from the console
    existing = (await client.get(f"{API}/tables", headers=mh)).json()
    taken = next(x["table_number"] for x in existing if x["id"] != t["id"])
    assert (await client.patch(f"{API}/tables/{t['id']}", headers=mh, json={"table_number": taken})).status_code == 400

    # A table that has been used keeps its history: cannot be deleted
    await client.post(f"{API}/sessions/join", json={"qr_code_token": t["qr_code_token"], "display_name": "Guest"})
    assert (await client.delete(f"{API}/tables/{t['id']}", headers=mh)).status_code == 409
    async with TestSessionLocal() as s:
        row = (await s.execute(select(Table).where(Table.id == uuid.UUID(t["id"])))).scalar_one()
        assert row.status == TableStatus.OCCUPIED

    fresh = (await client.post(f"{API}/tables", headers=mh, json={"table_number": num + 100, "capacity": 2})).json()
    assert (await client.delete(f"{API}/tables/{fresh['id']}", headers=mh)).status_code == 204
    assert "TABLE_UPDATED" in await _actions(t["id"])
    assert "TABLE_DELETED" in await _actions(fresh["id"])

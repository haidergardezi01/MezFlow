"""Module 11: diner service requests and the staff queue."""
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.security import get_password_hash
from app.models.table import Table, TableStatus
from app.models.user import User, UserRole
from tests.conftest import DEMO_RESTAURANT_A_ID, DEMO_RESTAURANT_B_ID, TestSessionLocal

API = "/api/v1"


async def _staff(role, restaurant_id=DEMO_RESTAURANT_A_ID):
    email = f"sr-{role.value}-{uuid.uuid4().hex[:6]}@mezflow.com"
    async with TestSessionLocal() as s:
        s.add(User(restaurant_id=restaurant_id, email=email, hashed_password=get_password_hash("StaffPass123"),
                   role=role, is_active=True, is_verified=True))
        await s.commit()
    return email


async def _hdr(client, email, pw="StaffPass123"):
    res = await client.post(f"{API}/auth/login", json={"username": email, "password": pw})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _seat(client, name="Hina"):
    token = f"sr_{uuid.uuid4().hex[:10]}"
    async with TestSessionLocal() as s:
        num = 9100 + uuid.uuid4().int % 800
        s.add(Table(restaurant_id=DEMO_RESTAURANT_A_ID, table_number=num, name=f"Table {num}", qr_code_token=token,
                    capacity=4, status=TableStatus.AVAILABLE))
        await s.commit()
    j = (await client.post(f"{API}/sessions/join", json={"qr_code_token": token, "display_name": name})).json()
    return j["id"], {"X-Diner-ID": j["current_diner"]["id"]}, num


@pytest.mark.asyncio
async def test_request_queue_acknowledge_done(client: AsyncClient):
    sid, dh, num = await _seat(client)
    res = await client.post(f"{API}/sessions/{sid}/service-requests", headers=dh, json={"kind": "water"})
    assert res.status_code == 201, res.text
    req = res.json()
    assert req["status"] == "open" and req["label"] == "Water refill" and req["table_number"] == num

    # Pressing again does not create a duplicate
    again = await client.post(f"{API}/sessions/{sid}/service-requests", headers=dh, json={"kind": "water"})
    assert again.json()["id"] == req["id"]

    waiter = await _hdr(client, await _staff(UserRole.SERVICE_STAFF))
    q = (await client.get(f"{API}/service-requests", headers=waiter)).json()
    assert any(r["id"] == req["id"] for r in q)

    ack = await client.post(f"{API}/service-requests/{req['id']}/acknowledge", headers=waiter)
    assert ack.status_code == 200 and ack.json()["status"] == "acknowledged" and ack.json()["acknowledged_by"]
    assert (await client.post(f"{API}/service-requests/{req['id']}/acknowledge", headers=waiter)).status_code == 409

    mine = (await client.get(f"{API}/sessions/{sid}/service-requests", headers=dh)).json()
    assert mine[0]["status"] == "acknowledged"

    fin = await client.post(f"{API}/service-requests/{req['id']}/done", headers=waiter)
    assert fin.status_code == 200 and fin.json()["done_at"]
    assert all(r["id"] != req["id"] for r in (await client.get(f"{API}/service-requests", headers=waiter)).json())
    # After it is done the table can ask again
    new = await client.post(f"{API}/sessions/{sid}/service-requests", headers=dh, json={"kind": "water"})
    assert new.status_code == 201 and new.json()["id"] != req["id"]


@pytest.mark.asyncio
async def test_queue_is_oldest_first(client: AsyncClient):
    sid1, dh1, _ = await _seat(client, "First")
    sid2, dh2, _ = await _seat(client, "Second")
    a = (await client.post(f"{API}/sessions/{sid1}/service-requests", headers=dh1, json={"kind": "waiter"})).json()
    b = (await client.post(f"{API}/sessions/{sid2}/service-requests", headers=dh2, json={"kind": "other", "note": "Need a high chair"})).json()
    waiter = await _hdr(client, await _staff(UserRole.SERVICE_STAFF))
    ids = [r["id"] for r in (await client.get(f"{API}/service-requests", headers=waiter)).json()]
    assert ids.index(a["id"]) < ids.index(b["id"])
    assert b["note"] == "Need a high chair"


@pytest.mark.asyncio
async def test_service_request_access_rules(client: AsyncClient):
    sid, dh, _ = await _seat(client)
    _, other, _ = await _seat(client, "Other")
    assert (await client.post(f"{API}/sessions/{sid}/service-requests", headers=other, json={"kind": "waiter"})).status_code == 403
    assert (await client.post(f"{API}/sessions/{sid}/service-requests", headers=dh, json={"kind": "pizza"})).status_code == 422
    req = (await client.post(f"{API}/sessions/{sid}/service-requests", headers=dh, json={"kind": "waiter"})).json()
    kitchen = await _hdr(client, "kitchen@mezflow.com", "kitchen123")
    assert (await client.get(f"{API}/service-requests", headers=kitchen)).status_code == 403
    other_rest = await _hdr(client, await _staff(UserRole.SERVICE_STAFF, DEMO_RESTAURANT_B_ID))
    assert (await client.post(f"{API}/service-requests/{req['id']}/acknowledge", headers=other_rest)).status_code == 404
    assert all(r["id"] != req["id"] for r in (await client.get(f"{API}/service-requests", headers=other_rest)).json())

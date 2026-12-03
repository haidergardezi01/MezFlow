"""Fixes from the independent review of the branch."""
import asyncio
import csv
import io
import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.api.v1.endpoints import auth as auth_endpoints
from app.core.config import settings
from app.core.security import get_password_hash
from app.models.service_request import ServiceRequest
from app.models.session import SessionStatus, TableSession
from app.models.table import Table, TableStatus
from app.models.user import User, UserRole
from tests.conftest import DEMO_RESTAURANT_A_ID, TestSessionLocal
from tests.test_hardening import _add, _join, _login, _new_dish, _new_table, _submit

API = "/api/v1"


async def _serve(client, oid):
    kh = await _login(client, "kitchen@mezflow.com", "kitchen123")
    for _ in range(4):
        await client.patch(f"{API}/kds/orders/{oid}/bump", json={}, headers=kh)


@pytest.mark.asyncio
async def test_real_restaurant_token_cannot_be_derived_from_slug(client: AsyncClient):
    _, num = await _new_table()  # restaurant A = demo-bistro: short links allowed for the demo
    assert (await client.get(f"{API}/tables/lookup/table-{num}?restaurant=demo-bistro")).status_code == 200
    old = settings.DEMO_RESTAURANT_SLUG
    settings.DEMO_RESTAURANT_SLUG = None
    try:
        assert (await client.get(f"{API}/tables/lookup/table-{num}?restaurant=demo-bistro")).status_code == 404
    finally:
        settings.DEMO_RESTAURANT_SLUG = old


@pytest.mark.asyncio
async def test_two_cashiers_paying_at_once_one_wins(client: AsyncClient):
    token, _ = await _new_table()
    dish, _ = await _new_dish()
    sid, did = await _join(client, token)
    await _add(client, sid, did, dish)
    await _serve(client, (await _submit(client, sid, did)).json()["id"])
    mh = await _login(client, "manager@mezflow.com", "manager123")
    r1, r2 = await asyncio.gather(
        client.post(f"{API}/billing/sessions/{sid}/pay", headers=mh, json={"method": "card"}),
        client.post(f"{API}/billing/sessions/{sid}/pay", headers=mh, json={"method": "cash"}),
    )
    assert sorted([r1.status_code, r2.status_code]) == [200, 409]


@pytest.mark.asyncio
async def test_payment_refused_if_bill_changed(client: AsyncClient):
    token, _ = await _new_table()
    dish, _ = await _new_dish(price="500.00")
    sid, did = await _join(client, token)
    await _add(client, sid, did, dish)
    await _serve(client, (await _submit(client, sid, did)).json()["id"])
    mh = await _login(client, "manager@mezflow.com", "manager123")
    stale = await client.post(f"{API}/billing/sessions/{sid}/pay", headers=mh, json={"method": "cash", "expected_total": "900"})
    assert stale.status_code == 409 and "changed" in stale.json()["detail"]
    bill = (await client.get(f"{API}/billing/sessions/{sid}", headers=mh)).json()
    ok = await client.post(f"{API}/billing/sessions/{sid}/pay", headers=mh, json={"method": "cash", "expected_total": bill["total"]})
    assert ok.status_code == 200


@pytest.mark.asyncio
async def test_table_with_nothing_to_pay_can_be_closed(client: AsyncClient):
    token, table_num = await _new_table()
    sid, did = await _join(client, token)
    await client.post(f"{API}/sessions/{sid}/service-requests", headers={"X-Diner-ID": did}, json={"kind": "water"})
    waiter_email = f"w-{uuid.uuid4().hex[:6]}@mezflow.com"
    async with TestSessionLocal() as s:
        s.add(User(restaurant_id=DEMO_RESTAURANT_A_ID, email=waiter_email, hashed_password=get_password_hash("StaffPass123"),
                   role=UserRole.SERVICE_STAFF, is_active=True, is_verified=True))
        await s.commit()
    wh = await _login(client, waiter_email, "StaffPass123")
    res = await client.post(f"{API}/billing/sessions/{sid}/close", headers=wh, json={})
    assert res.status_code == 200 and res.json()["status"] == "CLOSED"
    async with TestSessionLocal() as s:
        t = (await s.execute(select(Table).where(Table.qr_code_token == token))).scalar_one()
        assert t.status == TableStatus.AWAITING_CLEANUP
        open_reqs = (await s.execute(select(ServiceRequest).where(ServiceRequest.session_id == uuid.UUID(sid),
                                                                  ServiceRequest.status != "done"))).scalars().all()
        assert open_reqs == []
    # A table with something to pay cannot be closed this way
    token2, _ = await _new_table()
    dish, _ = await _new_dish()
    sid2, did2 = await _join(client, token2)
    await _add(client, sid2, did2, dish)
    await _serve(client, (await _submit(client, sid2, did2)).json()["id"])
    assert (await client.post(f"{API}/billing/sessions/{sid2}/close", headers=wh, json={})).status_code == 409


@pytest.mark.asyncio
async def test_paying_closes_open_service_requests(client: AsyncClient):
    token, _ = await _new_table()
    dish, _ = await _new_dish()
    sid, did = await _join(client, token)
    await client.post(f"{API}/sessions/{sid}/service-requests", headers={"X-Diner-ID": did}, json={"kind": "waiter"})
    await _add(client, sid, did, dish)
    await _serve(client, (await _submit(client, sid, did)).json()["id"])
    mh = await _login(client, "manager@mezflow.com", "manager123")
    assert (await client.post(f"{API}/billing/sessions/{sid}/pay", headers=mh, json={"method": "card"})).status_code == 200
    queue = (await client.get(f"{API}/service-requests", headers=mh)).json()
    assert all(r["session_id"] != sid for r in queue)


@pytest.mark.asyncio
async def test_status_endpoint_cannot_cancel(client: AsyncClient):
    token, _ = await _new_table()
    dish, _ = await _new_dish()
    sid, did = await _join(client, token)
    await _add(client, sid, did, dish)
    oid = (await _submit(client, sid, did)).json()["id"]
    kh = await _login(client, "kitchen@mezflow.com", "kitchen123")
    res = await client.patch(f"{API}/orders/{oid}/status", headers=kh, json={"status": "CANCELLED"})
    assert res.status_code == 400


@pytest.mark.asyncio
async def test_two_people_scanning_at_once_share_one_session(client: AsyncClient):
    token, _ = await _new_table()
    a, b = await asyncio.gather(
        client.post(f"{API}/sessions/join", json={"qr_code_token": token, "display_name": "A"}),
        client.post(f"{API}/sessions/join", json={"qr_code_token": token, "display_name": "B"}),
    )
    assert a.status_code == 200 and b.status_code == 200
    assert a.json()["id"] == b.json()["id"]
    async with TestSessionLocal() as s:
        t = (await s.execute(select(Table).where(Table.qr_code_token == token))).scalar_one()
        n = (await s.execute(select(TableSession).where(TableSession.table_id == t.id,
                                                       TableSession.status == SessionStatus.ACTIVE))).scalars().all()
        assert len(n) == 1


@pytest.mark.asyncio
async def test_null_fields_do_not_crash(client: AsyncClient):
    mh = await _login(client, "manager@mezflow.com", "manager123")
    for body in ({"operating_hours": None}, {"tax_rate": None}, {"name": None}):
        assert (await client.patch(f"{API}/restaurant/settings", headers=mh, json=body)).status_code == 200, body
    t = (await client.post(f"{API}/tables", headers=mh, json={"table_number": 30000 + uuid.uuid4().int % 9000})).json()
    for body in ({"capacity": None}, {"table_number": None}):
        assert (await client.patch(f"{API}/tables/{t['id']}", headers=mh, json=body)).status_code == 200, body


@pytest.mark.asyncio
async def test_login_code_answer_is_the_same_for_every_email(client: AsyncClient, monkeypatch):
    from app.services import notify

    async def fake_send(to, subject, body, html=None):
        pass

    monkeypatch.setattr(notify, "send_email", fake_send)
    first = await client.post(f"{API}/auth/login-code/request", json={"email": "kitchen@mezflow.com"})
    again = await client.post(f"{API}/auth/login-code/request", json={"email": "kitchen@mezflow.com"})
    unknown = await client.post(f"{API}/auth/login-code/request", json={"email": "ghost-user@example.com"})
    assert first.status_code == again.status_code == unknown.status_code == 200
    assert again.json()["message"] == unknown.json()["message"]

    async def broken(to, subject, body, html=None):
        raise notify.NotifyError("smtp down")

    monkeypatch.setattr(notify, "send_email", broken)
    monkeypatch.setattr(settings, "SIGNUP_CODE_RESEND_SECONDS", 0)
    assert (await client.post(f"{API}/auth/login-code/request", json={"email": "kitchen@mezflow.com"})).status_code == 200


@pytest.mark.asyncio
async def test_switched_off_staff_blocked_on_google_sign_in_too(client: AsyncClient, monkeypatch):
    from app.api import deps

    clerk_id = f"user_{uuid.uuid4().hex[:10]}"
    async with TestSessionLocal() as s:
        s.add(User(restaurant_id=DEMO_RESTAURANT_A_ID, clerk_user_id=clerk_id, email=f"{clerk_id}@x.com",
                   role=UserRole.CASHIER, is_active=False, is_verified=True))
        await s.commit()
    monkeypatch.setattr(deps, "_try_decode_clerk_token", lambda t: {"sub": clerk_id, "org_id": "org_any"} if t == "clerk-token" else None)
    res = await client.get(f"{API}/billing/floor", headers={"Authorization": "Bearer clerk-token"})
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_csv_cells_cannot_become_formulas(client: AsyncClient):
    token, _ = await _new_table()
    dish, _ = await _new_dish()
    j = (await client.post(f"{API}/sessions/join", json={"qr_code_token": token, "display_name": "=HYPERLINK(1)"})).json()
    await _add(client, j["id"], j["current_diner"]["id"], dish)
    await _submit(client, j["id"], j["current_diner"]["id"])
    mh = await _login(client, "manager@mezflow.com", "manager123")
    text = (await client.get(f"{API}/reports/orders.csv", headers=mh)).text.lstrip("﻿")
    rows = list(csv.DictReader(io.StringIO(text)))
    names = [r["placed_by"] for r in rows if "HYPERLINK" in r["placed_by"]]
    assert names and all(n.startswith("'=") for n in names)
    assert all(r["table"] for r in rows)

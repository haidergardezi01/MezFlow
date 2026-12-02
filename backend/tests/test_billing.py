"""Modules 8 + 9: bill request, cashier payment, session close, table cleanup, settings."""
import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.security import get_password_hash
from app.models.audit import AuditLog
from app.models.menu import MenuCategory, MenuItem
from app.models.session import SessionStatus, TableSession
from app.models.table import Table, TableStatus
from app.models.user import User, UserRole
from tests.conftest import DEMO_RESTAURANT_A_ID, DEMO_RESTAURANT_B_ID, TestSessionLocal

API = "/api/v1"


async def _user(role: UserRole, restaurant_id=DEMO_RESTAURANT_A_ID):
    email = f"{role.value}-{uuid.uuid4().hex[:6]}@mezflow.com"
    async with TestSessionLocal() as s:
        s.add(User(restaurant_id=restaurant_id, email=email, hashed_password=get_password_hash("StaffPass123"),
                   role=role, is_active=True, is_verified=True))
        await s.commit()
    return email


async def _hdr(client, email, pw="StaffPass123"):
    res = await client.post(f"{API}/auth/login", json={"username": email, "password": pw})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _table():
    token = f"bill_{uuid.uuid4().hex[:10]}"
    async with TestSessionLocal() as s:
        num = 7000 + uuid.uuid4().int % 2000
        t = Table(restaurant_id=DEMO_RESTAURANT_A_ID, table_number=num, name=f"Table {num}", qr_code_token=token,
                  capacity=4, status=TableStatus.AVAILABLE)
        s.add(t)
        await s.commit()
        return token, t.id


async def _dish(price="1000.00"):
    async with TestSessionLocal() as s:
        cat = (await s.execute(select(MenuCategory).where(MenuCategory.restaurant_id == DEMO_RESTAURANT_A_ID))).scalars().first()
        d = MenuItem(restaurant_id=DEMO_RESTAURANT_A_ID, category_id=cat.id, name=f"Bill Dish {uuid.uuid4().hex[:4]}",
                     price=Decimal(price), expected_prep_minutes=10, kitchen_station="hot_kitchen", is_available=True)
        s.add(d)
        await s.commit()
        return d.id


async def _seated_table_with_order(client, qty=2, serve=True):
    token, table_id = await _table()
    dish = await _dish()
    join = (await client.post(f"{API}/sessions/join", json={"qr_code_token": token, "display_name": "Ayesha"})).json()
    sid, did = join["id"], join["current_diner"]["id"]
    dh = {"X-Diner-ID": did}
    assert (await client.post(f"{API}/sessions/{sid}/cart/items", headers=dh,
                              json={"item_id": str(dish), "quantity": qty, "selected_modifier_option_ids": []})).status_code == 201
    order = await client.post(f"{API}/sessions/{sid}/submit", headers=dh, json={})
    assert order.status_code == 201, order.text
    if serve:
        kh = await _hdr(client, "kitchen@mezflow.com", "kitchen123")
        for _ in range(4):  # NEW -> CONFIRMED -> PREPARING -> READY -> DISPATCHED
            assert (await client.patch(f"{API}/kds/orders/{order.json()['id']}/bump", headers=kh, json={})).status_code == 200
    return token, table_id, sid, did


@pytest.fixture
async def rates(client):
    """10% service charge and 16% tax for restaurant A, restored afterwards."""
    mh = await _hdr(client, "manager@mezflow.com", "manager123")
    res = await client.patch(f"{API}/restaurant/settings", headers=mh, json={"tax_rate": "16", "service_charge_rate": "10"})
    assert res.status_code == 200, res.text
    yield
    await client.patch(f"{API}/restaurant/settings", headers=mh, json={"tax_rate": "0", "service_charge_rate": "0"})


@pytest.mark.asyncio
async def test_full_bill_payment_and_cleanup_cycle(client: AsyncClient, rates):
    token, table_id, sid, did = await _seated_table_with_order(client, qty=2)  # 2 x 1000
    dh = {"X-Diner-ID": did}

    bill = await client.post(f"{API}/sessions/{sid}/bill-request", headers=dh)
    assert bill.status_code == 200, bill.text
    b = bill.json()
    assert Decimal(b["subtotal"]) == Decimal("2000.00")
    assert Decimal(b["service_charge"]) == Decimal("200.00")
    assert Decimal(b["tax_amount"]) == Decimal("320.00")
    assert Decimal(b["total"]) == Decimal("2520.00")
    assert b["bill_requested_at"]

    cashier = await _hdr(client, await _user(UserRole.CASHIER))
    floor = (await client.get(f"{API}/billing/floor", headers=cashier)).json()
    row = next(r for r in floor if r["table_id"] == str(table_id))
    assert row["status"] == "occupied" and row["bill_requested_at"] and row["session_id"] == sid

    short = await client.post(f"{API}/billing/sessions/{sid}/pay", headers=cashier, json={"method": "cash", "amount_received": "2000"})
    assert short.status_code == 400

    paid = await client.post(f"{API}/billing/sessions/{sid}/pay", headers=cashier, json={"method": "cash", "amount_received": "3000"})
    assert paid.status_code == 200, paid.text
    assert paid.json()["paid"] is True and paid.json()["status"] == "CLOSED"

    async with TestSessionLocal() as s:
        sess = (await s.execute(select(TableSession).where(TableSession.id == uuid.UUID(sid)))).scalar_one()
        table = (await s.execute(select(Table).where(Table.id == table_id))).scalar_one()
        assert sess.status == SessionStatus.CLOSED and sess.closed_at is not None
        # Payment closes the session but does NOT free the table
        assert table.status == TableStatus.AWAITING_CLEANUP
        actions = (await s.execute(select(AuditLog.action).where(AuditLog.resource_id == sid))).scalars().all()
        assert "BILL_REQUESTED" in actions and "BILL_PAID" in actions

    # Paying twice is refused; nobody can sit down until the table is cleaned
    assert (await client.post(f"{API}/billing/sessions/{sid}/pay", headers=cashier, json={"method": "card"})).status_code == 409
    assert (await client.post(f"{API}/sessions/join", json={"qr_code_token": token, "display_name": "Next"})).status_code == 409

    waiter = await _hdr(client, await _user(UserRole.SERVICE_STAFF))
    cleaned = await client.post(f"{API}/tables/{table_id}/cleaned", headers=waiter)
    assert cleaned.status_code == 200 and cleaned.json()["status"] == "available"
    assert (await client.post(f"{API}/tables/{table_id}/cleaned", headers=waiter)).status_code == 409

    again = await client.post(f"{API}/sessions/join", json={"qr_code_token": token, "display_name": "Next"})
    assert again.status_code == 200 and again.json()["id"] != sid


@pytest.mark.asyncio
async def test_cannot_close_bill_while_food_is_in_kitchen(client: AsyncClient):
    _, _, sid, did = await _seated_table_with_order(client, serve=False)
    cashier = await _hdr(client, await _user(UserRole.CASHIER))
    res = await client.post(f"{API}/billing/sessions/{sid}/pay", headers=cashier, json={"method": "card"})
    assert res.status_code == 409 and "kitchen" in res.json()["detail"]


@pytest.mark.asyncio
async def test_payment_roles_and_restaurant_isolation(client: AsyncClient):
    _, _, sid, did = await _seated_table_with_order(client)
    waiter = await _hdr(client, await _user(UserRole.SERVICE_STAFF))
    assert (await client.post(f"{API}/billing/sessions/{sid}/pay", headers=waiter, json={"method": "card"})).status_code == 403
    kitchen = await _hdr(client, "kitchen@mezflow.com", "kitchen123")
    assert (await client.get(f"{API}/billing/floor", headers=kitchen)).status_code == 403
    other_cashier = await _hdr(client, await _user(UserRole.CASHIER, DEMO_RESTAURANT_B_ID))
    assert (await client.post(f"{API}/billing/sessions/{sid}/pay", headers=other_cashier, json={"method": "card"})).status_code == 404
    assert (await client.get(f"{API}/billing/sessions/{sid}", headers=other_cashier)).status_code == 404
    manager = await _hdr(client, "manager@mezflow.com", "manager123")
    ok = await client.post(f"{API}/billing/sessions/{sid}/pay", headers=manager, json={"method": "card"})
    assert ok.status_code == 200 and ok.json()["payment_method"] == "card"


@pytest.mark.asyncio
async def test_only_diners_of_the_table_can_request_or_see_bill(client: AsyncClient):
    _, _, sid, _ = await _seated_table_with_order(client)
    _, _, _, other_diner = await _seated_table_with_order(client)
    assert (await client.post(f"{API}/sessions/{sid}/bill-request", headers={"X-Diner-ID": other_diner})).status_code == 403
    assert (await client.get(f"{API}/sessions/{sid}/bill", headers={"X-Diner-ID": other_diner})).status_code == 403


@pytest.mark.asyncio
async def test_bill_request_needs_an_order(client: AsyncClient):
    token, _ = await _table()
    join = (await client.post(f"{API}/sessions/join", json={"qr_code_token": token, "display_name": "Early"})).json()
    res = await client.post(f"{API}/sessions/{join['id']}/bill-request", headers={"X-Diner-ID": join["current_diner"]["id"]})
    assert res.status_code == 400


@pytest.mark.asyncio
async def test_settings_validation_and_access(client: AsyncClient):
    mh = await _hdr(client, "manager@mezflow.com", "manager123")
    assert (await client.patch(f"{API}/restaurant/settings", headers=mh, json={"tax_rate": "60"})).status_code == 422
    assert (await client.patch(f"{API}/restaurant/settings", headers=mh,
                               json={"operating_hours": {"mon": {"open": "25:00", "close": "23:00"}}})).status_code == 422
    assert (await client.patch(f"{API}/restaurant/settings", headers=mh,
                               json={"operating_hours": {"funday": {"open": "10:00", "close": "11:00"}}})).status_code == 422
    ok = await client.patch(f"{API}/restaurant/settings", headers=mh,
                            json={"operating_hours": {"fri": {"open": "14:00", "close": "23:30", "closed": False},
                                                      "mon": {"open": "12:00", "close": "22:00", "closed": True}}})
    assert ok.status_code == 200
    hours = ok.json()["operating_hours"]
    assert hours["fri"]["open"] == "14:00" and hours["mon"]["closed"] is True and set(hours) == {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
    kitchen = await _hdr(client, "kitchen@mezflow.com", "kitchen123")
    assert (await client.get(f"{API}/restaurant/settings", headers=kitchen)).status_code == 200
    assert (await client.patch(f"{API}/restaurant/settings", headers=kitchen, json={"tax_rate": "5"})).status_code == 403


# --- Module 10: staff roles and access ------------------------------------------------

@pytest.mark.asyncio
async def test_manager_changes_role_and_switches_access(client: AsyncClient):
    mh = await _hdr(client, "manager@mezflow.com", "manager123")
    email = await _user(UserRole.KITCHEN_STAFF)
    staff = next(u for u in (await client.get(f"{API}/auth/staff", headers=mh)).json() if u["email"] == email)

    res = await client.patch(f"{API}/auth/staff/{staff['id']}", headers=mh, json={"role": "cashier", "display_name": "Bilal"})
    assert res.status_code == 200, res.text
    assert res.json()["role"] == "cashier" and res.json()["profile"]["display_name"] == "Bilal"
    # New role applies at once (no new login needed): cashier can open the floor
    sh = await _hdr(client, email)
    assert (await client.get(f"{API}/billing/floor", headers=sh)).status_code == 200

    off = await client.patch(f"{API}/auth/staff/{staff['id']}", headers=mh, json={"is_active": False})
    assert off.status_code == 200 and off.json()["is_active"] is False
    assert (await client.get(f"{API}/billing/floor", headers=sh)).status_code in (401, 403)
    assert (await client.post(f"{API}/auth/login", json={"username": email, "password": "StaffPass123"})).status_code == 403
    on = await client.patch(f"{API}/auth/staff/{staff['id']}", headers=mh, json={"is_active": True})
    assert on.json()["is_active"] is True

    async with TestSessionLocal() as s:
        actions = (await s.execute(select(AuditLog.action).where(AuditLog.resource_id == staff["id"]))).scalars().all()
    assert actions.count("STAFF_UPDATED") == 3


@pytest.mark.asyncio
async def test_staff_update_guards(client: AsyncClient):
    mh = await _hdr(client, "manager@mezflow.com", "manager123")
    me = (await client.get(f"{API}/auth/me", headers=mh)).json()
    assert (await client.patch(f"{API}/auth/staff/{me['id']}", headers=mh, json={"role": "cashier"})).status_code == 400
    assert (await client.patch(f"{API}/auth/staff/{me['id']}", headers=mh, json={"is_active": False})).status_code == 400
    email = await _user(UserRole.SERVICE_STAFF)
    sid = next(u["id"] for u in (await client.get(f"{API}/auth/staff", headers=mh)).json() if u["email"] == email)
    assert (await client.patch(f"{API}/auth/staff/{sid}", headers=mh, json={"role": "customer"})).status_code == 400
    # Another restaurant's manager cannot touch this staff member
    other = await _hdr(client, "manager-b@mezflow.com", "manager123")
    assert (await client.patch(f"{API}/auth/staff/{sid}", headers=other, json={"role": "cashier"})).status_code == 404
    # Non-managers cannot change staff
    waiter = await _hdr(client, email)
    assert (await client.patch(f"{API}/auth/staff/{sid}", headers=waiter, json={"role": "manager"})).status_code == 403


@pytest.mark.asyncio
async def test_new_staff_email_is_lowercased_and_password_min_8(client: AsyncClient):
    mh = await _hdr(client, "manager@mezflow.com", "manager123")
    tag = uuid.uuid4().hex[:6]
    short = await client.post(f"{API}/auth/staff", headers=mh, json={
        "restaurant_id": str(DEMO_RESTAURANT_A_ID), "display_name": "Short Pw", "email": f"short{tag}@mezflow.com",
        "password": "abc123", "role": "kitchen_staff"})
    assert short.status_code == 422
    ok = await client.post(f"{API}/auth/staff", headers=mh, json={
        "restaurant_id": str(DEMO_RESTAURANT_A_ID), "display_name": "Upper Case", "email": f"Upper{tag}@MezFlow.COM",
        "password": "GoodPass123", "role": "kitchen_staff"})
    assert ok.status_code == 201 and ok.json()["email"] == f"upper{tag}@mezflow.com"


@pytest.mark.asyncio
async def test_audit_log_viewer_filters_and_actor(client: AsyncClient, rates):
    mh = await _hdr(client, "manager@mezflow.com", "manager123")
    logs = await client.get(f"{API}/auth/audit-logs?action=SETTINGS", headers=mh)
    assert logs.status_code == 200 and logs.json()
    assert all("SETTINGS" in l["action"] for l in logs.json())
    assert logs.json()[0]["actor"]
    kitchen = await _hdr(client, "kitchen@mezflow.com", "kitchen123")
    assert (await client.get(f"{API}/auth/audit-logs", headers=kitchen)).status_code == 403

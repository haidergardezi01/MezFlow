"""Security and correctness checks across QR access, ordering, the order state machine and stations."""
import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.models.menu import ItemModifierGroup, MenuCategory, MenuItem, ModifierOption
from app.models.order import Order, OrderStatus
from app.models.table import Table, TableStatus
from tests.conftest import DEMO_RESTAURANT_A_ID, DEMO_RESTAURANT_B_ID, TestSessionLocal


async def _login(client, email, password):
    res = await client.post("/api/v1/auth/login", json={"username": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _new_table(restaurant_id=DEMO_RESTAURANT_A_ID):
    token = f"t_hard_{uuid.uuid4().hex[:12]}"
    async with TestSessionLocal() as s:
        top = await s.execute(
            select(func.coalesce(func.max(Table.table_number), 2000)).where(Table.restaurant_id == restaurant_id)
        )
        num = int(top.scalar() or 2000) + 1
        s.add(Table(restaurant_id=restaurant_id, table_number=num, name=f"T{num}",
                    qr_code_token=token, capacity=4, status=TableStatus.AVAILABLE))
        await s.commit()
    return token, num


async def _new_dish(prep=15, price="500.00", option_price="50.00"):
    """A private dish with one optional add-on, so tests can change it freely."""
    async with TestSessionLocal() as s:
        cat = (await s.execute(select(MenuCategory).where(MenuCategory.restaurant_id == DEMO_RESTAURANT_A_ID))).scalars().first()
        dish = MenuItem(restaurant_id=DEMO_RESTAURANT_A_ID, category_id=cat.id, name=f"Test Dish {uuid.uuid4().hex[:4]}",
                        price=Decimal(price), expected_prep_minutes=prep, kitchen_station="grill", is_available=True)
        s.add(dish)
        await s.flush()
        grp = ItemModifierGroup(restaurant_id=DEMO_RESTAURANT_A_ID, item_id=dish.id, name="Add-ons",
                                selection_type="multiple", min_selections=0, max_selections=3, is_required=False)
        s.add(grp)
        await s.flush()
        opt = ModifierOption(group_id=grp.id, name="Extra Cheese", price_delta=Decimal(option_price), is_available=True)
        s.add(opt)
        await s.commit()
        return dish.id, opt.id


async def _join(client, token, name="Ali"):
    res = await client.post("/api/v1/sessions/join", json={"qr_code_token": token, "display_name": name})
    assert res.status_code == 200, res.text
    body = res.json()
    return body["id"], body["current_diner"]["id"]


async def _add(client, session_id, diner_id, item_id, options=(), qty=1):
    return await client.post(
        f"/api/v1/sessions/{session_id}/cart/items",
        json={"item_id": str(item_id), "quantity": qty, "selected_modifier_option_ids": [str(o) for o in options]},
        headers={"X-Diner-ID": diner_id},
    )


async def _submit(client, session_id, diner_id):
    return await client.post(f"/api/v1/sessions/{session_id}/submit", json={}, headers={"X-Diner-ID": diner_id})


# --- QR access -------------------------------------------------------------------

@pytest.mark.asyncio
async def test_table_number_alone_cannot_open_another_restaurants_table(client: AsyncClient):
    _, num = await _new_table(DEMO_RESTAURANT_B_ID)
    # Old bug: "/tables/lookup/<n>" matched table n of any restaurant
    assert (await client.get(f"/api/v1/tables/lookup/{num}")).status_code == 404
    assert (await client.get(f"/api/v1/tables/lookup/table-{num}?restaurant=demo-bistro")).status_code == 404
    # Short links only work for the public demo restaurant; a real restaurant needs its QR token
    assert (await client.get(f"/api/v1/tables/lookup/table-{num}?restaurant=other-bistro")).status_code == 404


@pytest.mark.asyncio
async def test_real_token_must_match_restaurant_in_link(client: AsyncClient):
    token, _ = await _new_table(DEMO_RESTAURANT_A_ID)
    assert (await client.get(f"/api/v1/tables/lookup/{token}?restaurant=demo-bistro")).status_code == 200
    assert (await client.get(f"/api/v1/tables/lookup/{token}?restaurant={DEMO_RESTAURANT_A_ID}")).status_code == 200
    assert (await client.get(f"/api/v1/tables/lookup/{token}?restaurant=other-bistro")).status_code == 404


# --- Ordering --------------------------------------------------------------------

@pytest.mark.asyncio
async def test_submit_rejects_dish_sold_out_after_adding(client: AsyncClient):
    token, _ = await _new_table()
    dish_id, _ = await _new_dish()
    sid, did = await _join(client, token)
    assert (await _add(client, sid, did, dish_id)).status_code == 201
    async with TestSessionLocal() as s:
        await s.execute(update(MenuItem).where(MenuItem.id == dish_id).values(is_available=False))
        await s.commit()
    res = await _submit(client, sid, did)
    assert res.status_code == 409 and "sold out" in res.json()["detail"]
    # The cart is unlocked again so the table can fix it
    async with TestSessionLocal() as s:
        await s.execute(update(MenuItem).where(MenuItem.id == dish_id).values(is_available=True))
        await s.commit()
    assert (await _submit(client, sid, did)).status_code == 201


@pytest.mark.asyncio
async def test_submit_uses_current_modifier_price(client: AsyncClient):
    token, _ = await _new_table()
    dish_id, opt_id = await _new_dish(price="500.00", option_price="50.00")
    sid, did = await _join(client, token)
    assert (await _add(client, sid, did, dish_id, [opt_id], qty=2)).status_code == 201
    async with TestSessionLocal() as s:
        await s.execute(update(ModifierOption).where(ModifierOption.id == opt_id).values(price_delta=Decimal("120.00")))
        await s.commit()
    res = await _submit(client, sid, did)
    assert res.status_code == 201, res.text
    assert Decimal(res.json()["subtotal"]) == Decimal("1240.00")  # (500 + 120) x 2


@pytest.mark.asyncio
async def test_diner_from_another_table_cannot_submit(client: AsyncClient):
    t1, _ = await _new_table()
    t2, _ = await _new_table()
    dish_id, _ = await _new_dish()
    sid1, did1 = await _join(client, t1, "Owner")
    _, did2 = await _join(client, t2, "Stranger")
    assert (await _add(client, sid1, did1, dish_id)).status_code == 201
    assert (await _submit(client, sid1, did2)).status_code == 403
    assert (await _submit(client, sid1, did1)).status_code == 201


@pytest.mark.asyncio
async def test_dish_from_other_restaurant_cannot_be_added(client: AsyncClient):
    token, _ = await _new_table(DEMO_RESTAURANT_B_ID)
    dish_id, _ = await _new_dish()  # belongs to restaurant A
    sid, did = await _join(client, token)
    assert (await _add(client, sid, did, dish_id)).status_code == 404


@pytest.mark.asyncio
async def test_order_prep_target_is_slowest_dish(client: AsyncClient):
    token, _ = await _new_table()
    quick, _ = await _new_dish(prep=5)
    slow, _ = await _new_dish(prep=25)
    sid, did = await _join(client, token)
    await _add(client, sid, did, quick)
    await _add(client, sid, did, slow)
    res = await _submit(client, sid, did)
    assert res.status_code == 201
    async with TestSessionLocal() as s:
        order = (await s.execute(select(Order).where(Order.id == uuid.UUID(res.json()["id"])))).scalar_one()
        assert order.target_prep_minutes == 25


# --- Order state machine -----------------------------------------------------------

async def _fresh_order(client):
    token, _ = await _new_table()
    dish_id, _ = await _new_dish()
    sid, did = await _join(client, token)
    await _add(client, sid, did, dish_id)
    res = await _submit(client, sid, did)
    assert res.status_code == 201
    return res.json()["id"]


@pytest.mark.asyncio
async def test_status_patch_follows_state_machine(client: AsyncClient):
    hdr = await _login(client, "kitchen@mezflow.com", "kitchen123")
    oid = await _fresh_order(client)
    # Old bug: NEW could jump straight to DISPATCHED
    assert (await client.patch(f"/api/v1/orders/{oid}/status", json={"status": "DISPATCHED"}, headers=hdr)).status_code == 400
    for step in ("CONFIRMED", "PREPARING", "READY", "DISPATCHED"):
        res = await client.patch(f"/api/v1/orders/{oid}/status", json={"status": step}, headers=hdr)
        assert res.status_code == 200, res.text
        assert res.json()["status"] == step
    assert (await client.patch(f"/api/v1/orders/{oid}/status", json={"status": "PREPARING"}, headers=hdr)).status_code == 400


@pytest.mark.asyncio
async def test_other_restaurant_cannot_move_order(client: AsyncClient):
    hdr_b = await _login(client, "manager-b@mezflow.com", "manager123")
    oid = await _fresh_order(client)
    res = await client.patch(f"/api/v1/orders/{oid}/status", json={"status": "PREPARING"}, headers=hdr_b)
    assert res.status_code in (403, 404)


@pytest.mark.asyncio
async def test_recall_undoes_only_the_last_bump(client: AsyncClient):
    hdr = await _login(client, "kitchen@mezflow.com", "kitchen123")
    oid = await _fresh_order(client)
    for _ in range(3):  # NEW -> CONFIRMED -> PREPARING -> READY
        assert (await client.patch(f"/api/v1/kds/orders/{oid}/bump", json={}, headers=hdr)).status_code == 200
    first = await client.post(f"/api/v1/kds/orders/{oid}/recall", json={}, headers=hdr)
    assert first.status_code == 200, first.text
    async with TestSessionLocal() as s:
        assert (await s.execute(select(Order.status).where(Order.id == uuid.UUID(oid)))).scalar_one() == OrderStatus.PREPARING
    # A recall cannot itself be recalled
    assert (await client.post(f"/api/v1/kds/orders/{oid}/recall", json={}, headers=hdr)).status_code == 400


# --- Stations --------------------------------------------------------------------

@pytest.mark.asyncio
async def test_old_station_names_are_saved_as_kds_stations(client: AsyncClient):
    hdr = await _login(client, "manager@mezflow.com", "manager123")
    async with TestSessionLocal() as s:
        cat = (await s.execute(select(MenuCategory).where(MenuCategory.restaurant_id == DEMO_RESTAURANT_A_ID))).scalars().first()
    for sent, saved in (("fryer", "fry"), ("drinks", "beverage"), ("Grill", "grill")):
        res = await client.post("/api/v1/menu/items", headers=hdr, json={
            "category_id": str(cat.id), "name": f"Station {sent}", "price": "100.00", "kitchen_station": sent})
        assert res.status_code == 201, res.text
        assert res.json()["kitchen_station"] == saved
    bad = await client.post("/api/v1/menu/items", headers=hdr, json={
        "category_id": str(cat.id), "name": "Bad station", "price": "100.00", "kitchen_station": "pizza_oven"})
    assert bad.status_code == 422


# --- Live feeds ------------------------------------------------------------------

def test_kitchen_feed_requires_staff_login():
    with TestClient(app) as tc:
        with pytest.raises(WebSocketDisconnect):
            with tc.websocket_connect(f"/ws/kds/{DEMO_RESTAURANT_A_ID}") as ws:
                ws.receive_text()
        with pytest.raises(WebSocketDisconnect):
            with tc.websocket_connect(f"/ws/kds/{DEMO_RESTAURANT_A_ID}?token=not-a-token") as ws:
                ws.receive_text()


def test_table_feed_requires_a_diner_of_that_table():
    with TestClient(app) as tc:
        with pytest.raises(WebSocketDisconnect):
            with tc.websocket_connect(f"/ws/sessions/{uuid.uuid4()}?diner_id={uuid.uuid4()}") as ws:
                ws.receive_text()


# --- Module 3: only the table's own diners touch its cart and orders ---------------

@pytest.mark.asyncio
async def test_stranger_cannot_read_or_change_another_tables_cart(client: AsyncClient):
    t1, _ = await _new_table()
    t2, _ = await _new_table()
    dish_id, _ = await _new_dish()
    sid, did = await _join(client, t1, "Owner")
    _, stranger = await _join(client, t2, "Stranger")
    cart = (await _add(client, sid, did, dish_id)).json()
    line = cart["items"][0]["id"]
    s_hdr = {"X-Diner-ID": stranger}
    assert (await client.get(f"/api/v1/sessions/{sid}/cart", headers=s_hdr)).status_code == 403
    assert (await client.patch(f"/api/v1/sessions/{sid}/cart/items/{line}", headers=s_hdr, json={"quantity": 9})).status_code == 403
    assert (await client.delete(f"/api/v1/sessions/{sid}/cart/items/{line}", headers=s_hdr)).status_code == 403
    assert (await client.delete(f"/api/v1/sessions/{sid}/cart", headers=s_hdr)).status_code == 403
    assert (await client.get(f"/api/v1/sessions/{sid}/cart")).status_code == 400  # no diner header
    # A friend at the same table can still edit the shared cart
    _, friend = await _join(client, t1, "Friend")
    ok = await client.patch(f"/api/v1/sessions/{sid}/cart/items/{line}", headers={"X-Diner-ID": friend}, json={"quantity": 2})
    assert ok.status_code == 200 and ok.json()["items"][0]["quantity"] == 2


@pytest.mark.asyncio
async def test_order_details_only_for_its_table_or_its_staff(client: AsyncClient):
    t1, _ = await _new_table()
    t2, _ = await _new_table()
    dish_id, _ = await _new_dish()
    sid, did = await _join(client, t1)
    _, stranger = await _join(client, t2, "Stranger")
    await _add(client, sid, did, dish_id)
    oid = (await _submit(client, sid, did)).json()["id"]
    assert (await client.get(f"/api/v1/orders/{oid}")).status_code == 404
    assert (await client.get(f"/api/v1/orders/{oid}", headers={"X-Diner-ID": stranger})).status_code == 404
    assert (await client.get(f"/api/v1/orders/{oid}", headers={"X-Diner-ID": did})).status_code == 200
    assert (await client.get(f"/api/v1/orders/{oid}", headers=await _login(client, "kitchen@mezflow.com", "kitchen123"))).status_code == 200
    assert (await client.get(f"/api/v1/orders/{oid}", headers=await _login(client, "manager-b@mezflow.com", "manager123"))).status_code == 404
    assert (await client.get(f"/api/v1/sessions/{sid}/orders", headers={"X-Diner-ID": stranger})).status_code == 403
    assert (await client.get(f"/api/v1/sessions/{sid}/orders", headers={"X-Diner-ID": did})).status_code == 200


@pytest.mark.asyncio
async def test_cart_is_frozen_after_the_bill_is_paid(client: AsyncClient):
    token, _ = await _new_table()
    dish_id, _ = await _new_dish()
    sid, did = await _join(client, token)
    await _add(client, sid, did, dish_id)
    oid = (await _submit(client, sid, did)).json()["id"]
    kh = await _login(client, "kitchen@mezflow.com", "kitchen123")
    for _ in range(4):
        await client.patch(f"/api/v1/kds/orders/{oid}/bump", headers=kh, json={})
    mh = await _login(client, "manager@mezflow.com", "manager123")
    assert (await client.post(f"/api/v1/billing/sessions/{sid}/pay", headers=mh, json={"method": "card"})).status_code == 200
    assert (await _add(client, sid, did, dish_id)).status_code == 400
    assert (await client.delete(f"/api/v1/sessions/{sid}/cart", headers={"X-Diner-ID": did})).status_code == 400


# --- Module 5: lifecycle timestamps and cancelling --------------------------------

@pytest.mark.asyncio
async def test_order_shows_each_step_time(client: AsyncClient):
    hdr = await _login(client, "kitchen@mezflow.com", "kitchen123")
    token, _ = await _new_table()
    dish_id, _ = await _new_dish(prep=12)
    sid, did = await _join(client, token)
    await _add(client, sid, did, dish_id)
    oid = (await _submit(client, sid, did)).json()["id"]
    dh = {"X-Diner-ID": did}
    o = (await client.get(f"/api/v1/orders/{oid}", headers=dh)).json()
    assert o["status"] == "NEW" and o["confirmed_at"] is None and o["target_prep_minutes"] == 12
    for expected in ("CONFIRMED", "PREPARING", "READY", "DISPATCHED"):
        assert (await client.patch(f"/api/v1/kds/orders/{oid}/bump", json={}, headers=hdr)).json()["status"] == expected
    o = (await client.get(f"/api/v1/orders/{oid}", headers=dh)).json()
    times = [o["placed_at"], o["confirmed_at"], o["preparing_started_at"], o["ready_at"], o["dispatched_at"]]
    assert all(times) and times == sorted(times)


@pytest.mark.asyncio
async def test_kitchen_cancels_with_reason_and_bill_ignores_it(client: AsyncClient):
    hdr = await _login(client, "kitchen@mezflow.com", "kitchen123")
    token, _ = await _new_table()
    dish_id, _ = await _new_dish(price="700.00")
    sid, did = await _join(client, token)
    await _add(client, sid, did, dish_id)
    oid = (await _submit(client, sid, did)).json()["id"]
    assert (await client.post(f"/api/v1/kds/orders/{oid}/cancel", json={"reason": "x"}, headers=hdr)).status_code == 422
    res = await client.post(f"/api/v1/kds/orders/{oid}/cancel", json={"reason": "Out of chicken today"}, headers=hdr)
    assert res.status_code == 200 and res.json()["status"] == "CANCELLED"
    o = (await client.get(f"/api/v1/orders/{oid}", headers={"X-Diner-ID": did})).json()
    assert o["status"] == "CANCELLED" and o["cancel_reason"] == "Out of chicken today"
    # Gone from the kitchen queue, cannot be bumped, recalled or cancelled again
    active = (await client.get("/api/v1/kds/orders/active", headers=hdr)).json()
    assert all(x["id"] != oid for x in active)
    assert (await client.patch(f"/api/v1/kds/orders/{oid}/bump", json={}, headers=hdr)).status_code == 400
    assert (await client.post(f"/api/v1/kds/orders/{oid}/recall", json={}, headers=hdr)).status_code == 400
    assert (await client.post(f"/api/v1/kds/orders/{oid}/cancel", json={"reason": "again please"}, headers=hdr)).status_code == 400
    bill = (await client.get(f"/api/v1/sessions/{sid}/bill", headers={"X-Diner-ID": did})).json()
    assert bill["lines"] == [] and Decimal(bill["total"]) == 0
    # Another restaurant cannot cancel
    other = await _login(client, "manager-b@mezflow.com", "manager123")
    sid2, did2 = await _join(client, (await _new_table())[0])
    await _add(client, sid2, did2, dish_id)
    oid2 = (await _submit(client, sid2, did2)).json()["id"]
    assert (await client.post(f"/api/v1/kds/orders/{oid2}/cancel", json={"reason": "not mine"}, headers=other)).status_code == 404


@pytest.mark.asyncio
async def test_ready_order_cannot_be_cancelled(client: AsyncClient):
    hdr = await _login(client, "kitchen@mezflow.com", "kitchen123")
    oid = await _fresh_order(client)
    for _ in range(3):
        await client.patch(f"/api/v1/kds/orders/{oid}/bump", json={}, headers=hdr)
    res = await client.post(f"/api/v1/kds/orders/{oid}/cancel", json={"reason": "too late now"}, headers=hdr)
    assert res.status_code == 400

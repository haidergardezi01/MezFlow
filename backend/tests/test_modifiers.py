"""Module 2: manager edits dish choices (spice, size, add-ons); rules hold on the server."""
import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient

from tests.conftest import DEMO_RESTAURANT_A_ID

API = "/api/v1"


async def _mgr(client, email="manager@mezflow.com"):
    res = await client.post(f"{API}/auth/login", json={"username": email, "password": "manager123"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _dish(client, mh):
    menu = (await client.get(f"{API}/restaurants/{DEMO_RESTAURANT_A_ID}/menu")).json()
    res = await client.post(f"{API}/menu/items", headers=mh, json={
        "category_id": menu["categories"][0]["id"], "name": f"Choice Dish {uuid.uuid4().hex[:4]}", "price": "1000.00"})
    return res.json()["id"]


async def _menu_dish(client, dish_id):
    menu = (await client.get(f"{API}/restaurants/{DEMO_RESTAURANT_A_ID}/menu")).json()
    return next(i for c in menu["categories"] for i in c["items"] if i["id"] == dish_id)


@pytest.mark.asyncio
async def test_manager_builds_edits_and_removes_choices(client: AsyncClient):
    mh = await _mgr(client)
    dish = await _dish(client, mh)
    g = await client.post(f"{API}/menu/items/{dish}/modifier-groups", headers=mh,
                          json={"name": "Size", "selection_type": "single", "is_required": True, "max_selections": 3})
    assert g.status_code == 201, g.text
    grp = g.json()
    assert grp["max_selections"] == 1 and grp["min_selections"] == 1  # single + required normalised
    for name, delta in (("Half", "-300"), ("Full", "0"), ("Family", "600")):
        r = await client.post(f"{API}/menu/modifier-groups/{grp['id']}/options", headers=mh, json={"name": name, "price_delta": delta})
        assert r.status_code == 201, r.text
    d = await _menu_dish(client, dish)
    assert [o["name"] for o in d["modifier_groups"][0]["options"]] == ["Half", "Full", "Family"]

    fam = next(o for o in d["modifier_groups"][0]["options"] if o["name"] == "Family")
    up = await client.patch(f"{API}/menu/modifier-options/{fam['id']}", headers=mh, json={"price_delta": "750", "name": "Family pack"})
    assert up.status_code == 200 and Decimal(up.json()["price_delta"]) == Decimal("750")

    rg = await client.patch(f"{API}/menu/modifier-groups/{grp['id']}", headers=mh, json={"name": "Portion"})
    assert rg.status_code == 200 and rg.json()["name"] == "Portion" and len(rg.json()["options"]) == 3

    assert (await client.delete(f"{API}/menu/modifier-options/{fam['id']}", headers=mh)).status_code == 204
    assert len((await _menu_dish(client, dish))["modifier_groups"][0]["options"]) == 2
    assert (await client.delete(f"{API}/menu/modifier-groups/{grp['id']}", headers=mh)).status_code == 204
    assert (await _menu_dish(client, dish))["modifier_groups"] == []


@pytest.mark.asyncio
async def test_choice_rules_are_validated(client: AsyncClient):
    mh = await _mgr(client)
    dish = await _dish(client, mh)
    bad_type = await client.post(f"{API}/menu/items/{dish}/modifier-groups", headers=mh, json={"name": "X", "selection_type": "some"})
    assert bad_type.status_code == 422
    bad_range = await client.post(f"{API}/menu/items/{dish}/modifier-groups", headers=mh,
                                  json={"name": "Add-ons", "selection_type": "multiple", "is_required": True,
                                        "min_selections": 4, "max_selections": 2})
    assert bad_range.status_code == 422
    ok = await client.post(f"{API}/menu/items/{dish}/modifier-groups", headers=mh,
                           json={"name": "Add-ons", "selection_type": "multiple", "max_selections": 3})
    gid = ok.json()["id"]
    assert (await client.post(f"{API}/menu/modifier-groups/{gid}/options", headers=mh, json={"name": ""})).status_code == 422
    assert (await client.patch(f"{API}/menu/modifier-groups/{gid}", headers=mh,
                               json={"is_required": True, "min_selections": 5})).status_code == 422
    # Another restaurant cannot touch these choices
    other = await _mgr(client, "manager-b@mezflow.com")
    assert (await client.patch(f"{API}/menu/modifier-groups/{gid}", headers=other, json={"name": "x"})).status_code == 404
    assert (await client.delete(f"{API}/menu/modifier-groups/{gid}", headers=other)).status_code == 404
    waiter_like = await client.post(f"{API}/auth/login", json={"username": "kitchen@mezflow.com", "password": "kitchen123"})
    kh = {"Authorization": f"Bearer {waiter_like.json()['access_token']}"}
    assert (await client.post(f"{API}/menu/items/{dish}/modifier-groups", headers=kh, json={"name": "Spice"})).status_code == 403


@pytest.mark.asyncio
async def test_new_required_choice_blocks_old_cart_line(client: AsyncClient):
    mh = await _mgr(client)
    dish = await _dish(client, mh)
    tables = (await client.get(f"{API}/tables", headers=mh)).json()
    num = 9500 + uuid.uuid4().int % 300
    t = (await client.post(f"{API}/tables", headers=mh, json={"table_number": num})).json()
    j = (await client.post(f"{API}/sessions/join", json={"qr_code_token": t["qr_code_token"], "display_name": "Zara"})).json()
    dh = {"X-Diner-ID": j["current_diner"]["id"]}
    assert (await client.post(f"{API}/sessions/{j['id']}/cart/items", headers=dh,
                              json={"item_id": dish, "quantity": 1, "selected_modifier_option_ids": []})).status_code == 201
    g = (await client.post(f"{API}/menu/items/{dish}/modifier-groups", headers=mh,
                           json={"name": "Spice level", "is_required": True})).json()
    await client.post(f"{API}/menu/modifier-groups/{g['id']}/options", headers=mh, json={"name": "Mild"})
    res = await client.post(f"{API}/sessions/{j['id']}/submit", headers=dh, json={})
    assert res.status_code == 409 and "Spice level" in res.json()["detail"]

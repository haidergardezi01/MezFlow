"""Module 7: 'Explain this dish' uses only the facts the restaurant shared."""
import uuid

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.services import dish_explainer
from tests.conftest import DEMO_RESTAURANT_A_ID

API = "/api/v1"
RID = DEMO_RESTAURANT_A_ID


async def _mgr(client):
    res = await client.post(f"{API}/auth/login", json={"username": "manager@mezflow.com", "password": "manager123"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def _dish(client, mh, details):
    menu = (await client.get(f"{API}/restaurants/{RID}/menu")).json()
    res = await client.post(f"{API}/menu/items", headers=mh, json={
        "category_id": menu["categories"][0]["id"], "name": f"Karahi {uuid.uuid4().hex[:4]}", "name_ur": "کڑاہی",
        "price": "1500.00", "structured_attributes": details})
    assert res.status_code == 201, res.text
    return res.json()["id"]


@pytest.mark.asyncio
async def test_only_shared_fields_are_used(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(settings, "AI_API_KEY", None)
    mh = await _mgr(client)
    dish = await _dish(client, mh, {
        "ingredients": "chicken, tomato, green chilli", "flavor": "smoky", "texture": "tender",
        "heat_level": "Medium", "portion_size": "serves 2", "shared": ["ingredients", "heat_level", "portion_size"]})
    res = await client.get(f"{API}/restaurants/{RID}/menu/items/{dish}/explain?lang=en")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "restaurant"
    assert set(body["fields"]) == {"ingredients", "heat_level", "portion_size"}
    assert "chicken, tomato, green chilli" in body["text"] and "serves 2" in body["text"] and "medium" in body["text"]
    assert "smoky" not in body["text"] and "tender" not in body["text"]  # not shared

    ur = (await client.get(f"{API}/restaurants/{RID}/menu/items/{dish}/explain?lang=ur")).json()
    assert "کڑاہی" in ur["text"] and "درمیانی" in ur["text"] and "smoky" not in ur["text"]


@pytest.mark.asyncio
async def test_nothing_shared_means_no_explanation(client: AsyncClient):
    mh = await _mgr(client)
    dish = await _dish(client, mh, {"flavor": "sweet", "shared": []})
    res = await client.get(f"{API}/restaurants/{RID}/menu/items/{dish}/explain")
    assert res.status_code == 404 and "not added details" in res.json()["detail"]
    plain = await _dish(client, mh, None)
    assert (await client.get(f"{API}/restaurants/{RID}/menu/items/{plain}/explain")).status_code == 404
    assert (await client.get(f"{API}/restaurants/{RID}/menu/items/{dish}/explain?lang=fr")).status_code == 422


@pytest.mark.asyncio
async def test_details_are_validated(client: AsyncClient):
    mh = await _mgr(client)
    menu = (await client.get(f"{API}/restaurants/{RID}/menu")).json()
    cat = menu["categories"][0]["id"]
    for bad in ({"heat_level": "nuclear"}, {"shared": ["secret_recipe"]}, {"flavor": "x" * 200}, {"ingredients": ["a"] * 31}):
        res = await client.post(f"{API}/menu/items", headers=mh, json={"category_id": cat, "name": "Bad", "price": "1", "structured_attributes": bad})
        assert res.status_code == 422, bad


@pytest.mark.asyncio
async def test_ai_gets_only_shared_facts_and_falls_back(client: AsyncClient, monkeypatch):
    mh = await _mgr(client)
    dish = await _dish(client, mh, {"ingredients": ["mutton", "ginger"], "flavor": "rich", "texture": "secret texture",
                                    "shared": ["ingredients", "flavor"]})
    seen = {}

    def fake_ai(prompt):
        seen["prompt"] = prompt
        return "A rich mutton dish with ginger."

    monkeypatch.setattr(settings, "AI_API_KEY", "test-key")
    monkeypatch.setattr(dish_explainer, "_gemini", fake_ai)
    dish_explainer._cache.clear()
    res = (await client.get(f"{API}/restaurants/{RID}/menu/items/{dish}/explain")).json()
    assert res["source"] == "ai" and res["text"] == "A rich mutton dish with ginger."
    assert "mutton" in seen["prompt"] and "secret texture" not in seen["prompt"] and "ONLY" in seen["prompt"]

    def broken(prompt):
        raise TimeoutError("slow")

    monkeypatch.setattr(dish_explainer, "_gemini", broken)
    dish_explainer._cache.clear()
    fallback = (await client.get(f"{API}/restaurants/{RID}/menu/items/{dish}/explain")).json()
    assert fallback["source"] == "restaurant" and "mutton, ginger" in fallback["text"]


@pytest.mark.asyncio
async def test_unshared_facts_stay_private(client: AsyncClient):
    mh = await _mgr(client)
    dish = await _dish(client, mh, {"flavor": "sweet", "texture": "secret crunchy", "shared": ["flavor"]})

    def attrs(menu):
        return next(i for c in menu["categories"] for i in c["items"] if i["id"] == dish)["structured_attributes"]

    public = attrs((await client.get(f"{API}/restaurants/{RID}/menu")).json())
    assert public["flavor"] == "sweet" and "texture" not in public
    detail = (await client.get(f"{API}/restaurants/{RID}/menu/items/{dish}")).json()["structured_attributes"]
    assert "texture" not in detail
    # The restaurant's own manager still sees everything, so editing never wipes hidden facts
    mine = attrs((await client.get(f"{API}/restaurants/{RID}/menu", headers=mh)).json())
    assert mine["texture"] == "secret crunchy" and mine["shared"] == ["flavor"]
    other = await client.post(f"{API}/auth/login", json={"username": "manager-b@mezflow.com", "password": "manager123"})
    theirs = attrs((await client.get(f"{API}/restaurants/{RID}/menu", headers={"Authorization": f"Bearer {other.json()['access_token']}"})).json())
    assert "texture" not in theirs

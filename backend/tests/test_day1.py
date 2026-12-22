"""Automated tests verifying Day 1 Foundation requirements."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.seed import seed_database
from app.models.catalog import Dish, Restaurant


def test_health_endpoint(client) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database_connected"] is True
    assert data["restaurants_count"] == 120
    assert data["dishes_count"] == 3000


def test_swagger_docs_available(client) -> None:
    resp = client.get("/docs")
    assert resp.status_code == 200
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/api/health" in paths
    assert "/api/restaurants" in paths
    assert "/api/restaurants/{restaurant_id}" in paths
    assert "/api/restaurants/{restaurant_id}/menu" in paths


def test_seed_is_idempotent(db_session: Session) -> None:
    # Second seed run must insert zero new rows and keep exact counts
    result = seed_database(db_session)
    assert result["restaurants_inserted"] == 0
    assert result["dishes_inserted"] == 0
    assert result["restaurants_total"] == 120
    assert result["dishes_total"] == 3000
    assert db_session.scalar(select(func.count(Restaurant.id))) == 120
    assert db_session.scalar(select(func.count(Dish.id))) == 3000


def test_preserves_original_ids_and_paise_prices(client) -> None:
    r_resp = client.get("/api/restaurants/R001")
    assert r_resp.status_code == 200
    rest = r_resp.json()
    assert rest["id"] == "R001"
    assert rest["name"] == "Chaat Hub 1"
    assert rest["city"] == "Bengaluru"
    assert rest["dish_count"] == 25

    m_resp = client.get("/api/restaurants/R001/menu")
    assert m_resp.status_code == 200
    menu = m_resp.json()
    assert menu["total"] == 25
    d1 = next(d for d in menu["items"] if d["id"] == "D0001")
    assert d1["name"] == "Mysore Masala Dosa"
    assert d1["price_paise"] == 34300
    assert d1["price_rupees"] == 343.0


def test_restaurant_filter_by_city_and_pagination(client) -> None:
    resp = client.get("/api/restaurants", params={"city": "Bengaluru", "page": 1, "page_size": 7})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 20
    assert data["total_pages"] == 3
    assert len(data["items"]) == 7
    assert all(r["city"] == "Bengaluru" for r in data["items"])


def test_restaurant_filter_open_only(client) -> None:
    resp = client.get("/api/restaurants", params={"is_open": True, "page_size": 100})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 111
    assert all(r["is_open"] is True for r in data["items"])


def test_restaurant_filter_by_cuisine_and_rating(client) -> None:
    resp = client.get("/api/restaurants", params={"cuisine": "South Indian", "min_rating": 4.5})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] > 0
    assert all(r["cuisine"] == "South Indian" and r["rating"] >= 4.5 for r in data["items"])


def test_menu_filter_veg_price_spice_and_allergens(client) -> None:
    resp = client.get(
        "/api/restaurants/R001/menu",
        params={
            "veg_only": True,
            "max_price": 300,
            "min_spice": 1,
            "max_spice": 2,
            "exclude_allergens": "peanut,gluten",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] > 0
    for dish in data["items"]:
        assert dish["veg_type"] == "veg"
        assert dish["price_paise"] <= 30000
        assert 1 <= dish["spice_level"] <= 2
        assert "peanut" not in (dish["allergens"] or [])
        assert "gluten" not in (dish["allergens"] or [])


def test_spice_level_zero_supported(client) -> None:
    # Dataset contains 430 dishes with spice_level == 0 (e.g., D0013 at R001)
    resp = client.get("/api/restaurants/R001/menu", params={"min_spice": 0, "max_spice": 0})
    assert resp.status_code == 200
    data = resp.json()
    assert any(d["id"] == "D0013" for d in data["items"])
    assert all(d["spice_level"] == 0 for d in data["items"])


def test_restaurant_not_found_returns_404_envelope(client) -> None:
    resp = client.get("/api/restaurants/R999")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "RESTAURANT_NOT_FOUND"


def test_no_matching_restaurants_returns_friendly_message(client) -> None:
    resp = client.get("/api/restaurants", params={"city": "Atlantis"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 0
    assert data["items"] == []
    assert data["message"] == "No restaurants matched your filters."

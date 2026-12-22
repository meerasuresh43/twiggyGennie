"""Automated tests verifying Day 2 Commerce Backend, safety rules, and user isolation."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, sha256_hex
from app.models.catalog import Dish
from app.models.order import Order, OrderPreview
from app.models.user import User, UserProfile
from app.services.safety_service import is_dish_allowed
from app.utils.time import utc_now


def _signup_and_headers(
    client,
    email: str,
    *,
    password: str = "StrongPass!123",
    full_name: str = "Test User",
    city: str = "Bengaluru",
    diet: str = "veg",
    allergens: list[str] | None = None,
    max_budget_rupees: float | None = 500.0,
    delivery_address: str = "100 Indiranagar, Bengaluru",
) -> tuple[dict, dict[str, str]]:
    resp = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "city": city,
            "diet": diet,
            "allergens": allergens or [],
            "max_budget_rupees": max_budget_rupees,
            "delivery_address": delivery_address,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return data, headers


def test_signup_login_password_hash_and_duplicate_email(client, db_session: Session) -> None:
    email = "arjun.day2@example.com"
    data, headers = _signup_and_headers(client, email, full_name="Arjun Kumar", diet="veg", allergens=["peanut"])
    assert data["profile"]["email"] == email
    assert "hashed_password" not in data["profile"]

    # Password must never be stored in plaintext
    user = db_session.scalar(select(User).where(User.email == email))
    assert user is not None
    assert user.hashed_password != "StrongPass!123"
    assert user.hashed_password.startswith("$argon2")

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "AnotherPassword!1", "full_name": "Arjun Dup"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"

    # Login with correct credentials succeeds
    ok = client.post("/api/auth/login", json={"email": email, "password": "StrongPass!123"})
    assert ok.status_code == 200
    assert ok.json()["access_token"]

    # Login with wrong password fails with 401
    bad = client.post("/api/auth/login", json={"email": email, "password": "WrongPassword"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Profile GET & PUT work
    prof = client.get("/api/profile", headers=headers)
    assert prof.status_code == 200
    assert prof.json()["allergens"] == ["peanut"]

    upd = client.put(
        "/api/profile",
        headers=headers,
        json={"allergens": ["Peanut", "Dairy"], "max_budget_rupees": 350},
    )
    assert upd.status_code == 200
    assert upd.json()["allergens"] == ["dairy", "peanut"]
    assert upd.json()["max_budget_rupees"] == 350.0


def test_invalid_and_expired_jwt_rejected(client) -> None:
    assert client.get("/api/profile").status_code == 401
    assert (
        client.get("/api/profile", headers={"Authorization": "Bearer not-a-real-token"}).status_code
        == 401
    )
    expired = create_access_token(user_id=1, email="expired@example.com", expires_minutes=-5)
    resp = client.get("/api/profile", headers={"Authorization": f"Bearer {expired}"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "TOKEN_EXPIRED"


def test_missing_allergen_metadata_fails_closed() -> None:
    profile = UserProfile(user_id=1, city="Bengaluru", diet="veg", allergens=["peanut"])
    dish = Dish(
        id="D9999",
        restaurant_id="R001",
        name="Mystery Dish",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=None,
        price_paise=15000,
        prep_minutes=10,
        rating=4.0,
        is_available=True,
    )
    result = is_dish_allowed(profile, dish)
    assert result.allowed is False
    assert result.code == "ALLERGEN_INFO_MISSING"


def test_diet_allergen_and_closed_restaurant_enforced_in_cart(client, db_session: Session) -> None:
    _, veg_headers = _signup_and_headers(
        client, "safety.veg@example.com", diet="veg", allergens=["peanut"]
    )
    # D0002 is Chettinad Chicken (nonveg) -> blocked
    r_nonveg = client.post("/api/cart/items", headers=veg_headers, json={"dish_id": "D0002", "quantity": 1})
    assert r_nonveg.status_code == 422
    assert r_nonveg.json()["error"]["code"] == "DIET_VIOLATION_VEG"

    # D0010 is Lemon Rice (Regular) with allergen ['peanut'] -> blocked
    r_peanut = client.post("/api/cart/items", headers=veg_headers, json={"dish_id": "D0010", "quantity": 1})
    assert r_peanut.status_code == 422
    assert r_peanut.json()["error"]["code"] == "ALLERGEN_VIOLATION"

    # Closed restaurant R013 dish must be blocked
    closed_dish = db_session.scalar(
        select(Dish).where((Dish.restaurant_id == "R013") & (Dish.veg_type == "veg"))
    )
    assert closed_dish is not None
    r_closed = client.post(
        "/api/cart/items",
        headers=veg_headers,
        json={"dish_id": closed_dish.id, "quantity": 1},
    )
    assert r_closed.status_code == 409
    assert r_closed.json()["error"]["code"] == "RESTAURANT_CLOSED"

    # Jain user cannot add D0001 (Mysore Masala Dosa: veg=True, jain_friendly=False)
    _, jain_headers = _signup_and_headers(client, "safety.jain@example.com", diet="jain")
    r_jain = client.post("/api/cart/items", headers=jain_headers, json={"dish_id": "D0001", "quantity": 1})
    assert r_jain.status_code == 422
    assert r_jain.json()["error"]["code"] == "DIET_VIOLATION_JAIN"


def test_cart_crud_and_server_side_pricing(client) -> None:
    _, headers = _signup_and_headers(
        client, "cart.user@example.com", diet="veg", allergens=["peanut"], max_budget_rupees=350
    )
    # Add safe dish D0005 (Idli Sambar, veg, no allergens, ₹286 = 28600 paise)
    add1 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0005", "quantity": 1})
    assert add1.status_code == 200
    cart = add1.json()
    assert cart["subtotal_paise"] == 28600
    assert cart["delivery_fee_paise"] == 2900  # below ₹499 threshold
    assert cart["gst_paise"] == 1430  # 5% of 28600
    assert cart["total_paise"] == 32930
    assert cart["budget_warning"] is None
    assert cart["estimated_eta_minutes"] is not None

    # Update quantity to 2 -> subtotal 57200 >= 49900 -> FREE delivery!
    item_id = cart["items"][0]["item_id"]
    upd = client.put(f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 2})
    assert upd.status_code == 200
    cart2 = upd.json()
    assert cart2["subtotal_paise"] == 57200
    assert cart2["delivery_fee_paise"] == 0
    assert cart2["free_delivery_applied"] is True
    assert cart2["gst_paise"] == 2860
    assert cart2["total_paise"] == 60060
    assert cart2["budget_warning"] is not None  # > ₹350 budget

    # Remove item
    rem = client.delete(f"/api/cart/items/{item_id}", headers=headers)
    assert rem.status_code == 200
    assert rem.json()["item_count"] == 0
    assert rem.json()["total_paise"] == 0


def test_order_preview_confirmation_security_and_lifecycle(client, db_session: Session) -> None:
    _, headers = _signup_and_headers(
        client, "order.flow@example.com", diet="veg", allergens=["peanut"], max_budget_rupees=1000
    )
    # Add D0005 (₹286)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0005", "quantity": 1})

    # Preview does NOT create an order
    orders_before = client.get("/api/orders", headers=headers).json()["total"]
    prev1 = client.post("/api/orders/preview", headers=headers, json={})
    assert prev1.status_code == 200
    p1 = prev1.json()
    assert client.get("/api/orders", headers=headers).json()["total"] == orders_before
    conf1 = p1["confirmation_id"]

    # Modifying cart invalidates confirmation ID
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0006", "quantity": 1})
    bad_place = client.post("/api/orders", headers=headers, json={"confirmation_id": conf1})
    assert bad_place.status_code == 409
    assert bad_place.json()["error"]["code"] == "CONFIRMATION_INVALIDATED"

    # Expired confirmation rejected
    prev2 = client.post("/api/orders/preview", headers=headers, json={}).json()
    conf2 = prev2["confirmation_id"]
    p2_row = db_session.scalar(
        select(OrderPreview).where(OrderPreview.confirmation_code_hash == sha256_hex(conf2))
    )
    assert p2_row is not None
    p2_row.expires_at = utc_now() - timedelta(minutes=1)
    db_session.commit()
    exp_resp = client.post("/api/orders", headers=headers, json={"confirmation_id": conf2})
    assert exp_resp.status_code == 409
    assert exp_resp.json()["error"]["code"] == "CONFIRMATION_EXPIRED"

    # Valid confirmation places order and clears cart; idempotency prevents duplicates
    prev3 = client.post("/api/orders/preview", headers=headers, json={}).json()
    conf3 = prev3["confirmation_id"]
    placed = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": conf3, "idempotency_key": "idem-key-12345"},
    )
    assert placed.status_code == 201
    order = placed.json()
    assert order["status"] == "PLACED"
    assert len(order["status_history"]) == 1
    assert client.get("/api/cart", headers=headers).json()["item_count"] == 0

    # Retry with same idempotency key returns same order without creating duplicate
    dup_idem = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": conf3, "idempotency_key": "idem-key-12345"},
    )
    assert dup_idem.status_code == 201
    assert dup_idem.json()["id"] == order["id"]
    assert dup_idem.json()["duplicate_prevented"] is True

    # Reusing same confirmation ID without idempotency key is rejected
    reuse = client.post("/api/orders", headers=headers, json={"confirmation_id": conf3})
    assert reuse.status_code == 409
    assert reuse.json()["error"]["code"] == "CONFIRMATION_ALREADY_USED"

    # Track & advance status: PLACED -> ACCEPTED -> PREPARING
    oid = order["id"]
    s1 = client.post(f"/api/orders/{oid}/advance-status", headers=headers)
    assert s1.status_code == 200 and s1.json()["status"] == "ACCEPTED"
    s2 = client.post(f"/api/orders/{oid}/advance-status", headers=headers)
    assert s2.status_code == 200 and s2.json()["status"] == "PREPARING"

    # Cancellation blocked in PREPARING state
    bad_cancel = client.post(f"/api/orders/{oid}/cancel", headers=headers, json={"reason": "Too late"})
    assert bad_cancel.status_code == 409
    assert bad_cancel.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"


def test_order_cancel_when_placed_and_high_value_confirm(client) -> None:
    _, headers = _signup_and_headers(
        client, "hv.cancel@example.com", diet="veg", allergens=[], max_budget_rupees=5000
    )
    # 8 x D0005 (₹286 * 8 = ₹2,288 > ₹2,000 threshold!)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0005", "quantity": 8})
    prev = client.post("/api/orders/preview", headers=headers, json={}).json()
    assert prev["requires_high_value_confirm"] is True

    # First attempt WITHOUT high_value_confirmed=true must be blocked
    blocked = client.post("/api/orders", headers=headers, json={"confirmation_id": prev["confirmation_id"]})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # With explicit high_value_confirmed=true it succeeds
    placed = client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": prev["confirmation_id"], "high_value_confirmed": True},
    )
    assert placed.status_code == 201
    oid = placed.json()["id"]

    # Cancel while still PLACED succeeds
    cancelled = client.post(
        f"/api/orders/{oid}/cancel", headers=headers, json={"reason": "Ordered by mistake"}
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled.json()["cancellation_reason"] == "Ordered by mistake"
    assert cancelled.json()["status_history"][-1]["status"] == "CANCELLED"


def test_cross_user_cart_order_and_confirmation_isolation(client) -> None:
    _, user_a = _signup_and_headers(client, "alice.iso@example.com", diet="veg")
    _, user_b = _signup_and_headers(client, "bob.iso@example.com", diet="veg")

    # Alice adds D0005 and previews + places order
    cart_a = client.post("/api/cart/items", headers=user_a, json={"dish_id": "D0005", "quantity": 1}).json()
    alice_item_id = cart_a["items"][0]["item_id"]

    # Bob cannot modify/delete Alice's cart item
    assert client.put(f"/api/cart/items/{alice_item_id}", headers=user_b, json={"quantity": 3}).status_code == 404
    assert client.delete(f"/api/cart/items/{alice_item_id}", headers=user_b).status_code == 404

    prev_a = client.post("/api/orders/preview", headers=user_a, json={}).json()
    # Bob cannot consume Alice's confirmation ID
    client.post("/api/cart/items", headers=user_b, json={"dish_id": "D0005", "quantity": 1})
    assert client.post("/api/orders", headers=user_b, json={"confirmation_id": prev_a["confirmation_id"]}).status_code == 404

    # Alice places order
    order_a = client.post("/api/orders", headers=user_a, json={"confirmation_id": prev_a["confirmation_id"]}).json()
    # Bob cannot view or cancel Alice's order
    assert client.get(f"/api/orders/{order_a['id']}", headers=user_b).status_code == 404
    assert client.post(f"/api/orders/{order_a['id']}/cancel", headers=user_b, json={}).status_code == 404

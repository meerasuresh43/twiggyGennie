"""Shopping cart business logic with strict backend safety and pricing checks."""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.core.security import sha256_hex
from app.models.cart import Cart, CartItem
from app.models.catalog import Dish, Restaurant
from app.models.user import User, UserProfile
from app.schemas.cart import CartItemAddRequest, CartItemOut, CartOut
from app.services.auth_service import get_or_create_profile, invalidate_user_previews
from app.services.pricing_service import calculate_price_breakdown
from app.services.safety_service import assert_dish_allowed, is_dish_allowed
from app.utils.geo import calculate_eta_minutes
from app.utils.money import paise_to_inr_str, paise_to_rupees_float


def get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None:
        cart = Cart(user_id=user.id, restaurant_id=None)
        db.add(cart)
        db.flush()
    return cart


def compute_cart_hash(cart: Cart) -> str:
    """Canonical SHA-256 hash of exact cart restaurant, dish IDs, quantities, and prices."""
    items_payload = sorted(
        [
            {
                "dish_id": item.dish_id,
                "quantity": item.quantity,
                "unit_price_paise": item.dish.price_paise,
            }
            for item in cart.items
        ],
        key=lambda row: row["dish_id"],
    )
    canonical = {"restaurant_id": cart.restaurant_id, "items": items_payload}
    return sha256_hex(json.dumps(canonical, sort_keys=True))


def build_cart_response(db: Session, user: User, cart: Cart | None = None) -> CartOut:
    """Compute authoritative cart view including safety re-check, pricing, and ETA."""
    settings = get_settings()
    profile: UserProfile = get_or_create_profile(db, user)
    active_cart = cart or db.scalar(select(Cart).where(Cart.user_id == user.id))

    if active_cart is None or not active_cart.items:
        empty_price = calculate_price_breakdown(0)
        return CartOut(
            restaurant_id=None,
            restaurant_name=None,
            restaurant_is_open=None,
            items=[],
            item_count=0,
            subtotal_paise=0,
            subtotal_rupees=0.0,
            delivery_fee_paise=0,
            delivery_fee_rupees=0.0,
            gst_percent=empty_price.gst_percent,
            gst_paise=0,
            gst_rupees=0.0,
            total_paise=0,
            total_rupees=0.0,
            free_delivery_applied=False,
            estimated_eta_minutes=None,
            requires_high_value_confirm=False,
            high_value_threshold_rupees=paise_to_rupees_float(empty_price.high_value_threshold_paise),
            budget_warning=None,
            validation_warnings=[],
        )

    restaurant = db.get(Restaurant, active_cart.restaurant_id) if active_cart.restaurant_id else None
    item_outputs: list[CartItemOut] = []
    validation_warnings: list[str] = []
    subtotal_paise = 0
    max_prep = 0
    total_qty = 0

    if restaurant is not None and not restaurant.is_open:
        validation_warnings.append(
            f"Restaurant '{restaurant.name}' is currently closed. Checkout is blocked until it reopens."
        )

    for item in active_cart.items:
        dish = item.dish
        safety = is_dish_allowed(profile, dish, restaurant=restaurant)
        line_total = dish.price_paise * item.quantity
        subtotal_paise += line_total
        total_qty += item.quantity
        if dish.prep_minutes > max_prep:
            max_prep = dish.prep_minutes
        if not safety.allowed and safety.reason:
            validation_warnings.append(safety.reason)

        item_outputs.append(
            CartItemOut(
                item_id=item.id,
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=dish.allergens,
                quantity=item.quantity,
                unit_price_paise=dish.price_paise,
                unit_price_rupees=paise_to_rupees_float(dish.price_paise),
                line_total_paise=line_total,
                line_total_rupees=paise_to_rupees_float(line_total),
                prep_minutes=dish.prep_minutes,
                is_available=dish.is_available,
                is_safe=safety.allowed,
                safety_warning=None if safety.allowed else safety.reason,
            )
        )

    pricing = calculate_price_breakdown(subtotal_paise)
    eta_minutes = None
    if restaurant is not None and max_prep > 0:
        eta_minutes = calculate_eta_minutes(
            max_prep,
            restaurant.lat,
            restaurant.lng,
            profile.lat,
            profile.lng,
            city=profile.city or restaurant.city,
            speed_kmh=settings.delivery_speed_kmh,
            pickup_buffer_minutes=settings.pickup_buffer_minutes,
        )

    budget_warning = None
    if profile.max_budget_paise is not None and pricing.total_paise > profile.max_budget_paise:
        budget_warning = (
            f"Cart total {paise_to_inr_str(pricing.total_paise)} exceeds your saved budget of "
            f"{paise_to_inr_str(profile.max_budget_paise)}."
        )

    return CartOut(
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        restaurant_is_open=restaurant.is_open if restaurant else None,
        items=item_outputs,
        item_count=total_qty,
        subtotal_paise=pricing.subtotal_paise,
        subtotal_rupees=paise_to_rupees_float(pricing.subtotal_paise),
        delivery_fee_paise=pricing.delivery_fee_paise,
        delivery_fee_rupees=paise_to_rupees_float(pricing.delivery_fee_paise),
        gst_percent=pricing.gst_percent,
        gst_paise=pricing.gst_paise,
        gst_rupees=paise_to_rupees_float(pricing.gst_paise),
        total_paise=pricing.total_paise,
        total_rupees=paise_to_rupees_float(pricing.total_paise),
        free_delivery_applied=pricing.free_delivery_applied,
        estimated_eta_minutes=eta_minutes,
        requires_high_value_confirm=pricing.requires_high_value_confirm,
        high_value_threshold_rupees=paise_to_rupees_float(pricing.high_value_threshold_paise),
        budget_warning=budget_warning,
        validation_warnings=validation_warnings,
    )


def add_or_update_cart_item(
    db: Session, user: User, payload: CartItemAddRequest
) -> CartOut:
    """Add/set/remove a dish in the user's cart with full backend safety checks."""
    dish_id = payload.dish_id.strip().upper()
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise NotFoundError(f"Dish '{payload.dish_id}' was not found.", error_code="DISH_NOT_FOUND")

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise NotFoundError("Restaurant for this dish was not found.", error_code="RESTAURANT_NOT_FOUND")

    cart = get_or_create_cart(db, user)
    existing_item = next((i for i in cart.items if i.dish_id == dish.id), None)

    # Removal shortcut via mode="set" and quantity=0
    if payload.mode == "set" and payload.quantity == 0:
        if existing_item is not None:
            db.delete(existing_item)
            db.flush()
            db.refresh(cart)
            if not cart.items:
                cart.restaurant_id = None
            invalidate_user_previews(db, user.id)
            db.commit()
            db.refresh(cart)
        return build_cart_response(db, user, cart)

    if payload.mode == "add" and payload.quantity <= 0:
        raise BadRequestError(
            "Quantity must be at least 1 when adding to cart. Use mode='set' with quantity=0 to remove.",
            error_code="INVALID_QUANTITY",
        )

    # Mandatory backend safety check BEFORE touching cart
    profile = get_or_create_profile(db, user)
    assert_dish_allowed(profile, dish, restaurant=restaurant)

    # Enforce single-restaurant cart rule
    if cart.restaurant_id is not None and cart.restaurant_id != restaurant.id and cart.items:
        if not payload.replace_cart:
            raise ConflictError(
                "Your cart already contains items from another restaurant. "
                "Clear your cart or set replace_cart=true to switch restaurants.",
                error_code="DIFFERENT_RESTAURANT_IN_CART",
            )
        for old_item in list(cart.items):
            db.delete(old_item)
        db.flush()
        cart.restaurant_id = restaurant.id
        existing_item = None

    cart.restaurant_id = restaurant.id

    if existing_item is not None:
        new_qty = existing_item.quantity + payload.quantity if payload.mode == "add" else payload.quantity
        if new_qty > 50:
            raise BadRequestError("Maximum quantity per dish is 50.", error_code="MAX_QUANTITY_EXCEEDED")
        existing_item.quantity = new_qty
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=payload.quantity))

    invalidate_user_previews(db, user.id)
    db.commit()
    db.refresh(cart)
    return build_cart_response(db, user, cart)


def update_cart_item_quantity(
    db: Session, user: User, item_id: int, quantity: int
) -> CartOut:
    """Update a specific cart line item owned by `user` (0 removes the item)."""
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None:
        raise NotFoundError("Cart item not found.", error_code="CART_ITEM_NOT_FOUND")

    item = db.scalar(
        select(CartItem).where((CartItem.id == item_id) & (CartItem.cart_id == cart.id))
    )
    if item is None:
        raise NotFoundError("Cart item not found.", error_code="CART_ITEM_NOT_FOUND")

    if quantity == 0:
        db.delete(item)
        db.flush()
        db.refresh(cart)
        if not cart.items:
            cart.restaurant_id = None
    else:
        restaurant = db.get(Restaurant, item.dish.restaurant_id)
        profile = get_or_create_profile(db, user)
        assert_dish_allowed(profile, item.dish, restaurant=restaurant)
        item.quantity = quantity

    invalidate_user_previews(db, user.id)
    db.commit()
    db.refresh(cart)
    return build_cart_response(db, user, cart)


def remove_cart_item(db: Session, user: User, item_id: int) -> CartOut:
    """Delete a single item belonging to the authenticated user's cart."""
    return update_cart_item_quantity(db, user, item_id, 0)


def clear_cart(db: Session, user: User) -> CartOut:
    """Remove all items from the authenticated user's cart."""
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is not None:
        for item in list(cart.items):
            db.delete(item)
        cart.restaurant_id = None
        invalidate_user_previews(db, user.id)
        db.commit()
        db.refresh(cart)
    return build_cart_response(db, user, cart)

"""Order preview, confirmation-gated placement, tracking, lifecycle, and cancellation."""

from __future__ import annotations

import math
import uuid
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import (
    BadRequestError,
    ConfirmationRequiredError,
    ConflictError,
    NotFoundError,
)
from app.core.security import generate_confirmation_token, sha256_hex
from app.models.cart import Cart
from app.models.catalog import Restaurant
from app.models.order import Order, OrderItem, OrderPreview, OrderStatusHistory
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.order import (
    OrderItemOut,
    OrderOut,
    OrderPreviewItemOut,
    OrderPreviewOut,
    OrderStatusHistoryOut,
    PlaceOrderRequest,
)
from app.services.auth_service import get_or_create_profile, invalidate_user_previews
from app.services.cart_service import compute_cart_hash
from app.services.pricing_service import calculate_price_breakdown
from app.services.safety_service import assert_dish_allowed, constraints_hash_for_profile
from app.utils.geo import calculate_eta_minutes
from app.utils.money import paise_to_inr_str, paise_to_rupees_float
from app.utils.time import ensure_utc, utc_now

CANCELLABLE_STATUSES = frozenset({"PLACED", "ACCEPTED"})
STATUS_PROGRESSION = ("PLACED", "ACCEPTED", "PREPARING", "PICKED_UP", "DELIVERED")


def _serialize_order(db: Session, order: Order, *, duplicate_prevented: bool = False) -> OrderOut:
    restaurant = db.get(Restaurant, order.restaurant_id)
    now = utc_now()
    est_deliv = ensure_utc(order.estimated_delivery_at)

    remaining: int | None = None
    if order.status not in ("DELIVERED", "CANCELLED"):
        delta_seconds = (est_deliv - now).total_seconds()
        remaining = max(0, int(math.ceil(delta_seconds / 60.0)))

    return OrderOut(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant.name if restaurant else order.restaurant_id,
        status=order.status,
        delivery_address=order.delivery_address,
        items=[
            OrderItemOut(
                dish_id=item.dish_id,
                dish_name=item.dish_name_snapshot,
                quantity=item.quantity,
                unit_price_paise=item.unit_price_paise,
                unit_price_rupees=paise_to_rupees_float(item.unit_price_paise),
                line_total_paise=item.line_total_paise,
                line_total_rupees=paise_to_rupees_float(item.line_total_paise),
            )
            for item in order.items
        ],
        subtotal_paise=order.subtotal_paise,
        subtotal_rupees=paise_to_rupees_float(order.subtotal_paise),
        delivery_fee_paise=order.delivery_fee_paise,
        delivery_fee_rupees=paise_to_rupees_float(order.delivery_fee_paise),
        gst_paise=order.gst_paise,
        gst_rupees=paise_to_rupees_float(order.gst_paise),
        total_paise=order.total_paise,
        total_rupees=paise_to_rupees_float(order.total_paise),
        eta_minutes=order.eta_minutes,
        remaining_eta_minutes=remaining,
        estimated_delivery_at_utc=est_deliv.isoformat(),
        cancellation_reason=order.cancellation_reason,
        cancelled_at_utc=ensure_utc(order.cancelled_at).isoformat() if order.cancelled_at else None,
        created_at_utc=ensure_utc(order.created_at).isoformat(),
        status_history=[
            OrderStatusHistoryOut(
                status=h.status,
                note=h.note,
                changed_at_utc=ensure_utc(h.changed_at).isoformat(),
            )
            for h in order.status_history
        ],
        duplicate_prevented=duplicate_prevented,
    )


def create_order_preview(
    db: Session, user: User, *, delivery_address_override: str | None = None
) -> OrderPreviewOut:
    """Validate cart and create a single-use expiring confirmation preview."""
    settings = get_settings()
    profile = get_or_create_profile(db, user)
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))

    if cart is None or not cart.items or not cart.restaurant_id:
        raise BadRequestError("Your cart is empty. Add dishes before previewing an order.", error_code="EMPTY_CART")

    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise NotFoundError("Restaurant not found.", error_code="RESTAURANT_NOT_FOUND")

    delivery_address = (
        delivery_address_override.strip()
        if delivery_address_override is not None and delivery_address_override.strip()
        else (profile.delivery_address or f"{profile.city}, India").strip()
    )

    # Revalidate every item against latest restaurant/dish/safety state
    subtotal_paise = 0
    max_prep = 0
    snapshot: list[dict] = []
    preview_items: list[OrderPreviewItemOut] = []

    for item in cart.items:
        assert_dish_allowed(profile, item.dish, restaurant=restaurant)
        line_total = item.dish.price_paise * item.quantity
        subtotal_paise += line_total
        max_prep = max(max_prep, item.dish.prep_minutes)
        snapshot.append(
            {
                "dish_id": item.dish_id,
                "dish_name": item.dish.name,
                "quantity": item.quantity,
                "unit_price_paise": item.dish.price_paise,
                "line_total_paise": line_total,
            }
        )
        preview_items.append(
            OrderPreviewItemOut(
                dish_id=item.dish_id,
                dish_name=item.dish.name,
                quantity=item.quantity,
                unit_price_paise=item.dish.price_paise,
                unit_price_rupees=paise_to_rupees_float(item.dish.price_paise),
                line_total_paise=line_total,
                line_total_rupees=paise_to_rupees_float(line_total),
            )
        )

    pricing = calculate_price_breakdown(subtotal_paise)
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
            f"Order total {paise_to_inr_str(pricing.total_paise)} exceeds your saved budget of "
            f"{paise_to_inr_str(profile.max_budget_paise)}."
        )

    # Invalidate older unused previews before issuing a new one
    invalidate_user_previews(db, user.id)

    raw_confirmation_id = generate_confirmation_token()
    preview_id = f"prv_{uuid.uuid4().hex[:16]}"
    now = utc_now()
    expires_at = now + timedelta(minutes=settings.order_confirmation_expire_minutes)

    preview = OrderPreview(
        id=preview_id,
        confirmation_code_hash=sha256_hex(raw_confirmation_id),
        user_id=user.id,
        restaurant_id=restaurant.id,
        cart_snapshot=snapshot,
        cart_hash=compute_cart_hash(cart),
        constraints_hash=constraints_hash_for_profile(profile, delivery_address),
        subtotal_paise=pricing.subtotal_paise,
        delivery_fee_paise=pricing.delivery_fee_paise,
        gst_paise=pricing.gst_paise,
        total_paise=pricing.total_paise,
        eta_minutes=eta_minutes,
        delivery_address=delivery_address,
        requires_high_value_confirm=pricing.requires_high_value_confirm,
        expires_at=expires_at,
    )
    db.add(preview)
    db.commit()

    msg = "Preview ready. Confirm with place_order using this confirmation_id before it expires."
    if pricing.requires_high_value_confirm:
        msg += (
            f" High-value order (above {paise_to_inr_str(pricing.high_value_threshold_paise)}): "
            "explicit high_value_confirmed=true is also required."
        )

    return OrderPreviewOut(
        preview_id=preview_id,
        confirmation_id=raw_confirmation_id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        delivery_address=delivery_address,
        items=preview_items,
        subtotal_paise=pricing.subtotal_paise,
        subtotal_rupees=paise_to_rupees_float(pricing.subtotal_paise),
        delivery_fee_paise=pricing.delivery_fee_paise,
        delivery_fee_rupees=paise_to_rupees_float(pricing.delivery_fee_paise),
        gst_percent=pricing.gst_percent,
        gst_paise=pricing.gst_paise,
        gst_rupees=paise_to_rupees_float(pricing.gst_paise),
        total_paise=pricing.total_paise,
        total_rupees=paise_to_rupees_float(pricing.total_paise),
        estimated_eta_minutes=eta_minutes,
        requires_high_value_confirm=pricing.requires_high_value_confirm,
        high_value_threshold_rupees=paise_to_rupees_float(pricing.high_value_threshold_paise),
        budget_warning=budget_warning,
        expires_at_utc=expires_at.isoformat(),
        message=msg,
    )


def place_order(db: Session, user: User, payload: PlaceOrderRequest) -> OrderOut:
    """Place an order atomically ONLY with a valid, unexpired, unused confirmation ID."""
    # Idempotency shortcut: return already-created order for duplicate client retry
    if payload.idempotency_key:
        existing = db.scalar(
            select(Order).where(
                (Order.user_id == user.id) & (Order.idempotency_key == payload.idempotency_key)
            )
        )
        if existing is not None:
            return _serialize_order(db, existing, duplicate_prevented=True)

    token_hash = sha256_hex(payload.confirmation_id.strip())
    preview = db.scalar(
        select(OrderPreview).where(OrderPreview.confirmation_code_hash == token_hash)
    )
    if preview is None or preview.user_id != user.id:
        raise NotFoundError(
            "Invalid or unrecognized order confirmation ID.",
            error_code="INVALID_CONFIRMATION",
        )

    if preview.used_at is not None:
        # If the order was already placed using this confirmation, block reuse cleanly
        raise ConflictError(
            "This confirmation ID has already been used.",
            error_code="CONFIRMATION_ALREADY_USED",
        )

    if preview.invalidated_at is not None:
        raise ConflictError(
            "This confirmation ID was invalidated because your cart or profile changed. "
            "Please generate a fresh order preview.",
            error_code="CONFIRMATION_INVALIDATED",
        )

    now = utc_now()
    if ensure_utc(preview.expires_at) <= now:
        raise ConflictError(
            "This confirmation ID has expired. Please generate a fresh order preview.",
            error_code="CONFIRMATION_EXPIRED",
        )

    # Verify cart still matches the exact previewed cart
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None or not cart.items or cart.restaurant_id != preview.restaurant_id:
        raise ConflictError(
            "Your cart changed after previewing the order. Please generate a fresh preview.",
            error_code="CART_MODIFIED_AFTER_PREVIEW",
        )

    if compute_cart_hash(cart) != preview.cart_hash:
        raise ConflictError(
            "Your cart contents changed after previewing the order. Please generate a fresh preview.",
            error_code="CART_MODIFIED_AFTER_PREVIEW",
        )

    profile = get_or_create_profile(db, user)
    if constraints_hash_for_profile(profile, preview.delivery_address) != preview.constraints_hash:
        raise ConflictError(
            "Your dietary preferences, allergens, budget, or address changed after previewing. "
            "Please generate a fresh preview.",
            error_code="CONSTRAINTS_MODIFIED_AFTER_PREVIEW",
        )

    # High-value secondary confirmation check (> ₹2,000 from intents.json #5)
    if preview.requires_high_value_confirm and not payload.high_value_confirmed:
        raise ConfirmationRequiredError(
            f"This order totals {paise_to_inr_str(preview.total_paise)}, which is above the "
            "₹2,000.00 high-value threshold. Please confirm again with high_value_confirmed=true.",
            error_code="HIGH_VALUE_CONFIRMATION_REQUIRED",
        )

    restaurant = db.get(Restaurant, preview.restaurant_id)
    if restaurant is None:
        raise NotFoundError("Restaurant not found.", error_code="RESTAURANT_NOT_FOUND")

    # Fresh backend safety & availability check right before order creation
    for item in cart.items:
        assert_dish_allowed(profile, item.dish, restaurant=restaurant)

    # Atomic single-use claim to prevent concurrent double placement
    claim = db.execute(
        update(OrderPreview)
        .where(
            (OrderPreview.id == preview.id)
            & (OrderPreview.user_id == user.id)
            & (OrderPreview.used_at.is_(None))
            & (OrderPreview.invalidated_at.is_(None))
        )
        .values(used_at=now)
    )
    if claim.rowcount != 1:
        db.rollback()
        raise ConflictError(
            "This confirmation ID has already been consumed.",
            error_code="CONFIRMATION_ALREADY_USED",
        )

    order_id = f"ORD-{uuid.uuid4().hex[:10].upper()}"
    estimated_delivery = now + timedelta(minutes=preview.eta_minutes)

    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        preview_id=preview.id,
        idempotency_key=payload.idempotency_key,
        status="PLACED",
        delivery_address=preview.delivery_address,
        subtotal_paise=preview.subtotal_paise,
        delivery_fee_paise=preview.delivery_fee_paise,
        gst_paise=preview.gst_paise,
        total_paise=preview.total_paise,
        eta_minutes=preview.eta_minutes,
        estimated_delivery_at=estimated_delivery,
    )
    db.add(order)
    db.flush()

    for item in cart.items:
        line_total = item.dish.price_paise * item.quantity
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=item.dish_id,
                dish_name_snapshot=item.dish.name,
                unit_price_paise=item.dish.price_paise,
                quantity=item.quantity,
                line_total_paise=line_total,
            )
        )

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status="PLACED",
            note=f"Order placed with {restaurant.name} after explicit confirmation.",
            changed_at=now,
        )
    )

    # Clear user cart inside the same transaction
    for item in list(cart.items):
        db.delete(item)
    cart.restaurant_id = None

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "Duplicate order request detected and prevented.",
            error_code="DUPLICATE_ORDER_PREVENTED",
        ) from exc

    db.refresh(order)
    return _serialize_order(db, order)


def list_user_orders(
    db: Session, user: User, *, page: int = 1, page_size: int = 20
) -> PaginatedResponse[OrderOut]:
    stmt = (
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc(), Order.id.desc())
    )
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    orders = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return PaginatedResponse(
        items=[_serialize_order(db, o) for o in orders],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        message="No orders placed yet." if total == 0 else None,
    )


def _get_user_order_or_404(db: Session, user: User, order_id: str) -> Order:
    # Scoped strictly by user.id so cross-user access reveals nothing
    order = db.scalar(
        select(Order).where(
            (Order.id == order_id.strip().upper()) & (Order.user_id == user.id)
        )
    )
    if order is None:
        raise NotFoundError(f"Order '{order_id}' was not found.", error_code="ORDER_NOT_FOUND")
    return order


def get_order_detail(db: Session, user: User, order_id: str) -> OrderOut:
    order = _get_user_order_or_404(db, user, order_id)
    return _serialize_order(db, order)


def advance_order_status(db: Session, user: User, order_id: str) -> OrderOut:
    """Advance simulated delivery lifecycle one step forward for demos/testing."""
    order = _get_user_order_or_404(db, user, order_id)
    if order.status == "CANCELLED":
        raise ConflictError("Cancelled orders cannot advance.", error_code="ORDER_CANCELLED")
    if order.status == "DELIVERED":
        return _serialize_order(db, order)

    idx = STATUS_PROGRESSION.index(order.status)
    next_status = STATUS_PROGRESSION[idx + 1]
    notes = {
        "ACCEPTED": "Restaurant accepted your order.",
        "PREPARING": "Kitchen is preparing your food.",
        "PICKED_UP": "Delivery partner picked up your order.",
        "DELIVERED": "Order delivered. Enjoy your meal!",
    }
    now = utc_now()
    order.status = next_status
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status=next_status,
            note=notes.get(next_status, f"Status updated to {next_status}."),
            changed_at=now,
        )
    )
    db.commit()
    db.refresh(order)
    return _serialize_order(db, order)


def cancel_order(db: Session, user: User, order_id: str, reason: str = "Cancelled by user.") -> OrderOut:
    """Cancel an order if owned by `user` and still in a cancellable status."""
    order = _get_user_order_or_404(db, user, order_id)
    if order.status == "CANCELLED":
        raise ConflictError("This order is already cancelled.", error_code="ORDER_ALREADY_CANCELLED")
    if order.status not in CANCELLABLE_STATUSES:
        raise ConflictError(
            f"Order cannot be cancelled while in status '{order.status}'. "
            "Cancellation is only allowed in PLACED or ACCEPTED states.",
            error_code="ORDER_NOT_CANCELLABLE",
        )

    now = utc_now()
    clean_reason = reason.strip() or "Cancelled by user."
    order.status = "CANCELLED"
    order.cancellation_reason = clean_reason
    order.cancelled_at = now
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            status="CANCELLED",
            note=clean_reason,
            changed_at=now,
        )
    )
    db.commit()
    db.refresh(order)
    return _serialize_order(db, order)

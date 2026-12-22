"""Authenticated order preview, placement, tracking, and cancellation API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.dependencies.auth import get_current_user
from app.dependencies.db import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.order import (
    CancelOrderRequest,
    OrderOut,
    OrderPreviewOut,
    OrderPreviewRequest,
    PlaceOrderRequest,
)
from app.services import order_service

router = APIRouter(prefix="/orders", tags=["Orders"])


@router.post(
    "/preview",
    response_model=OrderPreviewOut,
    summary="Generate a binding order preview and single-use confirmation ID",
)
def preview_order(
    payload: OrderPreviewRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewOut:
    address = payload.delivery_address if payload else None
    return order_service.create_order_preview(db, current_user, delivery_address_override=address)


@router.post(
    "",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
    summary="Place an order using a valid confirmation ID",
)
def place_order(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return order_service.place_order(db, current_user, payload)


@router.get(
    "",
    response_model=PaginatedResponse[OrderOut],
    summary="List authenticated user's orders",
)
def list_orders(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[OrderOut]:
    return order_service.list_user_orders(db, current_user, page=page, page_size=page_size)


@router.get(
    "/{order_id}",
    response_model=OrderOut,
    summary="Track an order owned by the authenticated user",
)
def get_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return order_service.get_order_detail(db, current_user, order_id)


@router.post(
    "/{order_id}/advance-status",
    response_model=OrderOut,
    summary="Advance simulated delivery lifecycle one step (demo/testing)",
)
def advance_order_status(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    return order_service.advance_order_status(db, current_user, order_id)


@router.post(
    "/{order_id}/cancel",
    response_model=OrderOut,
    summary="Cancel an eligible order owned by the authenticated user",
)
def cancel_order(
    order_id: str,
    payload: CancelOrderRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    reason = payload.reason if payload else "Cancelled by user."
    return order_service.cancel_order(db, current_user, order_id, reason=reason)

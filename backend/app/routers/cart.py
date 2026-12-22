"""Authenticated shopping cart API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.dependencies.auth import get_current_user
from app.dependencies.db import get_db
from app.models.user import User
from app.schemas.cart import CartItemAddRequest, CartItemUpdateRequest, CartOut
from app.services import cart_service

router = APIRouter(prefix="/cart", tags=["Cart"])


@router.get("", response_model=CartOut, summary="View current user's cart")
def get_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return cart_service.build_cart_response(db, current_user)


@router.post("/items", response_model=CartOut, summary="Add or set dish quantity in cart")
def add_cart_item(
    payload: CartItemAddRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return cart_service.add_or_update_cart_item(db, current_user, payload)


@router.put("/items/{item_id}", response_model=CartOut, summary="Update cart line item quantity")
def update_cart_item(
    item_id: int,
    payload: CartItemUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return cart_service.update_cart_item_quantity(db, current_user, item_id, payload.quantity)


@router.delete("/items/{item_id}", response_model=CartOut, summary="Remove a dish from cart")
def delete_cart_item(
    item_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return cart_service.remove_cart_item(db, current_user, item_id)


@router.delete("", response_model=CartOut, summary="Clear entire cart")
def clear_user_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartOut:
    return cart_service.clear_cart(db, current_user)

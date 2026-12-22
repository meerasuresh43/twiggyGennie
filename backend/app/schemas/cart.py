"""Pydantic schemas for shopping cart endpoints and MCP cart tools."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class CartItemAddRequest(BaseModel):
    """Add or set quantity of a dish in the authenticated user's cart."""

    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=0, le=50)
    mode: Literal["add", "set"] = Field(
        default="add",
        description="'add' increments existing quantity; 'set' sets exact quantity (0 removes).",
    )
    replace_cart: bool = Field(
        default=False,
        description="If true and cart has a different restaurant, clear existing cart first.",
    )


class CartItemUpdateRequest(BaseModel):
    """Update quantity of an existing cart line item (0 removes it)."""

    quantity: int = Field(ge=0, le=50)


class CartItemOut(BaseModel):
    """Serialized cart line item with server-calculated pricing."""

    item_id: int
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str] | None
    quantity: int
    unit_price_paise: int
    unit_price_rupees: float
    line_total_paise: int
    line_total_rupees: float
    prep_minutes: int
    is_available: bool
    is_safe: bool
    safety_warning: str | None = None


class CartOut(BaseModel):
    """Full server-calculated shopping cart response."""

    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_is_open: bool | None
    items: list[CartItemOut]
    item_count: int
    subtotal_paise: int
    subtotal_rupees: float
    delivery_fee_paise: int
    delivery_fee_rupees: float
    gst_percent: int
    gst_paise: int
    gst_rupees: float
    total_paise: int
    total_rupees: float
    free_delivery_applied: bool
    estimated_eta_minutes: int | None
    requires_high_value_confirm: bool
    high_value_threshold_rupees: float
    budget_warning: str | None = None
    validation_warnings: list[str] = Field(default_factory=list)

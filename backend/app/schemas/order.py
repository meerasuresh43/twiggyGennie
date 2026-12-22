"""Pydantic schemas for order preview, placement, tracking, and cancellation."""

from __future__ import annotations

from pydantic import BaseModel, Field


class OrderPreviewRequest(BaseModel):
    """Optional overrides for generating an order preview."""

    delivery_address: str | None = Field(default=None, max_length=500)


class OrderPreviewItemOut(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price_paise: int
    unit_price_rupees: float
    line_total_paise: int
    line_total_rupees: float


class OrderPreviewOut(BaseModel):
    """Order preview with single-use confirmation ID (no order created yet)."""

    preview_id: str
    confirmation_id: str
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    items: list[OrderPreviewItemOut]
    subtotal_paise: int
    subtotal_rupees: float
    delivery_fee_paise: int
    delivery_fee_rupees: float
    gst_percent: int
    gst_paise: int
    gst_rupees: float
    total_paise: int
    total_rupees: float
    estimated_eta_minutes: int
    requires_high_value_confirm: bool
    high_value_threshold_rupees: float
    budget_warning: str | None = None
    expires_at_utc: str
    message: str


class PlaceOrderRequest(BaseModel):
    """Explicit order placement request requiring a valid confirmation ID."""

    confirmation_id: str = Field(min_length=8, max_length=200)
    high_value_confirmed: bool = Field(
        default=False,
        description="Explicit second confirmation required when order total exceeds ₹2,000.",
    )
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=100)


class CancelOrderRequest(BaseModel):
    """Optional cancellation reason."""

    reason: str = Field(default="Cancelled by user.", max_length=300)


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price_paise: int
    unit_price_rupees: float
    line_total_paise: int
    line_total_rupees: float


class OrderStatusHistoryOut(BaseModel):
    status: str
    note: str
    changed_at_utc: str


class OrderOut(BaseModel):
    """Complete order details with status history and remaining ETA."""

    id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    delivery_address: str
    items: list[OrderItemOut]
    subtotal_paise: int
    subtotal_rupees: float
    delivery_fee_paise: int
    delivery_fee_rupees: float
    gst_paise: int
    gst_rupees: float
    total_paise: int
    total_rupees: float
    eta_minutes: int
    remaining_eta_minutes: int | None
    estimated_delivery_at_utc: str
    cancellation_reason: str | None
    cancelled_at_utc: str | None
    created_at_utc: str
    status_history: list[OrderStatusHistoryOut]
    duplicate_prevented: bool = False

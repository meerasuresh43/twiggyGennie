"""Server-side pricing calculation service (never trusts client-submitted totals)."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import get_settings
from app.utils.money import calculate_gst_paise


@dataclass(frozen=True)
class PriceBreakdown:
    """Authoritative order/cart pricing breakdown in integer paise."""

    subtotal_paise: int
    delivery_fee_paise: int
    gst_paise: int
    total_paise: int
    gst_percent: int
    free_delivery_applied: bool
    requires_high_value_confirm: bool
    high_value_threshold_paise: int


def calculate_price_breakdown(subtotal_paise: int) -> PriceBreakdown:
    """Compute delivery fee, GST, final total, and high-value confirmation flag."""
    settings = get_settings()
    safe_subtotal = max(0, int(subtotal_paise))

    if safe_subtotal == 0:
        delivery_fee_paise = 0
        free_delivery_applied = False
    elif safe_subtotal >= settings.free_delivery_threshold_paise:
        delivery_fee_paise = 0
        free_delivery_applied = True
    else:
        delivery_fee_paise = settings.delivery_fee_paise
        free_delivery_applied = False

    gst_paise = calculate_gst_paise(safe_subtotal, settings.gst_percent)
    total_paise = safe_subtotal + delivery_fee_paise + gst_paise
    requires_high_value = total_paise > settings.high_value_threshold_paise

    return PriceBreakdown(
        subtotal_paise=safe_subtotal,
        delivery_fee_paise=delivery_fee_paise,
        gst_paise=gst_paise,
        total_paise=total_paise,
        gst_percent=settings.gst_percent,
        free_delivery_applied=free_delivery_applied,
        requires_high_value_confirm=requires_high_value,
        high_value_threshold_paise=settings.high_value_threshold_paise,
    )

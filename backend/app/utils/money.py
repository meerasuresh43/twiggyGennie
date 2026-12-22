"""Monetary calculation helpers using integer paise and Decimal rounding."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

PAISE_PER_RUPEE = 100


def rupees_to_paise(amount: int | float | Decimal | str) -> int:
    """Convert an INR rupee amount to exact integer paise."""
    dec = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(dec * PAISE_PER_RUPEE)


def paise_to_rupees_float(paise: int) -> float:
    """Format integer paise as a 2-decimal rupee float for JSON display only."""
    return float((Decimal(paise) / PAISE_PER_RUPEE).quantize(Decimal("0.01")))


def paise_to_inr_str(paise: int) -> str:
    """Format integer paise as human-readable INR string (e.g., '₹343.00')."""
    rupees = (Decimal(paise) / PAISE_PER_RUPEE).quantize(Decimal("0.01"))
    return f"₹{rupees:,.2f}"


def calculate_gst_paise(subtotal_paise: int, gst_percent: int) -> int:
    """Compute GST in integer paise using ROUND_HALF_UP."""
    if subtotal_paise <= 0 or gst_percent <= 0:
        return 0
    gst = (Decimal(subtotal_paise) * Decimal(gst_percent) / Decimal(100)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(gst)

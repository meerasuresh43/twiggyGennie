"""Backend-enforced dietary, allergen, availability, and restaurant safety checks.

CRITICAL SECURITY RULE:
Never rely on an LLM prompt to prevent allergen or dietary violations.
Every catalog search (authenticated/MCP), cart mutation, order preview, and
order placement MUST run these Python checks directly against the database rows.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Iterable

from app.core.errors import RestaurantClosedError, SafetyViolationError
from app.core.security import sha256_hex
from app.models.catalog import Dish, Restaurant
from app.models.user import UserProfile

VALID_DIETS = frozenset({"veg", "egg", "nonveg", "jain"})


@dataclass(frozen=True)
class SafetyCheckResult:
    """Structured outcome of checking whether a dish is safe for a user."""

    allowed: bool
    code: str | None = None
    reason: str | None = None
    warnings: list[str] = field(default_factory=list)


def normalize_allergens(allergens: Iterable[str] | None) -> list[str]:
    """Normalize allergen strings to sorted unique lowercase tokens."""
    if not allergens:
        return []
    return sorted({str(item).strip().lower() for item in allergens if str(item).strip()})


def is_dish_allowed(
    user_profile: UserProfile | None,
    dish: Dish,
    *,
    restaurant: Restaurant | None = None,
    extra_excluded_allergens: Iterable[str] | None = None,
    check_restaurant_open: bool = True,
) -> SafetyCheckResult:
    """Determine if `dish` is safe and eligible for `user_profile`.

    Fails closed when dietary info or dish allergen info is missing/unknown.
    """
    warnings: list[str] = []

    if restaurant is not None and check_restaurant_open and not restaurant.is_open:
        return SafetyCheckResult(
            allowed=False,
            code="RESTAURANT_CLOSED",
            reason=f"Restaurant '{restaurant.name}' is currently closed and cannot accept orders.",
        )

    if not dish.is_available:
        return SafetyCheckResult(
            allowed=False,
            code="DISH_UNAVAILABLE",
            reason=f"Dish '{dish.name}' is currently unavailable.",
        )

    # Fail closed if allergen metadata is missing or corrupted
    if dish.allergens is None or not isinstance(dish.allergens, list):
        return SafetyCheckResult(
            allowed=False,
            code="ALLERGEN_INFO_MISSING",
            reason=(
                f"Allergen information for '{dish.name}' is incomplete; "
                "cannot verify safety."
            ),
        )

    dish_allergens = set(normalize_allergens(dish.allergens))
    diet = (user_profile.diet if user_profile is not None else "nonveg").strip().lower()

    if diet not in VALID_DIETS:
        return SafetyCheckResult(
            allowed=False,
            code="UNKNOWN_DIET_PREFERENCE",
            reason=f"Unrecognized dietary preference '{diet}'; cannot verify dish safety.",
        )

    dish_veg = (dish.veg_type or "").strip().lower()
    if diet == "jain":
        if dish_veg != "veg" or not dish.jain_friendly:
            return SafetyCheckResult(
                allowed=False,
                code="DIET_VIOLATION_JAIN",
                reason=f"'{dish.name}' is not Jain-friendly.",
            )
    elif diet == "veg":
        if dish_veg != "veg":
            return SafetyCheckResult(
                allowed=False,
                code="DIET_VIOLATION_VEG",
                reason=f"'{dish.name}' is classified as '{dish_veg}', not vegetarian.",
            )
    elif diet == "egg":
        if dish_veg not in ("veg", "egg"):
            return SafetyCheckResult(
                allowed=False,
                code="DIET_VIOLATION_EGG",
                reason=f"'{dish.name}' is non-vegetarian and conflicts with your eggetarian preference.",
            )

    profile_allergens = set(normalize_allergens(user_profile.allergens if user_profile else None))
    extra_allergens = set(normalize_allergens(extra_excluded_allergens))
    blocked_allergens = profile_allergens | extra_allergens

    conflicts = sorted(dish_allergens & blocked_allergens)
    if conflicts:
        joined = ", ".join(conflicts)
        return SafetyCheckResult(
            allowed=False,
            code="ALLERGEN_VIOLATION",
            reason=f"'{dish.name}' contains restricted allergen(s): {joined}.",
        )

    return SafetyCheckResult(allowed=True, warnings=warnings)


def assert_dish_allowed(
    user_profile: UserProfile | None,
    dish: Dish,
    *,
    restaurant: Restaurant | None = None,
    extra_excluded_allergens: Iterable[str] | None = None,
) -> None:
    """Raise a domain exception if a dish cannot safely be ordered by the user."""
    result = is_dish_allowed(
        user_profile,
        dish,
        restaurant=restaurant,
        extra_excluded_allergens=extra_excluded_allergens,
    )
    if not result.allowed:
        if result.code == "RESTAURANT_CLOSED":
            raise RestaurantClosedError(result.reason or "Restaurant is closed.")
        raise SafetyViolationError(
            result.reason or "Dish violates safety constraints.",
            error_code=result.code or "SAFETY_VIOLATION",
        )


def constraints_hash_for_profile(profile: UserProfile | None, delivery_address: str) -> str:
    """Deterministic hash of user safety/delivery constraints for preview binding."""
    payload = {
        "diet": (profile.diet if profile else "nonveg").strip().lower(),
        "allergens": normalize_allergens(profile.allergens if profile else None),
        "max_budget_paise": profile.max_budget_paise if profile else None,
        "delivery_address": delivery_address.strip(),
        "city": (profile.city if profile else "").strip().lower(),
    }
    return sha256_hex(json.dumps(payload, sort_keys=True))


@dataclass(frozen=True)
class CartSafetyReport:
    """Aggregated safety check result for an entire cart."""

    is_safe: bool
    item_results: dict[str, SafetyCheckResult] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)


def validate_cart_safety(
    user_profile: UserProfile | None,
    cart_items: Iterable,
    *,
    restaurant: Restaurant | None = None,
) -> CartSafetyReport:
    """Validate every item in a cart against restaurant status, availability, diet, and allergens."""
    item_results: dict[str, SafetyCheckResult] = {}
    issues: list[str] = []

    if restaurant is not None and not restaurant.is_open:
        issues.append(
            f"Restaurant '{restaurant.name}' is currently closed. Checkout is blocked until it reopens."
        )

    for item in cart_items:
        result = is_dish_allowed(user_profile, item.dish, restaurant=restaurant)
        item_results[item.dish_id] = result
        if not result.allowed and result.reason:
            if result.code != "RESTAURANT_CLOSED" or not issues:
                issues.append(result.reason)

    return CartSafetyReport(
        is_safe=(len(issues) == 0),
        item_results=item_results,
        issues=issues,
    )

"""Public restaurant discovery and menu API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.dependencies.db import get_db
from app.schemas.catalog import MenuResponse, RestaurantDetailOut, RestaurantOut
from app.schemas.common import PaginatedResponse
from app.services import catalog_service

router = APIRouter(prefix="/restaurants", tags=["Restaurants & Menus"])


def _parse_csv_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part.strip().lower() for part in raw.split(",") if part.strip()]


@router.get(
    "",
    response_model=PaginatedResponse[RestaurantOut],
    summary="List and filter restaurants",
)
def get_restaurants(
    city: str | None = Query(default=None, description="Filter by city (e.g., Bengaluru, Mumbai)"),
    cuisine: str | None = Query(default=None, description="Filter by cuisine (e.g., South Indian)"),
    q: str | None = Query(default=None, description="Search restaurant or dish name"),
    is_open: bool | None = Query(default=None, description="Filter by open status"),
    min_rating: float | None = Query(default=None, ge=0, le=5, description="Minimum restaurant rating"),
    veg_only: bool = Query(default=False, description="Require at least one vegetarian dish"),
    jain_only: bool = Query(default=False, description="Require at least one Jain-friendly dish"),
    max_price: float | None = Query(default=None, gt=0, description="Max dish price in INR"),
    min_spice: int | None = Query(default=None, ge=0, le=5, description="Minimum spice level (0-5)"),
    max_spice: int | None = Query(default=None, ge=0, le=5, description="Maximum spice level (0-5)"),
    max_prep_minutes: int | None = Query(default=None, gt=0, description="Max kitchen prep time (min)"),
    max_eta_minutes: int | None = Query(default=None, gt=0, description="Max total delivery ETA (min)"),
    exclude_allergens: str | None = Query(
        default=None, description="Comma-separated allergens to exclude (e.g., peanut,dairy)"
    ),
    include_matching_dishes: bool = Query(
        default=False, description="Include top matching dishes per restaurant"
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PaginatedResponse[RestaurantOut]:
    return catalog_service.list_restaurants(
        db,
        city=city,
        cuisine=cuisine,
        query=q,
        is_open=is_open,
        min_rating=min_rating,
        veg_only=veg_only,
        jain_only=jain_only,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        max_prep_minutes=max_prep_minutes,
        max_eta_minutes=max_eta_minutes,
        exclude_allergens=_parse_csv_list(exclude_allergens),
        include_matching_dishes=include_matching_dishes,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{restaurant_id}",
    response_model=RestaurantDetailOut,
    summary="Get restaurant details",
)
def get_restaurant(
    restaurant_id: str,
    db: Session = Depends(get_db),
) -> RestaurantDetailOut:
    return catalog_service.get_restaurant_detail(db, restaurant_id)


@router.get(
    "/{restaurant_id}/menu",
    response_model=MenuResponse,
    summary="Get filtered menu for a restaurant",
)
def get_menu(
    restaurant_id: str,
    q: str | None = Query(default=None, description="Search dish name"),
    veg_type: str | None = Query(default=None, description="Filter by veg, egg, or nonveg"),
    veg_only: bool = Query(default=False, description="Return only vegetarian dishes"),
    jain_only: bool = Query(default=False, description="Return only Jain-friendly dishes"),
    max_price: float | None = Query(default=None, gt=0, description="Max dish price in INR"),
    min_spice: int | None = Query(default=None, ge=0, le=5, description="Minimum spice level (0-5)"),
    max_spice: int | None = Query(default=None, ge=0, le=5, description="Maximum spice level (0-5)"),
    min_rating: float | None = Query(default=None, ge=0, le=5, description="Minimum dish rating"),
    max_prep_minutes: int | None = Query(default=None, gt=0, description="Max prep time (min)"),
    exclude_allergens: str | None = Query(
        default=None, description="Comma-separated allergens to exclude (e.g., peanut,shellfish)"
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
) -> MenuResponse:
    return catalog_service.get_restaurant_menu(
        db,
        restaurant_id,
        query=q,
        veg_type=veg_type,
        veg_only=veg_only,
        jain_only=jain_only,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        min_rating=min_rating,
        max_prep_minutes=max_prep_minutes,
        exclude_allergens=_parse_csv_list(exclude_allergens),
        page=page,
        page_size=page_size,
    )

"""Database-backed restaurant search and menu filtering service.

All primary filtering and pagination execute in SQLAlchemy against SQLite.
Allergen exclusions use SQLite's json_each() and FAIL CLOSED if a dish's
allergens column is NULL.
"""

from __future__ import annotations

import math
from typing import Iterable

from sqlalchemy import Select, exists, func, literal_column, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.models.catalog import Dish, Restaurant
from app.schemas.catalog import DishOut, MenuResponse, RestaurantDetailOut, RestaurantOut
from app.schemas.common import PaginatedResponse
from app.utils.geo import calculate_eta_minutes, calculate_travel_minutes
from app.utils.money import paise_to_rupees_float, rupees_to_paise


def _normalize_allergens(allergens: Iterable[str] | None) -> list[str]:
    if not allergens:
        return []
    cleaned: list[str] = []
    for item in allergens:
        val = item.strip().lower()
        if val and val not in cleaned:
            cleaned.append(val)
    return cleaned


def _allergen_free_clause(excluded_allergens: list[str]):
    """Build SQL clause ensuring dish has known allergens and none in excluded list."""
    # Use a bound subquery via literal SQL for SQLite json_each compatibility
    # Values are safely bound via bindparams inside .in_(excluded_allergens)
    json_val = literal_column("json_each.value")
    bad_allergen_exists = (
        select(literal_column("1"))
        .select_from(func.json_each(Dish.allergens))
        .where(func.lower(json_val).in_(excluded_allergens))
        .exists()
    )
    return (Dish.allergens.is_not(None)) & (~bad_allergen_exists)


def _apply_dish_filters(
    stmt: Select,
    *,
    query: str | None = None,
    veg_type: str | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    allow_nonveg: bool = True,
    max_price_paise: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    min_rating: float | None = None,
    max_prep_minutes: int | None = None,
    excluded_allergens: list[str] | None = None,
    available_only: bool = False,
) -> Select:
    """Apply composable SQL filters onto a Dish select statement."""
    if available_only:
        stmt = stmt.where(Dish.is_available.is_(True))
    if query:
        pattern = f"%{query.strip().lower()}%"
        stmt = stmt.where(func.lower(Dish.name).like(pattern))
    if veg_type:
        stmt = stmt.where(func.lower(Dish.veg_type) == veg_type.strip().lower())
    if veg_only:
        stmt = stmt.where(Dish.veg_type == "veg")
    if jain_only:
        stmt = stmt.where((Dish.veg_type == "veg") & (Dish.jain_friendly.is_(True)))
    if not allow_nonveg:
        stmt = stmt.where(Dish.veg_type.in_(["veg", "egg"]))
    if max_price_paise is not None:
        stmt = stmt.where(Dish.price_paise <= max_price_paise)
    if min_spice is not None:
        stmt = stmt.where(Dish.spice_level >= min_spice)
    if max_spice is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice)
    if min_rating is not None:
        stmt = stmt.where(Dish.rating >= min_rating)
    if max_prep_minutes is not None:
        stmt = stmt.where(Dish.prep_minutes <= max_prep_minutes)
    if excluded_allergens:
        stmt = stmt.where(_allergen_free_clause(excluded_allergens))
    return stmt


def serialize_dish(
    dish: Dish,
    restaurant: Restaurant,
    *,
    user_lat: float | None = None,
    user_lng: float | None = None,
    city: str | None = None,
    is_eligible: bool | None = None,
    eligibility_reason: str | None = None,
) -> DishOut:
    settings = get_settings()
    eta = calculate_eta_minutes(
        dish.prep_minutes,
        restaurant.lat,
        restaurant.lng,
        user_lat,
        user_lng,
        city=city or restaurant.city,
        speed_kmh=settings.delivery_speed_kmh,
        pickup_buffer_minutes=settings.pickup_buffer_minutes,
    )
    return DishOut(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        price_paise=dish.price_paise,
        price_rupees=paise_to_rupees_float(dish.price_paise),
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        is_available=dish.is_available,
        estimated_eta_minutes=eta,
        is_eligible_for_user=is_eligible,
        eligibility_reason=eligibility_reason,
    )


def _restaurant_stats(db: Session, restaurant_ids: list[str]) -> dict[str, tuple[int, int | None, int | None]]:
    """Aggregate dish count, min price, and min prep time for a page of restaurants."""
    if not restaurant_ids:
        return {}
    rows = db.execute(
        select(
            Dish.restaurant_id,
            func.count(Dish.id),
            func.min(Dish.price_paise),
            func.min(Dish.prep_minutes),
        )
        .where(Dish.restaurant_id.in_(restaurant_ids))
        .group_by(Dish.restaurant_id)
    ).all()
    return {row[0]: (int(row[1]), row[2], row[3]) for row in rows}


def _build_restaurant_out(
    restaurant: Restaurant,
    stats: tuple[int, int | None, int | None],
    *,
    user_lat: float | None = None,
    user_lng: float | None = None,
    matching_dishes: list[DishOut] | None = None,
) -> RestaurantOut:
    settings = get_settings()
    dish_count, min_price_paise, min_prep = stats
    eta = None
    if min_prep is not None:
        eta = calculate_eta_minutes(
            min_prep,
            restaurant.lat,
            restaurant.lng,
            user_lat,
            user_lng,
            city=restaurant.city,
            speed_kmh=settings.delivery_speed_kmh,
            pickup_buffer_minutes=settings.pickup_buffer_minutes,
        )
    return RestaurantOut(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=restaurant.description,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        dish_count=dish_count,
        min_price_paise=min_price_paise,
        min_price_rupees=(
            paise_to_rupees_float(min_price_paise) if min_price_paise is not None else None
        ),
        estimated_eta_minutes=eta,
        matching_dishes=matching_dishes,
    )


def get_restaurant_or_404(db: Session, restaurant_id: str) -> Restaurant:
    restaurant = db.get(Restaurant, restaurant_id.strip().upper())
    if restaurant is None:
        raise NotFoundError(
            f"Restaurant '{restaurant_id}' was not found.",
            error_code="RESTAURANT_NOT_FOUND",
        )
    return restaurant


def list_restaurants(
    db: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    is_open: bool | None = None,
    min_rating: float | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    allow_nonveg: bool = True,
    max_price: float | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_prep_minutes: int | None = None,
    max_eta_minutes: int | None = None,
    exclude_allergens: Iterable[str] | None = None,
    user_lat: float | None = None,
    user_lng: float | None = None,
    page: int = 1,
    page_size: int = 20,
    include_matching_dishes: bool = False,
    matching_dishes_limit: int = 5,
) -> PaginatedResponse[RestaurantOut]:
    """Search and filter restaurants using database-level SQL queries."""
    settings = get_settings()
    excluded = _normalize_allergens(exclude_allergens)
    max_price_paise = rupees_to_paise(max_price) if max_price is not None else None

    stmt = select(Restaurant)

    if city:
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if is_open is not None:
        stmt = stmt.where(Restaurant.is_open.is_(is_open))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)

    dish_filter_active = any(
        [
            veg_only,
            jain_only,
            not allow_nonveg,
            max_price_paise is not None,
            min_spice is not None,
            max_spice is not None,
            max_prep_minutes is not None,
            bool(excluded),
        ]
    )

    if query:
        q_pattern = f"%{query.strip().lower()}%"
        dish_name_match = _apply_dish_filters(
            select(Dish.id).where(Dish.restaurant_id == Restaurant.id),
            query=query,
            veg_only=veg_only,
            jain_only=jain_only,
            allow_nonveg=allow_nonveg,
            max_price_paise=max_price_paise,
            min_spice=min_spice,
            max_spice=max_spice,
            max_prep_minutes=max_prep_minutes,
            excluded_allergens=excluded,
            available_only=True,
        )
        # Match either restaurant name (while still satisfying dish filters if any)
        # OR a matching dish name inside the restaurant.
        if dish_filter_active:
            any_matching_dish = _apply_dish_filters(
                select(Dish.id).where(Dish.restaurant_id == Restaurant.id),
                veg_only=veg_only,
                jain_only=jain_only,
                allow_nonveg=allow_nonveg,
                max_price_paise=max_price_paise,
                min_spice=min_spice,
                max_spice=max_spice,
                max_prep_minutes=max_prep_minutes,
                excluded_allergens=excluded,
                available_only=True,
            )
            stmt = stmt.where(
                (func.lower(Restaurant.name).like(q_pattern) & exists(any_matching_dish))
                | exists(dish_name_match)
            )
        else:
            stmt = stmt.where(
                func.lower(Restaurant.name).like(q_pattern)
                | func.lower(Restaurant.cuisine).like(q_pattern)
                | exists(dish_name_match)
            )
    elif dish_filter_active:
        sub = _apply_dish_filters(
            select(Dish.id).where(Dish.restaurant_id == Restaurant.id),
            veg_only=veg_only,
            jain_only=jain_only,
            allow_nonveg=allow_nonveg,
            max_price_paise=max_price_paise,
            min_spice=min_spice,
            max_spice=max_spice,
            max_prep_minutes=max_prep_minutes,
            excluded_allergens=excluded,
            available_only=True,
        )
        stmt = stmt.where(exists(sub))

    # Order consistently by highest rating then ID
    stmt = stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc())

    if max_eta_minutes is not None:
        # ETA depends on restaurant lat/lng distance + dish prep_minutes.
        # Compute candidate restaurants matching SQL filters, then verify ETA accurately.
        candidates = db.scalars(stmt).all()
        matched_ids: list[str] = []
        min_preps_map: dict[str, int] = {}

        if candidates:
            cand_ids = [r.id for r in candidates]
            prep_stmt = (
                select(Dish.restaurant_id, func.min(Dish.prep_minutes))
                .where(Dish.restaurant_id.in_(cand_ids))
                .group_by(Dish.restaurant_id)
            )
            prep_stmt = _apply_dish_filters(
                prep_stmt,
                veg_only=veg_only,
                jain_only=jain_only,
                allow_nonveg=allow_nonveg,
                max_price_paise=max_price_paise,
                min_spice=min_spice,
                max_spice=max_spice,
                max_prep_minutes=max_prep_minutes,
                excluded_allergens=excluded,
                available_only=True,
            )
            min_preps_map = {row[0]: int(row[1]) for row in db.execute(prep_stmt).all()}

        for r in candidates:
            min_prep = min_preps_map.get(r.id)
            if min_prep is None:
                continue
            travel = calculate_travel_minutes(
                r.lat,
                r.lng,
                user_lat,
                user_lng,
                city=r.city,
                speed_kmh=settings.delivery_speed_kmh,
                pickup_buffer_minutes=settings.pickup_buffer_minutes,
            )
            if min_prep + travel <= max_eta_minutes:
                matched_ids.append(r.id)

        total = len(matched_ids)
        offset = (page - 1) * page_size
        page_ids = matched_ids[offset : offset + page_size]
        by_id = {r.id: r for r in candidates}
        page_restaurants = [by_id[rid] for rid in page_ids]
    else:
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = int(db.scalar(count_stmt) or 0)
        offset = (page - 1) * page_size
        page_restaurants = db.scalars(stmt.offset(offset).limit(page_size)).all()

    stats_map = _restaurant_stats(db, [r.id for r in page_restaurants])
    items: list[RestaurantOut] = []

    for rest in page_restaurants:
        matching_dishes_out: list[DishOut] | None = None
        if include_matching_dishes:
            travel = calculate_travel_minutes(
                rest.lat,
                rest.lng,
                user_lat,
                user_lng,
                city=rest.city,
                speed_kmh=settings.delivery_speed_kmh,
                pickup_buffer_minutes=settings.pickup_buffer_minutes,
            )
            effective_max_prep = max_prep_minutes
            if max_eta_minutes is not None:
                allowed_prep = max_eta_minutes - travel
                effective_max_prep = (
                    min(effective_max_prep, allowed_prep)
                    if effective_max_prep is not None
                    else allowed_prep
                )

            d_stmt = _apply_dish_filters(
                select(Dish).where(Dish.restaurant_id == rest.id),
                query=query if query and query.strip().lower() not in rest.name.lower() else None,
                veg_only=veg_only,
                jain_only=jain_only,
                allow_nonveg=allow_nonveg,
                max_price_paise=max_price_paise,
                min_spice=min_spice,
                max_spice=max_spice,
                max_prep_minutes=effective_max_prep,
                excluded_allergens=excluded,
                available_only=True,
            ).order_by(Dish.rating.desc(), Dish.price_paise.asc(), Dish.id.asc())

            matching = db.scalars(d_stmt.limit(matching_dishes_limit)).all()
            matching_dishes_out = [
                serialize_dish(d, rest, user_lat=user_lat, user_lng=user_lng, city=rest.city)
                for d in matching
            ]

        items.append(
            _build_restaurant_out(
                rest,
                stats_map.get(rest.id, (0, None, None)),
                user_lat=user_lat,
                user_lng=user_lng,
                matching_dishes=matching_dishes_out,
            )
        )

    total_pages = math.ceil(total / page_size) if total > 0 else 0
    msg = "No restaurants matched your filters." if total == 0 else None
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        message=msg,
    )


def get_restaurant_detail(
    db: Session,
    restaurant_id: str,
    *,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> RestaurantDetailOut:
    restaurant = get_restaurant_or_404(db, restaurant_id)
    stats = _restaurant_stats(db, [restaurant.id]).get(restaurant.id, (0, None, None))
    base = _build_restaurant_out(restaurant, stats, user_lat=user_lat, user_lng=user_lng)

    has_veg = bool(
        db.scalar(
            select(exists().where((Dish.restaurant_id == restaurant.id) & (Dish.veg_type == "veg")))
        )
    )
    has_jain = bool(
        db.scalar(
            select(
                exists().where(
                    (Dish.restaurant_id == restaurant.id)
                    & (Dish.veg_type == "veg")
                    & (Dish.jain_friendly.is_(True))
                )
            )
        )
    )
    return RestaurantDetailOut(
        **base.model_dump(),
        has_veg_options=has_veg,
        has_jain_options=has_jain,
    )


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    *,
    query: str | None = None,
    veg_type: str | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    allow_nonveg: bool = True,
    max_price: float | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    min_rating: float | None = None,
    max_prep_minutes: int | None = None,
    exclude_allergens: Iterable[str] | None = None,
    user_lat: float | None = None,
    user_lng: float | None = None,
    page: int = 1,
    page_size: int = 50,
) -> MenuResponse:
    """Return paginated, filtered menu for a single restaurant."""
    restaurant = get_restaurant_or_404(db, restaurant_id)
    excluded = _normalize_allergens(exclude_allergens)
    max_price_paise = rupees_to_paise(max_price) if max_price is not None else None

    stmt = _apply_dish_filters(
        select(Dish).where(Dish.restaurant_id == restaurant.id),
        query=query,
        veg_type=veg_type,
        veg_only=veg_only,
        jain_only=jain_only,
        allow_nonveg=allow_nonveg,
        max_price_paise=max_price_paise,
        min_spice=min_spice,
        max_spice=max_spice,
        min_rating=min_rating,
        max_prep_minutes=max_prep_minutes,
        excluded_allergens=excluded,
    ).order_by(Dish.id.asc())

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    offset = (page - 1) * page_size
    dishes = db.scalars(stmt.offset(offset).limit(page_size)).all()

    stats = _restaurant_stats(db, [restaurant.id]).get(restaurant.id, (0, None, None))
    rest_out = _build_restaurant_out(restaurant, stats, user_lat=user_lat, user_lng=user_lng)
    dish_items = [
        serialize_dish(d, restaurant, user_lat=user_lat, user_lng=user_lng, city=restaurant.city)
        for d in dishes
    ]
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    msg = "No dishes matched your filters." if total == 0 else None
    return MenuResponse(
        restaurant=rest_out,
        items=dish_items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        message=msg,
    )

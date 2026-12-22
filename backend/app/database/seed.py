"""Idempotent dataset seeder for Twiggy Genie v1.

Preserves original restaurant IDs (R001–R120) and dish IDs (D0001–D3000) verbatim.
Stores dish prices as integer paise (INR * 100).
Safe to run repeatedly — never creates duplicate records.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.init_db import init_db
from app.database.session import SessionLocal
from app.models.catalog import Dish, Restaurant
from app.utils.money import rupees_to_paise


def seed_database(db: Session, dataset_dir: Path | None = None) -> dict[str, int]:
    """Insert missing restaurants and dishes from the extracted JSON files.

    Returns counts of inserted rows so callers can log or assert idempotency.
    """
    settings = get_settings()
    base_dir = dataset_dir or settings.resolved_dataset_dir
    restaurants_file = base_dir / "restaurants.json"
    dishes_file = base_dir / "dishes.json"

    if not restaurants_file.is_file() or not dishes_file.is_file():
        raise FileNotFoundError(
            f"Dataset files not found in '{base_dir}'. "
            "Expected restaurants.json and dishes.json."
        )

    restaurants_data = json.loads(restaurants_file.read_text(encoding="utf-8"))
    dishes_data = json.loads(dishes_file.read_text(encoding="utf-8"))

    existing_r_ids = set(db.scalars(select(Restaurant.id)).all())
    new_restaurants = [
        Restaurant(
            id=row["id"],
            name=row["name"],
            city=row["city"],
            cuisine=row["cuisine"],
            description=row["description"],
            lat=float(row["lat"]),
            lng=float(row["lng"]),
            rating=float(row["rating"]),
            open_hours=row["open_hours"],
            is_open=bool(row["is_open"]),
            price_band=int(row["price_band"]),
        )
        for row in restaurants_data
        if row["id"] not in existing_r_ids
    ]
    if new_restaurants:
        db.add_all(new_restaurants)
        db.flush()

    existing_d_ids = set(db.scalars(select(Dish.id)).all())
    new_dishes = [
        Dish(
            id=row["id"],
            restaurant_id=row["restaurant_id"],
            name=row["name"],
            veg_type=row["veg_type"],
            jain_friendly=bool(row["jain_friendly"]),
            spice_level=int(row["spice_level"]),
            allergens=[str(a).strip().lower() for a in row["allergens"]]
            if isinstance(row.get("allergens"), list)
            else None,
            price_paise=rupees_to_paise(row["price"]),
            prep_minutes=int(row["prep_minutes"]),
            rating=float(row["rating"]),
            is_available=True,
        )
        for row in dishes_data
        if row["id"] not in existing_d_ids
    ]
    if new_dishes:
        db.add_all(new_dishes)

    db.commit()
    return {
        "restaurants_inserted": len(new_restaurants),
        "dishes_inserted": len(new_dishes),
        "restaurants_total": len(existing_r_ids) + len(new_restaurants),
        "dishes_total": len(existing_d_ids) + len(new_dishes),
    }


def main() -> None:
    """CLI entry point: initialize tables and run idempotent seed."""
    init_db()
    with SessionLocal() as db:
        result = seed_database(db)
    print(f"Seed complete: {result}")


if __name__ == "__main__":
    main()

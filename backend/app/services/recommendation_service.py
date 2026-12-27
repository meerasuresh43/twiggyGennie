"""Safety-first personalized food recommendation service."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd
from sklearn.neighbors import NearestNeighbors
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalog import Dish, Restaurant
from app.schemas.recommendation import (
    RecommendationRequest,
    RecommendationResponse,
)
from app.services.catalog_service import serialize_dish
from app.services.safety_service import is_dish_allowed


MODEL_PATH = (
    Path(__file__).resolve().parents[1]
    / "ml"
    / "artifacts"
    / "food_recommender.joblib"
)


@lru_cache(maxsize=1)
def load_recommender() -> dict:
    """Load the locally trained recommendation artifact once."""
    if not MODEL_PATH.exists():
        raise RuntimeError(
            "Recommendation model is missing. Train the model first."
        )

    return joblib.load(MODEL_PATH)


def recommend_dishes(
    db: Session,
    user_profile,
    request: RecommendationRequest,
) -> RecommendationResponse:
    """Filter dishes using safety rules, then rank safe candidates with ML."""

    if user_profile is None:
        raise ValueError("User profile is required for recommendations.")

    artifact = load_recommender()
    pipeline = artifact["pipeline"]
    feature_columns = artifact["feature_columns"]

    # Step 1: Get dishes from the user's selected city.
    statement = (
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .where(func.lower(Restaurant.city) == user_profile.city.strip().lower())
    )

    if request.cuisine:
        statement = statement.where(
            func.lower(Restaurant.cuisine) == request.cuisine.strip().lower()
        )

    if request.max_prep_minutes is not None:
        statement = statement.where(
            Dish.prep_minutes <= request.max_prep_minutes
        )

    if user_profile.max_budget_paise is not None:
        statement = statement.where(
            Dish.price_paise <= user_profile.max_budget_paise
        )

    rows = db.execute(statement).all()

    # Step 2: Apply strict safety checks before using ML.
    safe_candidates = []

    for dish, restaurant in rows:
        if not dish.is_available or not restaurant.is_open:
            continue

        safety = is_dish_allowed(
            user_profile,
            dish,
            restaurant=restaurant,
        )

        if not safety.allowed:
            continue

        safe_candidates.append((dish, restaurant))

    if not safe_candidates:
        return RecommendationResponse(
            items=[],
            total=0,
            model_type=artifact["model_type"],
            message="No safe dishes matched your profile and preferences.",
        )

    # Step 3: Prepare feature data for the safe candidates only.
    candidate_records = []

    for dish, restaurant in safe_candidates:
        candidate_records.append(
            {
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "city": restaurant.city,
                "cuisine": restaurant.cuisine,
                "spice_level": dish.spice_level,
                "price": dish.price_paise / 100,
                "prep_minutes": dish.prep_minutes,
                "rating": dish.rating,
            }
        )

    candidate_features = pd.DataFrame(
        candidate_records,
        columns=feature_columns,
    )

    # Step 4: Build a preference row from the user's profile.
    diet = user_profile.diet.lower()

    preferred_veg_type = {
        "veg": "veg",
        "egg": "egg",
        "nonveg": "nonveg",
        "jain": "veg",
    }.get(diet, "veg")

    preferred_cuisine = candidate_features["cuisine"].mode().iloc[0]
    preferred_city = candidate_features["city"].mode().iloc[0]

    preference = {
        "veg_type": preferred_veg_type,
        "jain_friendly": diet == "jain",
        "city": preferred_city,
        "cuisine": preferred_cuisine,
        "spice_level": (
            request.preferred_spice_level
            if request.preferred_spice_level is not None
            else candidate_features["spice_level"].median()
        ),
        "price": candidate_features["price"].median(),
        "prep_minutes": candidate_features["prep_minutes"].median(),
        "rating": candidate_features["rating"].median(),
    }

    preference_frame = pd.DataFrame(
        [preference],
        columns=feature_columns,
    )

    # Step 5: Transform features using the already-trained preprocessor.
    preprocessor = pipeline.named_steps["preprocessor"]

    safe_matrix = preprocessor.transform(candidate_features)
    preference_matrix = preprocessor.transform(preference_frame)

    # Step 6: Rank ONLY safe candidates using nearest neighbours.
    neighbour_model = NearestNeighbors(
        n_neighbors=min(request.limit, len(safe_candidates)),
        metric="euclidean",
        algorithm="brute",
    )

    neighbour_model.fit(safe_matrix)

    _, ranked_indices = neighbour_model.kneighbors(preference_matrix)

    # Step 7: Serialize the ranked dishes for the API response.
    recommended_items = []

    for index in ranked_indices[0]:
        dish, restaurant = safe_candidates[int(index)]

        recommended_items.append(
            serialize_dish(
                dish,
                restaurant,
                user_lat=user_profile.lat,
                user_lng=user_profile.lng,
                city=user_profile.city,
                is_eligible=True,
            )
        )

    return RecommendationResponse(
        items=recommended_items,
        total=len(recommended_items),
        model_type=artifact["model_type"],
        message=None,
    )


"""Train Twiggy Genie's content-based food recommendation model."""

from __future__ import annotations

from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.neighbors import NearestNeighbors
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


# Project paths
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATASET_DIR = PROJECT_ROOT / "dataset" / "extracted" / "twiggy_genie_v1"
ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_PATH = ARTIFACT_DIR / "food_recommender.joblib"


# Features used to compare dishes
CATEGORICAL_FEATURES = [
    "veg_type",
    "jain_friendly",
    "city",
    "cuisine",
]

NUMERIC_FEATURES = [
    "spice_level",
    "price",
    "prep_minutes",
    "rating",
]

FEATURE_COLUMNS = CATEGORICAL_FEATURES + NUMERIC_FEATURES


def load_dataset() -> pd.DataFrame:
    """Load dishes and attach their restaurant information."""

    dishes = pd.read_csv(DATASET_DIR / "dishes.csv")
    restaurants = pd.read_csv(DATASET_DIR / "restaurants.csv")

    restaurant_info = restaurants[
        ["id", "city", "cuisine", "is_open"]
    ].rename(columns={"id": "restaurant_id"})

    data = dishes.merge(
        restaurant_info,
        on="restaurant_id",
        how="left",
        validate="many_to_one",
    )

    if data["city"].isna().any():
        raise ValueError("Some dishes do not have restaurant information.")

    if data[FEATURE_COLUMNS].isna().any().any():
        raise ValueError("Missing values found in model features.")

    return data


def build_pipeline() -> Pipeline:
    """Build preprocessing and nearest-neighbour model."""

    preprocessor = ColumnTransformer(
        transformers=[
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore"),
                CATEGORICAL_FEATURES,
            ),
            (
                "numeric",
                StandardScaler(),
                NUMERIC_FEATURES,
            ),
        ]
    )

    pipeline = Pipeline(
        steps=[
            ("preprocessor", preprocessor),
            (
                "model",
                NearestNeighbors(
                    n_neighbors=10,
                    metric="euclidean",
                    algorithm="brute",
                ),
            ),
        ]
    )

    return pipeline


def main() -> None:
    print("Loading Twiggy Genie dataset...")

    data = load_dataset()
    print(f"Loaded {len(data)} dishes.")

    print("Preparing recommendation features...")

    pipeline = build_pipeline()
    pipeline.fit(data[FEATURE_COLUMNS])

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)

    artifact = {
        "pipeline": pipeline,
        "dishes": data,
        "feature_columns": FEATURE_COLUMNS,
        "model_type": "content_based_nearest_neighbors",
        "training_rows": len(data),
    }

    joblib.dump(artifact, MODEL_PATH)

    print("\nModel training completed!")
    print(f"Training dishes: {len(data)}")
    print(f"Feature count: {len(FEATURE_COLUMNS)}")
    print(f"Model saved to: {MODEL_PATH}")


if __name__ == "__main__":
    main()

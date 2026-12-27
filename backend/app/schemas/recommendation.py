"""Schemas for personalized food recommendations."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.catalog import DishOut


class RecommendationRequest(BaseModel):
    """Optional preferences supplied for food recommendations."""

    cuisine: str | None = Field(default=None, min_length=2, max_length=80)
    preferred_spice_level: int | None = Field(default=None, ge=0, le=5)
    max_prep_minutes: int | None = Field(default=None, gt=0, le=300)
    limit: int = Field(default=10, ge=1, le=20)


class RecommendationResponse(BaseModel):
    """Personalized and safety-filtered dish recommendations."""

    items: list[DishOut]
    total: int = Field(ge=0)
    model_type: str
    message: str | None = None

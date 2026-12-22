"""Pydantic schemas for authentication and user dietary/allergen profiles."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

DietType = Literal["veg", "egg", "nonveg", "jain"]


class SignupRequest(BaseModel):
    """Account registration payload."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)
    city: str = Field(default="Bengaluru", min_length=2, max_length=80)
    diet: DietType = "nonveg"
    allergens: list[str] = Field(default_factory=list, max_length=30)
    max_budget_rupees: float | None = Field(default=None, ge=0, le=100000)
    delivery_address: str = Field(default="", max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, value: list[str]) -> list[str]:
        return sorted({a.strip().lower() for a in value if a and a.strip()})


class LoginRequest(BaseModel):
    """Account login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserProfileOut(BaseModel):
    """Serialized user profile (never exposes hashed_password)."""

    model_config = ConfigDict(from_attributes=True)

    user_id: int
    email: str
    full_name: str
    city: str
    diet: DietType
    allergens: list[str]
    max_budget_paise: int | None
    max_budget_rupees: float | None
    delivery_address: str
    lat: float | None
    lng: float | None


class ProfileUpdateRequest(BaseModel):
    """Partial profile update payload."""

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    city: str | None = Field(default=None, min_length=2, max_length=80)
    diet: DietType | None = None
    allergens: list[str] | None = Field(default=None, max_length=30)
    max_budget_rupees: float | None = Field(default=None, ge=0, le=100000)
    clear_max_budget: bool = False
    delivery_address: str | None = Field(default=None, max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return sorted({a.strip().lower() for a in value if a and a.strip()})


class AuthTokenResponse(BaseModel):
    """Token response returned on signup and login."""

    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    profile: UserProfileOut

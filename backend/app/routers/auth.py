"""Authentication and user profile API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.dependencies.auth import get_current_user
from app.dependencies.db import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    UserProfileOut,
)
from app.services import auth_service

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])
profile_router = APIRouter(prefix="/profile", tags=["User Profile"])


@auth_router.post(
    "/signup",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    return auth_service.signup_user(db, payload)


@auth_router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Authenticate and receive a Bearer JWT token",
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    return auth_service.login_user(db, payload)


@profile_router.get(
    "",
    response_model=UserProfileOut,
    summary="Get the authenticated user's profile and dietary constraints",
)
def get_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileOut:
    return auth_service.get_user_profile(db, current_user)


@profile_router.put(
    "",
    response_model=UserProfileOut,
    summary="Update the authenticated user's profile, diet, allergens, budget, or address",
)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileOut:
    return auth_service.update_user_profile(db, current_user, payload)

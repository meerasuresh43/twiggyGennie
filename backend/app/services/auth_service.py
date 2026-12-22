"""Authentication and user profile business logic."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError, UnauthorizedError
from app.core.security import create_access_token, hash_password, verify_password
from app.models.order import OrderPreview
from app.models.user import User, UserProfile
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    UserProfileOut,
)
from app.services.safety_service import normalize_allergens
from app.utils.money import paise_to_rupees_float, rupees_to_paise
from app.utils.time import utc_now


def _serialize_profile(user: User, profile: UserProfile) -> UserProfileOut:
    return UserProfileOut(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        city=profile.city,
        diet=profile.diet,  # type: ignore[arg-type]
        allergens=normalize_allergens(profile.allergens),
        max_budget_paise=profile.max_budget_paise,
        max_budget_rupees=(
            paise_to_rupees_float(profile.max_budget_paise)
            if profile.max_budget_paise is not None
            else None
        ),
        delivery_address=profile.delivery_address,
        lat=profile.lat,
        lng=profile.lng,
    )


def invalidate_user_previews(db: Session, user_id: int) -> None:
    """Invalidate any unused, unexpired order previews belonging to `user_id`."""
    now = utc_now()
    previews = db.scalars(
        select(OrderPreview).where(
            (OrderPreview.user_id == user_id)
            & (OrderPreview.used_at.is_(None))
            & (OrderPreview.invalidated_at.is_(None))
        )
    ).all()
    for preview in previews:
        preview.invalidated_at = now


def signup_user(db: Session, payload: SignupRequest) -> AuthTokenResponse:
    """Register a new user account and dietary profile."""
    email_norm = payload.email.strip().lower()
    existing = db.scalar(select(User).where(func.lower(User.email) == email_norm))
    if existing is not None:
        raise ConflictError(
            "An account with this email already exists.",
            error_code="EMAIL_ALREADY_EXISTS",
        )

    user = User(
        email=email_norm,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    db.flush()

    budget_paise = (
        rupees_to_paise(payload.max_budget_rupees)
        if payload.max_budget_rupees is not None
        else None
    )
    profile = UserProfile(
        user_id=user.id,
        city=payload.city.strip(),
        diet=payload.diet,
        allergens=normalize_allergens(payload.allergens),
        max_budget_paise=budget_paise,
        delivery_address=payload.delivery_address.strip(),
        lat=payload.lat,
        lng=payload.lng,
    )
    db.add(profile)
    db.commit()
    db.refresh(user)
    db.refresh(profile)

    settings = get_settings()
    token = create_access_token(user.id, user.email)
    return AuthTokenResponse(
        access_token=token,
        expires_in_minutes=settings.jwt_access_token_expire_minutes,
        profile=_serialize_profile(user, profile),
    )


def login_user(db: Session, payload: LoginRequest) -> AuthTokenResponse:
    """Authenticate a user by email and password and issue a Bearer JWT."""
    email_norm = payload.email.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email_norm))
    if user is None or not user.is_active or not verify_password(payload.password, user.hashed_password):
        raise UnauthorizedError(
            "Invalid email or password.",
            error_code="INVALID_CREDENTIALS",
        )

    profile = get_or_create_profile(db, user)
    settings = get_settings()
    token = create_access_token(user.id, user.email)
    return AuthTokenResponse(
        access_token=token,
        expires_in_minutes=settings.jwt_access_token_expire_minutes,
        profile=_serialize_profile(user, profile),
    )


def get_or_create_profile(db: Session, user: User) -> UserProfile:
    """Return the user's profile (creating defaults if somehow absent)."""
    profile = db.get(UserProfile, user.id)
    if profile is None:
        profile = UserProfile(
            user_id=user.id,
            city="Bengaluru",
            diet="nonveg",
            allergens=[],
            delivery_address="",
        )
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


def get_user_profile(db: Session, user: User) -> UserProfileOut:
    profile = get_or_create_profile(db, user)
    return _serialize_profile(user, profile)


def update_user_profile(db: Session, user: User, payload: ProfileUpdateRequest) -> UserProfileOut:
    """Update profile fields and invalidate active previews if constraints changed."""
    profile = get_or_create_profile(db, user)
    constraints_changed = False

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.city is not None and payload.city.strip() != profile.city:
        profile.city = payload.city.strip()
        constraints_changed = True
    if payload.diet is not None and payload.diet != profile.diet:
        profile.diet = payload.diet
        constraints_changed = True
    if payload.allergens is not None:
        cleaned = normalize_allergens(payload.allergens)
        if cleaned != normalize_allergens(profile.allergens):
            profile.allergens = cleaned
            constraints_changed = True
    if payload.clear_max_budget:
        if profile.max_budget_paise is not None:
            profile.max_budget_paise = None
            constraints_changed = True
    elif payload.max_budget_rupees is not None:
        new_budget = rupees_to_paise(payload.max_budget_rupees)
        if new_budget != profile.max_budget_paise:
            profile.max_budget_paise = new_budget
            constraints_changed = True
    if payload.delivery_address is not None:
        new_addr = payload.delivery_address.strip()
        if new_addr != profile.delivery_address:
            profile.delivery_address = new_addr
            constraints_changed = True
    if payload.lat is not None:
        profile.lat = payload.lat
    if payload.lng is not None:
        profile.lng = payload.lng

    if constraints_changed:
        invalidate_user_previews(db, user.id)

    db.commit()
    db.refresh(user)
    db.refresh(profile)
    return _serialize_profile(user, profile)


def require_user_by_id(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found.", error_code="USER_NOT_FOUND")
    return user

"""Geospatial and delivery ETA utilities.

Delivery ETA follows the dataset README formula:
    ETA = prep_minutes + pickup_buffer_minutes + travel_time_minutes
where travel time is estimated from Haversine distance between the restaurant
coordinates and the user coordinates (or the city centroid when unavailable).
"""

from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0

# City centroids derived from the actual Twiggy Genie v1 dataset (see docs/dataset_analysis.md)
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.96801, 77.58710),
    "chennai": (13.06893, 80.27467),
    "delhi": (28.62248, 77.21457),
    "hyderabad": (17.38923, 78.48036),
    "mumbai": (19.05897, 72.87822),
    "pune": (18.51159, 73.87447),
}


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance between two (lat, lng) points in kilometers."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_KM * c


def resolve_user_coords(
    city: str | None,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> tuple[float, float] | None:
    """Return user (lat, lng) if supplied, otherwise fall back to city centroid."""
    if user_lat is not None and user_lng is not None:
        return (user_lat, user_lng)
    if city:
        return CITY_CENTROIDS.get(city.strip().lower())
    return None


def calculate_travel_minutes(
    rest_lat: float,
    rest_lng: float,
    user_lat: float | None = None,
    user_lng: float | None = None,
    *,
    city: str | None = None,
    speed_kmh: float = 20.0,
    pickup_buffer_minutes: int = 5,
) -> int:
    """Estimate travel + pickup handoff time in whole minutes (minimum buffer)."""
    coords = resolve_user_coords(city, user_lat, user_lng)
    if coords is None or speed_kmh <= 0:
        return pickup_buffer_minutes + 10  # Conservative fallback when city is unknown

    distance_km = haversine_km(rest_lat, rest_lng, coords[0], coords[1])
    # Multiply by 1.25 road-tortuosity factor so straight-line distance is realistic
    road_km = distance_km * 1.25
    drive_minutes = (road_km / speed_kmh) * 60.0
    return int(math.ceil(drive_minutes)) + pickup_buffer_minutes


def calculate_eta_minutes(
    prep_minutes: int,
    rest_lat: float,
    rest_lng: float,
    user_lat: float | None = None,
    user_lng: float | None = None,
    *,
    city: str | None = None,
    speed_kmh: float = 20.0,
    pickup_buffer_minutes: int = 5,
) -> int:
    """Total delivery ETA = dish prep time + estimated travel & handoff time."""
    travel = calculate_travel_minutes(
        rest_lat,
        rest_lng,
        user_lat,
        user_lng,
        city=city,
        speed_kmh=speed_kmh,
        pickup_buffer_minutes=pickup_buffer_minutes,
    )
    return max(1, int(prep_minutes) + travel)

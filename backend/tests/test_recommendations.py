from uuid import uuid4


def test_authenticated_recommendations_endpoint(client):
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": f"recommend-{uuid4().hex[:8]}@example.com",
            "password": "RecommendationTest!123",
            "full_name": "Recommendation Tester",
            "city": "Pune",
            "diet": "veg",
            "allergens": ["peanut"],
            "max_budget_rupees": 5000,
            "delivery_address": "Pune",
        },
    )
    assert signup.status_code == 201, signup.text

    token = signup.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post(
        "/api/recommendations",
        headers=headers,
        json={"limit": 5},
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["model_type"] == "content_based_nearest_neighbors"
    assert isinstance(data["items"], list)
    assert len(data["items"]) <= 5


def test_recommendations_require_authentication(client):
    response = client.post(
        "/api/recommendations",
        json={"limit": 5},
    )
    assert response.status_code in (401, 403)

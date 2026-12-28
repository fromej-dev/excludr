"""E2E integration tests for signing up, signing in and protected access."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings

settings = get_settings()
API = settings.api_prefix


@pytest.mark.e2e
def test_register_and_login_flow(client: TestClient, sign_in):
    """Sign up with a code, use the token, then sign in again with a new code."""
    email = "ada@example.org"
    token = sign_in(email, name="Ada")["access_token"]

    me = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    data = me.json()
    assert data["email"] == email
    assert data["name"] == "Ada"
    assert data["is_active"] is True
    assert data["is_superuser"] is False
    assert data["is_verified"] is True

    again = sign_in(email)["access_token"]
    same = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {again}"})
    assert same.json()["id"] == data["id"]


@pytest.mark.e2e
@pytest.mark.parametrize("header", [None, "Bearer invalid_garbage_token_12345"])
def test_protected_endpoint_needs_a_valid_token(client: TestClient, header):
    response = client.get(
        f"{API}/users/me", headers={"Authorization": header} if header else {}
    )
    assert response.status_code == 401
    assert "detail" in response.json()


@pytest.mark.e2e
@pytest.mark.parametrize(
    "body",
    [
        {"name": "No email"},
        {"email": "no-name@example.org"},
        {"email": "blank@example.org", "name": "  "},
        {"email": "not-an-email", "name": "Bad email"},
    ],
)
def test_register_invalid_data(client: TestClient, mailbox, body):
    response = client.post(f"{API}/auth/register", json=body)
    assert response.status_code == 422
    assert mailbox.messages == []

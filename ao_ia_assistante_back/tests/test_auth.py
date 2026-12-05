# tests/test_auth.py
#
# Authentification JWT : inscription, connexion, /me et protection des routes métier.
# Utilise `anon_client` (vraie vérification du jeton, sans utilisateur simulé).

import pytest
from httpx import AsyncClient

from core.security import create_access_token, decode_access_token, hash_password, verify_password

pytestmark = pytest.mark.asyncio

USER = {"email": "Alice@Example.com", "password": "motdepasse123", "full_name": "Alice"}


async def register_and_login(client: AsyncClient) -> str:
    assert (await client.post("/api/auth/register", json=USER)).status_code == 201
    response = await client.post(
        "/api/auth/login", json={"email": USER["email"], "password": USER["password"]}
    )
    assert response.status_code == 200
    return response.json()["access_token"]


# ── Fonctions de sécurité ──────────────────────────────────────────────────

def test_hash_password_is_not_plaintext_and_verifies():
    hashed = hash_password("secret-123")
    assert hashed != "secret-123"
    assert verify_password("secret-123", hashed)
    assert not verify_password("mauvais", hashed)


def test_verify_password_rejects_invalid_hash():
    assert verify_password("x", "pas-un-hash-bcrypt") is False


def test_token_roundtrip():
    token, expires_in = create_access_token("user-42", expires_minutes=5)
    assert expires_in == 300
    assert decode_access_token(token) == "user-42"


# ── Inscription ────────────────────────────────────────────────────────────

async def test_register_returns_user_without_password(anon_client: AsyncClient):
    response = await anon_client.post("/api/auth/register", json=USER)

    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "alice@example.com"  # email normalisé en minuscules
    assert data["full_name"] == "Alice"
    assert "password" not in data and "hashed_password" not in data


async def test_register_duplicate_email_returns_409(anon_client: AsyncClient):
    await anon_client.post("/api/auth/register", json=USER)
    response = await anon_client.post(
        "/api/auth/register", json={**USER, "email": "alice@example.com"}
    )
    assert response.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "pas-un-email", "password": "motdepasse123"},
        {"email": "bob@example.com", "password": "court"},
        {"password": "motdepasse123"},
    ],
)
async def test_register_invalid_payload_returns_422(anon_client: AsyncClient, payload: dict):
    response = await anon_client.post("/api/auth/register", json=payload)
    assert response.status_code == 422


# ── Connexion ──────────────────────────────────────────────────────────────

async def test_login_returns_bearer_token(anon_client: AsyncClient):
    await anon_client.post("/api/auth/register", json=USER)
    response = await anon_client.post(
        "/api/auth/login", json={"email": "alice@example.com", "password": USER["password"]}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0
    assert data["user"]["email"] == "alice@example.com"
    assert data["access_token"].count(".") == 2  # format JWT header.payload.signature


async def test_login_wrong_password_returns_401(anon_client: AsyncClient):
    await anon_client.post("/api/auth/register", json=USER)
    response = await anon_client.post(
        "/api/auth/login", json={"email": USER["email"], "password": "mauvais-mot-de-passe"}
    )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


async def test_login_unknown_email_returns_401(anon_client: AsyncClient):
    response = await anon_client.post(
        "/api/auth/login", json={"email": "inconnu@example.com", "password": "motdepasse123"}
    )
    assert response.status_code == 401


# ── /me et routes protégées ────────────────────────────────────────────────

async def test_me_with_valid_token(anon_client: AsyncClient):
    token = await register_and_login(anon_client)
    response = await anon_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["email"] == "alice@example.com"


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/api/auth/me"),
        ("GET", "/api/tenders/"),
        ("POST", "/api/tenders/"),
        ("DELETE", "/api/tenders/123"),
        ("POST", "/api/query"),
        ("POST", "/api/chat"),
    ],
)
async def test_protected_routes_without_token_return_401(anon_client: AsyncClient, method: str, url: str):
    response = await anon_client.request(method, url)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


async def test_invalid_token_returns_401(anon_client: AsyncClient):
    response = await anon_client.get(
        "/api/tenders/", headers={"Authorization": "Bearer pas.un.jeton"}
    )
    assert response.status_code == 401


async def test_expired_token_returns_401(anon_client: AsyncClient):
    await register_and_login(anon_client)
    expired, _ = create_access_token("n-importe-qui", expires_minutes=-1)
    response = await anon_client.get("/api/tenders/", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401


async def test_token_of_deleted_or_unknown_user_returns_401(anon_client: AsyncClient):
    token, _ = create_access_token("utilisateur-inexistant")
    response = await anon_client.get("/api/tenders/", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


async def test_valid_token_gives_access_to_tenders(anon_client: AsyncClient):
    token = await register_and_login(anon_client)
    headers = {"Authorization": f"Bearer {token}"}

    created = await anon_client.post(
        "/api/tenders/",
        json={"title": "AO protégé", "description": "Description suffisamment longue"},
        headers=headers,
    )
    assert created.status_code == 201

    listed = await anon_client.get("/api/tenders/", headers=headers)
    assert listed.status_code == 200
    assert [t["title"] for t in listed.json()] == ["AO protégé"]


async def test_health_stays_public(anon_client: AsyncClient):
    response = await anon_client.get("/health")
    assert response.status_code in (200, 503)

# tests/conftest.py

import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.pool import StaticPool

from api.dependencies import get_current_user
from core.database import Base, get_db
from main import app
from models.user import User

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture(scope="function")
async def db_session():
    engine = create_async_engine(
        TEST_DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


# Utilisateur simulé injecté dans `client` : les tests métier (tenders, chat, query...) ne
# testent pas l'authentification, ils l'empruntent. Elle est testée à part via `anon_client`
# (tests/test_auth.py), qui passe par la vraie vérification JWT.
FAKE_USER = User(id="test-user-id", email="test@example.com", hashed_password="x", full_name="Test")


async def _override_current_user() -> User:
    return FAKE_USER


def _asgi_client() -> AsyncClient:
    return AsyncClient(
        # FastAPI est un app ASGI 3 valide ; httpx sous-type ASGITransport.app comme un
        # callable ASGI brut, d'où le faux positif (MutableMapping vs dict).
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://test",
    )


@pytest_asyncio.fixture(scope="function")
async def anon_client(db_session: AsyncSession):
    """Client sans utilisateur simulé : l'authentification JWT s'applique réellement."""
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    async with _asgi_client() as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest_asyncio.fixture(scope="function")
async def client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = _override_current_user

    async with _asgi_client() as ac:
        yield ac

    app.dependency_overrides.clear()
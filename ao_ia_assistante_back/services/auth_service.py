# services/auth_service.py

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import create_access_token, hash_password, verify_password
from models.schemas import TokenResponse, UserCreate, UserLogin, UserResponse
from models.user import User


class AuthService:
    """Inscription, connexion et lecture des utilisateurs."""

    def __init__(self, db: AsyncSession):
        self.db = db

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().lower()

    async def get_by_email(self, email: str) -> User | None:
        result = await self.db.execute(select(User).where(User.email == self._normalize_email(email)))
        return result.scalar_one_or_none()

    async def get_by_id(self, user_id: str) -> User | None:
        return await self.db.get(User, user_id)

    async def register(self, payload: UserCreate) -> User:
        if await self.get_by_email(payload.email) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Un compte existe déjà avec cet email.")

        user = User(
            email=self._normalize_email(payload.email),
            hashed_password=hash_password(payload.password),
            full_name=payload.full_name,
        )
        self.db.add(user)
        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def login(self, payload: UserLogin) -> TokenResponse:
        user = await self.get_by_email(payload.email)
        # Même message que l'email soit inconnu ou le mot de passe faux : on ne révèle pas
        # quels comptes existent.
        if user is None or not verify_password(payload.password, user.hashed_password):
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "Email ou mot de passe incorrect.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        token, expires_in = create_access_token(user.id)
        return TokenResponse(
            access_token=token,
            expires_in=expires_in,
            user=UserResponse.model_validate(user),
        )

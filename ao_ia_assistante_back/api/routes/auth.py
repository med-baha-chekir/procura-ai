# api/routes/auth.py

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from api.dependencies import get_current_user
from core.database import get_db
from models.schemas import TokenResponse, UserCreate, UserLogin, UserResponse
from models.user import User
from services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Auth"])

DBDep = Annotated[AsyncSession, Depends(get_db)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: UserCreate, db: DBDep):
    """Crée un compte. 409 si l'email est déjà utilisé."""
    return await AuthService(db).register(payload)


@router.post("/login", response_model=TokenResponse)
async def login(payload: UserLogin, db: DBDep):
    """Vérifie email + mot de passe et retourne un jeton JWT à envoyer dans `Authorization: Bearer`."""
    return await AuthService(db).login(payload)


@router.get("/me", response_model=UserResponse)
async def me(current_user: CurrentUserDep):
    """Retourne l'utilisateur correspondant au jeton envoyé."""
    return current_user

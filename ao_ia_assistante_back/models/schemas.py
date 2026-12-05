# models/schemas.py

from pydantic import BaseModel, ConfigDict, EmailStr, Field
from typing import Optional
from enum import Enum


class TenderStatus(str, Enum):
    EN_COURS = "en_cours"
    ACTIF = "actif"
    ACHEVE = "acheve"


class TenderCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=10)
    comment: Optional[str] = Field(default=None, max_length=2000)


class TenderUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=3, max_length=200)
    description: Optional[str] = Field(default=None, min_length=10)
    status: Optional[TenderStatus] = Field(default=None)
    comment: Optional[str] = Field(default=None, max_length=2000)


class TenderFileStatus(str, Enum):
    PENDING = "pending"
    INDEXED = "indexed"
    INDEX_FAILED = "index_failed"


class TenderFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    content_type: str
    size_bytes: int
    status: TenderFileStatus


class TenderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    description: str
    status: TenderStatus
    comment: Optional[str] = Field(default=None)
    files: list[TenderFileResponse] = Field(default_factory=list)


class TenderRef(BaseModel):
    """Identité minimale d'un appel d'offre (id + titre), sans contenu.

    Fournie au LLM comme contexte de décision du chat pour détecter une ambiguïté
    réelle (plusieurs AO candidats) plutôt que d'halluciner une certitude.
    """

    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str


class IngestResponse(BaseModel):
    filename: str
    chunks_indexed: int = Field(..., ge=0)


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1)


class RetrievedChunk(BaseModel):
    content: str
    score: Optional[float] = None
    source: Optional[str] = None
    title: Optional[str] = None
    document_id: Optional[str] = None
    tender_id: Optional[str] = None


class QueryResponse(BaseModel):
    results: list[RetrievedChunk]


class ChatRequest(BaseModel):
    # conversation_id absent => nouvelle conversation (l'id généré est renvoyé dans le flux).
    conversation_id: Optional[str] = Field(default=None)
    message: str = Field(..., min_length=1)
    # tender_id connu à l'avance (ex. chat ouvert depuis la page d'un AO précis) : rattache
    # directement la conversation à cet AO au premier message, sans clarification d'identité.
    tender_id: Optional[str] = Field(default=None)


# ── Authentification ───────────────────────────────────────────────────────

class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: Optional[str] = Field(default=None, max_length=100)


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    full_name: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(..., description="Durée de validité du jeton, en secondes")
    user: UserResponse

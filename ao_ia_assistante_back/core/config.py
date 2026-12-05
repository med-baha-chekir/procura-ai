# core/config.py

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import computed_field
from functools import lru_cache


class Settings(BaseSettings):
    APP_NAME: str = "Procura API"
    DEBUG: bool = False
    # Contrôle l'exposition des endpoints de debug (ex. POST /ingest, indexation RAG isolée).
    ENVIRONMENT: Literal["development", "production"] = "production"
    BACKEND_PORT: int = 5000

    ALLOWED_ORIGINS: list[str] = ["http://localhost:5173"]

    # PostgreSQL
    POSTGRES_USER: str = "procura"
    POSTGRES_PASSWORD: str = "procura_secret"
    POSTGRES_DB: str = "procura_db"
    POSTGRES_HOST: str = "procura-postgres"
    POSTGRES_PORT: int = 5432
    POSTGRES_POOL_SIZE: int = 10
    POSTGRES_MAX_OVERFLOW: int = 20


    # MinIO
    MINIO_HOST: str = "minio"
    MINIO_PORT: int = 9000
    MINIO_ROOT_USER: str = "procura_admin"
    MINIO_ROOT_PASSWORD: str = ""
    MINIO_BUCKET_NAME: str = "procura-documents"
    MINIO_SECURE: bool = False

    MINIO_PUBLIC_HOST: str = "localhost"
    MINIO_PUBLIC_PORT: int = 9000

    MAX_UPLOAD_SIZE_MB: int = 50

    QDRANT_HOST: str = "procura_qdrant"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION_NAME: str = "tenders"

    # RAG - collection Qdrant dédiée (distincte de QDRANT_COLLECTION_NAME,
    # dont le schéma existant - vecteur dense anonyme 768d, sans sparse - est incompatible avec le mode hybride)
    QDRANT_RAG_COLLECTION_NAME: str = "rag_chunks"
    DENSE_EMBEDDING_MODEL: str = "BAAI/bge-m3"
    SPARSE_EMBEDDING_MODEL: str = "Qdrant/BM25"
    RERANKER_MODEL: str = "BAAI/bge-reranker-v2-m3"
    EMBEDDING_DEVICE: str = "cpu"

    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 150
    RETRIEVAL_TOP_K: int = 20
    RERANK_TOP_N: int = 5

    # Seuil de pertinence post-reranking : si le meilleur extrait remonté par la recherche
    # obtient un relevance_score (cross-encoder, déjà dans [0, 1]) strictement inférieur à ce
    # seuil, on ne génère PAS de réponse à partir de ces extraits (on évite d'inventer / de
    # répondre à côté). Réglable sans redéploiement de code via la variable d'environnement.
    RAG_RELEVANCE_THRESHOLD: float = 0.5

    # Ollama (génération LLM du chat conversationnel).
    # host.docker.internal : le backend tourne en conteneur, Ollama sur l'hôte (ou service compose).
    # Le modèle doit être pullé après le 1er démarrage : `ollama pull mistral` (aucun préchargement auto).
    OLLAMA_BASE_URL: str = "http://host.docker.internal:11434"
    OLLAMA_CHAT_MODEL: str = "mistral"

    # Températures d'échantillonnage, passées explicitement à Ollama (options.temperature) pour ne
    # PAS hériter du défaut serveur (0.8), qui rendait la décision non reproductible.
    #  - Décision (generate_json) : 0.0 = extraction déterministe d'un JSON structuré. Une même
    #    question doit toujours produire le même refined_query -> même embedding -> même classement.
    #  - Réponse rédigée (stream_generate) : 0.2 = factuel et stable, sans être robotiquement figé.
    DECISION_LLM_TEMPERATURE: float = 0.0
    ANSWER_LLM_TEMPERATURE: float = 0.2
    # Graine fixée pour la décision (options.seed) : déterminisme renforcé si un échantillonnage
    # résiduel subsiste malgré temperature=0. Mettre à -1 pour laisser Ollama tirer une graine.
    DECISION_LLM_SEED: int = 0

    # Authentification JWT. JWT_SECRET_KEY DOIT être surchargé par une valeur aléatoire en
    # dehors du développement (ex. `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
    JWT_SECRET_KEY: str = "dev-only-secret-change-me-please-0123456789"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    @computed_field  # type: ignore[prop-decorator]
    @property
    def DATABASE_URL(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def QDRANT_URL(self) -> str:
        return f"http://{self.QDRANT_HOST}:{self.QDRANT_PORT}"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
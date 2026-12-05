# tests/test_config.py
#
# Couvre les deux computed_field de Settings (construction des chaînes de connexion).
# Valeurs passées explicitement (priorité sur .env) pour un test déterministe.

from core.config import Settings


def test_database_url_is_built_from_postgres_settings():
    settings = Settings(
        POSTGRES_USER="u",
        POSTGRES_PASSWORD="secret",
        POSTGRES_HOST="pg",
        POSTGRES_PORT=5433,
        POSTGRES_DB="mydb",
    )
    assert settings.DATABASE_URL == "postgresql+asyncpg://u:secret@pg:5433/mydb"


def test_qdrant_url_is_built_from_qdrant_settings():
    settings = Settings(QDRANT_HOST="qdrant", QDRANT_PORT=6333)
    assert settings.QDRANT_URL == "http://qdrant:6333"


def test_ollama_settings_have_expected_defaults():
    # Défauts alignés sur .env.example (indépendants d'un éventuel .env local).
    assert Settings.model_fields["OLLAMA_BASE_URL"].default == "http://host.docker.internal:11434"
    assert Settings.model_fields["OLLAMA_CHAT_MODEL"].default == "mistral"


def test_rag_relevance_threshold_default_and_override():
    # Défaut à 0.5 (déclaré sur le champ), et surchargeable (comme le ferait la variable d'env).
    assert Settings.model_fields["RAG_RELEVANCE_THRESHOLD"].default == 0.5
    assert Settings(RAG_RELEVANCE_THRESHOLD=0.7).RAG_RELEVANCE_THRESHOLD == 0.7


def test_llm_temperature_settings_defaults_and_override():
    # Décision déterministe (0.0), réponse factuelle non figée (0.2), graine fixe (0).
    assert Settings.model_fields["DECISION_LLM_TEMPERATURE"].default == 0.0
    assert Settings.model_fields["ANSWER_LLM_TEMPERATURE"].default == 0.2
    assert Settings.model_fields["DECISION_LLM_SEED"].default == 0
    settings = Settings(DECISION_LLM_TEMPERATURE=0.05, ANSWER_LLM_TEMPERATURE=0.3, DECISION_LLM_SEED=-1)
    assert settings.DECISION_LLM_TEMPERATURE == 0.05
    assert settings.ANSWER_LLM_TEMPERATURE == 0.3
    assert settings.DECISION_LLM_SEED == -1

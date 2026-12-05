# services/conversation_store.py

from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

# Phases du cycle de vie d'une conversation :
#   clarifying -> le service pose (ou vient de poser) une question de clarification ;
#   answering  -> assez d'informations réunies, une recherche RAG + réponse a été produite.
ConversationPhase = Literal["clarifying", "answering"]

# Rôles des messages de l'historique (compatibles avec la sémantique chat des LLM).
MessageRole = Literal["user", "assistant"]


@dataclass
class ConversationState:
    """État persistable d'une conversation de chat."""

    conversation_id: str
    messages: list[dict[str, str]] = field(default_factory=list)  # {"role": ..., "content": ...}
    # Appel d'offre rattaché à la conversation. Fixé une fois identifié/clarifié, puis conservé :
    # tant qu'il est non nul, le service ne redemande pas de clarification d'identité (contexte
    # acquis pour la session) et filtre la recherche RAG dessus.
    tender_id: str | None = None
    phase: ConversationPhase = "clarifying"
    # Nombre de tours de clarification déjà émis sur cette conversation. Sert de garde-fou :
    # une confiance de décision trop faible force une clarification, MAIS au-delà d'un plafond
    # (cf. MAX_CLARIFICATION_ROUNDS), on lance la recherche malgré tout (fail-open) plutôt que
    # de boucler indéfiniment à réclamer des précisions.
    clarification_count: int = 0

    def add_message(self, role: MessageRole, content: str) -> None:
        self.messages.append({"role": role, "content": content})


@runtime_checkable
class ConversationStore(Protocol):
    """
    Interface de stockage d'état conversationnel.

    Abstraite volontairement (get/save/delete asynchrones) pour qu'une implémentation
    Postgres puisse remplacer InMemoryConversationStore plus tard sans toucher au service
    appelant (ConversationalQueryService).
    """

    async def get(self, conversation_id: str) -> ConversationState | None:
        ...

    async def save(self, state: ConversationState) -> None:
        ...

    async def delete(self, conversation_id: str) -> None:
        ...


class InMemoryConversationStore:
    """
    Implémentation en mémoire (dict), clé = conversation_id (uuid4).

    Suffisante pour un mono-process. Non partagée entre workers et volatile au redémarrage :
    à remplacer par une implémentation Postgres pour la persistance/scalabilité.
    """

    def __init__(self) -> None:
        self._states: dict[str, ConversationState] = {}

    async def get(self, conversation_id: str) -> ConversationState | None:
        return self._states.get(conversation_id)

    async def save(self, state: ConversationState) -> None:
        self._states[state.conversation_id] = state

    async def delete(self, conversation_id: str) -> None:
        self._states.pop(conversation_id, None)

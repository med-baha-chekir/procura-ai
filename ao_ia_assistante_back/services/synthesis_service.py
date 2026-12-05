# services/synthesis_service.py
#
# Génération de texte à partir de chunks RAG, déléguée à un BaseChatLLM (Ollama).
#   - stream_answer : réponse rédigée en langage naturel, en streaming (chat).

import logging
from collections.abc import AsyncIterator

from providers.base.llm import BaseChatLLM

logger = logging.getLogger(__name__)

ANSWER_PROMPT_TEMPLATE = """Tu es un assistant pour un cabinet de conseil IT. Réponds à la question ci-dessous \
en te basant STRICTEMENT sur les extraits fournis. Si l'information n'est pas présente dans les extraits, \
dis-le clairement plutôt que d'inventer une réponse.

Extraits :
{context}

Question : {question}
"""


def _format_context(chunks: list[str]) -> str:
    return "\n---\n".join(chunks)


async def stream_answer(llm: BaseChatLLM, question: str, chunks: list[str]) -> AsyncIterator[str]:
    """
    Génère une réponse en langage naturel en streaming, bornée aux chunks fournis.

    Args:
        llm: Client de génération (Ollama).
        question: Question posée par l'utilisateur.
        chunks: Contenus textuels des chunks les plus pertinents (contexte RAG).

    Yields:
        Fragments de la réponse au fur et à mesure de leur génération.

    Raises:
        OllamaUnavailableError: Échec de l'appel au service de génération.
    """
    prompt = ANSWER_PROMPT_TEMPLATE.format(context=_format_context(chunks), question=question)
    async for token in llm.stream_generate(prompt):
        yield token

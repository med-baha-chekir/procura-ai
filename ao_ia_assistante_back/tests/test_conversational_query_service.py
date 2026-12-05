# tests/test_conversational_query_service.py
#
# Tests unitaires du ConversationalQueryService. Le LLM et le pipeline RAG sont des doubles ;
# le store est l'implémentation en mémoire réelle (léger, pas de I/O). On vérifie les deux
# branches (clarification / recherche), la propagation du tender_id, la reprise d'une
# conversation existante, le repli sans résultat et l'événement d'erreur.

import logging
from collections.abc import AsyncIterator

import pytest

from models.schemas import RetrievedChunk, TenderRef
from providers.base.llm import BaseChatLLM
from providers.llm.ollama_client import OllamaUnavailableError
from services.conversation_store import ConversationState, InMemoryConversationStore
from services.conversational_query_service import (
    LOW_RELEVANCE_MESSAGE,
    MAX_CLARIFICATION_ROUNDS,
    NO_RESULTS_MESSAGE,
    ConversationalQueryService,
)

pytestmark = pytest.mark.asyncio


class FakeLLM(BaseChatLLM):
    def __init__(
        self,
        decision: dict,
        tokens: list[str] | None = None,
        stream_error: Exception | None = None,
    ) -> None:
        self._decision = decision
        self._tokens = tokens or []
        self._stream_error = stream_error
        self.available = True
        self.last_decision_prompt: str | None = None  # dernier prompt passé à generate_json

    async def ensure_available(self) -> None:
        if not self.available:
            raise OllamaUnavailableError("Ollama indisponible")

    async def generate_json(self, prompt: str) -> dict:
        self.last_decision_prompt = prompt
        return self._decision

    async def stream_generate(self, prompt: str) -> AsyncIterator[str]:
        if self._stream_error is not None:
            raise self._stream_error
        for token in self._tokens:
            yield token


class FakeRag:
    def __init__(self, chunks: list[RetrievedChunk]) -> None:
        self._chunks = chunks
        self.calls: list[tuple[str, str | None]] = []

    async def search(self, query: str, tender_id: str | None = None) -> list[RetrievedChunk]:
        self.calls.append((query, tender_id))
        return self._chunks


class FakeTenderCatalog:
    def __init__(self, tenders: list[TenderRef] | None = None) -> None:
        self._tenders = tenders or []
        self.calls = 0  # nombre d'interrogations du catalogue

    async def list_identities(self, limit: int = 50) -> list[TenderRef]:
        self.calls += 1
        return self._tenders


async def _collect(agen: AsyncIterator[dict]) -> list[dict]:
    return [event async for event in agen]


def _service(
    llm: FakeLLM,
    rag: FakeRag,
    store: InMemoryConversationStore,
    catalog: FakeTenderCatalog | None = None,
    relevance_threshold: float = 0.5,
) -> ConversationalQueryService:
    return ConversationalQueryService(
        rag, llm, store, catalog or FakeTenderCatalog(), relevance_threshold=relevance_threshold
    )


# ── branche clarification ────────────────────────────────────────────────────

async def test_clarify_asks_question_and_skips_search():
    llm = FakeLLM(decision={"action": "clarify", "question": "De quel appel d'offre parlez-vous ?"})
    rag = FakeRag(chunks=[])
    store = InMemoryConversationStore()

    events = await _collect(_service(llm, rag, store).handle_message(None, "aide-moi"))

    assert events[0]["type"] == "conversation"
    conversation_id = events[0]["conversation_id"]
    # Catalogue vide à ce tour -> pas de candidats structurés, mais la clé est toujours présente.
    assert events[1] == {
        "type": "clarification",
        "content": "De quel appel d'offre parlez-vous ?",
        "candidates": [],
    }
    assert len(events) == 2
    assert rag.calls == []  # aucune recherche lancée

    state = await store.get(conversation_id)
    assert state is not None
    assert state.phase == "clarifying"
    assert state.messages[-1] == {"role": "assistant", "content": "De quel appel d'offre parlez-vous ?"}


async def test_clarify_without_question_uses_default():
    llm = FakeLLM(decision={"action": "clarify"})  # pas de "question"
    events = await _collect(_service(llm, FakeRag([]), InMemoryConversationStore()).handle_message(None, "?"))
    assert events[1]["type"] == "clarification"
    assert events[1]["content"]  # question de repli non vide
    assert events[1]["candidates"] == []  # clé toujours présente, catalogue vide ici


# ── branche recherche ────────────────────────────────────────────────────────

async def test_search_streams_answer_then_sources_and_forwards_tender_id():
    chunks = [RetrievedChunk(content="Critère : 40 points", score=0.9, source="cctp.pdf", tender_id="t-1")]
    # tender_ref=1 -> premier AO du catalogue (_TENDERS[0] = "t-1"), résolu côté serveur.
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "critères de notation", "tender_ref": 1},
        tokens=["Le ", "critère ", "clé."],
    )
    rag = FakeRag(chunks=chunks)
    store = InMemoryConversationStore()
    catalog = FakeTenderCatalog(_TENDERS)

    # Le message référence clairement l'AO (recouvrement lexical avec "Refonte SI Mairie").
    events = await _collect(
        _service(llm, rag, store, catalog).handle_message(None, "les critères de la Refonte SI Mairie ?")
    )

    assert [event["type"] for event in events] == ["conversation", "answer", "answer", "answer", "sources"]
    answer = "".join(event["content"] for event in events if event["type"] == "answer")
    assert answer == "Le critère clé."

    # tender_id identifié -> propagé à la recherche, avec la requête reformulée.
    assert rag.calls == [("critères de notation", "t-1")]

    sources = events[-1]["sources"]
    assert sources[0]["content"] == "Critère : 40 points"
    assert sources[0]["tender_id"] == "t-1"

    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.phase == "answering"
    assert state.tender_id == "t-1"
    assert state.messages[-1] == {"role": "assistant", "content": "Le critère clé."}


async def test_malformed_decision_falls_back_to_search_with_last_message():
    # Décision vide (JSON du modèle illisible) : action absente -> repli sur recherche,
    # requête = dernier message utilisateur.
    llm = FakeLLM(decision={}, tokens=["ok"])
    rag = FakeRag(chunks=[RetrievedChunk(content="c")])

    await _collect(_service(llm, rag, InMemoryConversationStore()).handle_message(None, "cherche ça"))

    assert rag.calls == [("cherche ça", None)]


async def test_search_with_no_chunks_returns_fallback_message():
    llm = FakeLLM(decision={"action": "search", "refined_query": "q"}, tokens=["ignoré"])
    rag = FakeRag(chunks=[])  # aucun extrait

    events = await _collect(_service(llm, rag, InMemoryConversationStore()).handle_message(None, "q"))

    answer_events = [event for event in events if event["type"] == "answer"]
    assert answer_events == [{"type": "answer", "content": NO_RESULTS_MESSAGE}]
    assert events[-1] == {"type": "sources", "sources": []}


# ── état de conversation ─────────────────────────────────────────────────────

async def test_new_conversation_gets_generated_id():
    llm = FakeLLM(decision={"action": "clarify", "question": "?"})
    events = await _collect(_service(llm, FakeRag([]), InMemoryConversationStore()).handle_message(None, "x"))
    assert events[0]["conversation_id"]  # id neuf, non vide


async def test_existing_conversation_is_resumed():
    store = InMemoryConversationStore()
    existing = ConversationState(conversation_id="conv-1")
    existing.add_message("user", "premier message")
    existing.add_message("assistant", "une question ?")
    await store.save(existing)

    llm = FakeLLM(decision={"action": "search", "refined_query": "q"}, tokens=["réponse"])
    rag = FakeRag(chunks=[RetrievedChunk(content="c")])

    events = await _collect(_service(llm, rag, store).handle_message("conv-1", "ma réponse"))

    assert events[0] == {"type": "conversation", "conversation_id": "conv-1"}
    state = await store.get("conv-1")
    assert state is not None
    contents = [message["content"] for message in state.messages]
    assert "premier message" in contents  # historique conservé
    assert "ma réponse" in contents  # nouveau message ajouté


# ── robustesse : erreur de génération en cours de flux ───────────────────────

async def test_generation_error_after_stream_open_emits_error_event():
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "q"},
        stream_error=OllamaUnavailableError("Ollama tombé en pleine génération"),
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c")])

    events = await _collect(_service(llm, rag, InMemoryConversationStore()).handle_message(None, "q"))

    assert events[0]["type"] == "conversation"
    assert events[-1] == {"type": "error", "content": "Ollama tombé en pleine génération"}


# ── contexte des tenders : détection d'ambiguïté vs recherche ciblée ──────────

_TENDERS = [
    TenderRef(id="t-1", title="Refonte SI Mairie"),
    TenderRef(id="t-2", title="Hébergement Cloud Région"),
]


async def test_ambiguous_message_with_multiple_tenders_triggers_clarification():
    # (a) Question ambiguë + plusieurs tenders : le catalogue est fourni au LLM, qui demande
    # une clarification citant les titres candidats ; aucune recherche n'est lancée.
    catalog = FakeTenderCatalog(_TENDERS)
    clarification = "Parlez-vous de « Refonte SI Mairie » ou de « Hébergement Cloud Région » ?"
    llm = FakeLLM(decision={"action": "clarify", "question": clarification})
    rag = FakeRag(chunks=[])
    store = InMemoryConversationStore()

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message(None, "Quel est le budget prévu ?")
    )

    # La clarification embarque les AO candidats structurés (id + titre) issus du catalogue de ce
    # tour, pour des boutons cliquables côté frontend (plus de parsing du texte libre).
    assert events[1] == {
        "type": "clarification",
        "content": clarification,
        "candidates": [
            {"id": "t-1", "title": "Refonte SI Mairie"},
            {"id": "t-2", "title": "Hébergement Cloud Région"},
        ],
    }
    assert rag.calls == []  # pas de recherche sur une question ambiguë

    # Le catalogue a bien été interrogé et ses TITRES (liste numérotée) injectés dans le prompt.
    # Les UUID ne sont volontairement PAS exposés au modèle (il choisit par numéro).
    assert catalog.calls == 1
    assert llm.last_decision_prompt is not None
    assert "Refonte SI Mairie" in llm.last_decision_prompt
    assert "Hébergement Cloud Région" in llm.last_decision_prompt
    assert "1. Refonte SI Mairie" in llm.last_decision_prompt  # numérotation présentée au modèle
    assert "t-1" not in llm.last_decision_prompt and "t-2" not in llm.last_decision_prompt

    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.tender_id is None  # non résolu tant que l'utilisateur n'a pas précisé


async def test_unique_tender_reference_searches_directly_with_tender_id():
    # (b) Référence/titre unique : le LLM rattache la question à un seul AO et lance la recherche
    # filtrée sur son tender_id, sans clarification.
    catalog = FakeTenderCatalog(_TENDERS)
    # Le modèle choisit le NUMÉRO 1 (Refonte SI Mairie) ; le serveur le mappe à l'id "t-1".
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "budget de la refonte SI", "tender_ref": 1},
        tokens=["120", "k€"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="Budget: 120k€", tender_id="t-1")])
    store = InMemoryConversationStore()

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message(None, "Quel budget pour la Refonte SI Mairie ?")
    )

    assert not any(event["type"] == "clarification" for event in events)
    assert rag.calls == [("budget de la refonte SI", "t-1")]

    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.tender_id == "t-1"  # rattachement mémorisé


async def test_established_tender_id_skips_clarification_on_following_turns():
    # (c) tender_id déjà fixé lors d'un tour précédent : pas de nouvelle clarification d'identité,
    # catalogue NON réinterrogé, et la recherche reste filtrée sur l'AO établi.
    store = InMemoryConversationStore()
    existing = ConversationState(conversation_id="conv-1", tender_id="t-1")
    existing.add_message("user", "Quel budget pour la Refonte SI Mairie ?")
    existing.add_message("assistant", "120k€")
    await store.save(existing)

    catalog = FakeTenderCatalog(_TENDERS)
    # Le modèle ne renvoie pas de tender_ref ce tour-ci : le tender de l'état doit être conservé.
    llm = FakeLLM(decision={"action": "search", "refined_query": "délais du projet"}, tokens=["3 mois"])
    rag = FakeRag(chunks=[RetrievedChunk(content="Délai: 3 mois", tender_id="t-1")])

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message("conv-1", "et les délais ?")
    )

    assert not any(event["type"] == "clarification" for event in events)
    # Le catalogue est désormais interrogé même AO fixé (détection d'une éventuelle bascule vers un
    # autre AO). Ici le suivi reste sur le même sujet -> AO conservé, aucune clarification.
    assert catalog.calls == 1
    assert rag.calls == [("délais du projet", "t-1")]  # filtre conservé sur l'AO fixé

    # Le prompt signale le contexte acquis (et propose le catalogue pour une bascule éventuelle).
    assert llm.last_decision_prompt is not None
    assert "déjà été identifié et fixé" in llm.last_decision_prompt

    state = await store.get("conv-1")
    assert state is not None
    assert state.tender_id == "t-1"


async def test_preset_tender_id_searches_directly_without_catalog_or_clarification():
    # (d) tender_id fourni explicitement dès le premier message (chat ouvert depuis la page d'un
    # AO) : l'AO est acquis d'emblée. Le catalogue n'est PAS interrogé, aucune clarification
    # d'identité n'est posée, et la recherche est filtrée directement sur ce tender.
    catalog = FakeTenderCatalog(_TENDERS)
    # Le modèle ne renvoie pas de tender_ref : le tender pré-fixé doit être utilisé tel quel.
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "budget de la refonte SI"},
        tokens=["120", "k€"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="Budget: 120k€", tender_id="t-2")])
    store = InMemoryConversationStore()

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message(
            None, "Quel est le budget prévu ?", tender_id="t-2"
        )
    )

    assert not any(event["type"] == "clarification" for event in events)
    # Catalogue interrogé même avec un AO pré-fixé (pour détecter une bascule) ; ici pas de bascule.
    assert catalog.calls == 1
    assert rag.calls == [("budget de la refonte SI", "t-2")]  # filtre appliqué au tender fourni

    # Le prompt de décision signale un contexte acquis (et propose le catalogue pour une bascule).
    assert llm.last_decision_prompt is not None
    assert "déjà été identifié et fixé" in llm.last_decision_prompt

    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.tender_id == "t-2"  # rattachement mémorisé pour la session


async def test_single_tender_searches_without_useless_clarification():
    # (5) Cas mono-tender (comportement actuel) : recherche directe filtrée, aucune clarification
    # inutile. Le catalogue mono-élément est bien transmis au LLM.
    catalog = FakeTenderCatalog([TenderRef(id="only-1", title="Unique AO")])
    # Un seul AO -> le modèle renvoie le numéro 1, mappé à "only-1" côté serveur.
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "budget", "tender_ref": 1},
        tokens=["ok"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c", tender_id="only-1")])
    store = InMemoryConversationStore()

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message(None, "Quel est le budget prévu ?")
    )

    assert not any(event["type"] == "clarification" for event in events)
    assert rag.calls == [("budget", "only-1")]
    assert catalog.calls == 1
    assert llm.last_decision_prompt is not None
    assert "1. Unique AO" in llm.last_decision_prompt  # titre numéroté, sans UUID


# ── régression : précision après clarification -> bon tender (bug vidéosurveillance) ──────────

async def test_precision_after_clarification_resolves_to_the_user_named_tender():
    # Reproduit exactement le bug observé en 2 tours, avec des titres distincts :
    #   Tour 1 (ambigu)  -> clarification, AUCUN tender verrouillé (même si le modèle suggère un ref).
    #   Tour 2 (précis)  -> le tender_id final DOIT être celui du titre nommé par l'utilisateur.
    tenders = [
        TenderRef(id="992c80b1-teletravail", title="Politique télétravail NovaTech"),
        TenderRef(id="86f71718-videosurveillance", title="Projet vidéosurveillance"),
        TenderRef(id="dzadza-id", title="projet dzadza"),
    ]
    catalog = FakeTenderCatalog(tenders)
    store = InMemoryConversationStore()

    # Tour 1 : question ambiguë. On simule un modèle qui renvoie un tender_ref PARASITE (1 =
    # télétravail) tout en demandant une clarification : il ne doit surtout PAS être verrouillé.
    llm1 = FakeLLM(decision={
        "action": "clarify",
        "question": "Parlez-vous de « Politique télétravail NovaTech », « Projet vidéosurveillance » "
                    "ou « projet dzadza » ?",
        "tender_ref": 1,
    })
    events1 = await _collect(
        _service(llm1, FakeRag([]), store, catalog).handle_message(None, "Quel est le budget prevu ?")
    )
    conversation_id = events1[0]["conversation_id"]
    assert events1[1]["type"] == "clarification"
    # Les candidats structurés reprennent tout le catalogue de ce tour (id + titre), dans l'ordre.
    assert events1[1]["candidates"] == [
        {"id": "992c80b1-teletravail", "title": "Politique télétravail NovaTech"},
        {"id": "86f71718-videosurveillance", "title": "Projet vidéosurveillance"},
        {"id": "dzadza-id", "title": "projet dzadza"},
    ]

    state1 = await store.get(conversation_id)
    assert state1 is not None
    assert state1.tender_id is None  # PAS de tender verrouillé pendant la clarification

    # Tour 2 : l'utilisateur précise « vidéosurveillance » -> le modèle choisit le numéro 2.
    llm2 = FakeLLM(
        decision={"action": "search", "refined_query": "budget projet vidéosurveillance", "tender_ref": 2},
        tokens=["Le ", "budget..."],
    )
    rag2 = FakeRag(chunks=[RetrievedChunk(content="Budget: 250k€", tender_id="86f71718-videosurveillance")])
    events2 = await _collect(
        _service(llm2, rag2, store, catalog).handle_message(
            conversation_id, "le budget de l'appel d'offre vidéosurveillance"
        )
    )

    # Le filtre pointe bien sur vidéosurveillance, PAS sur télétravail.
    assert rag2.calls == [("budget projet vidéosurveillance", "86f71718-videosurveillance")]
    assert not any(event["type"] == "clarification" for event in events2)

    state2 = await store.get(conversation_id)
    assert state2 is not None
    assert state2.tender_id == "86f71718-videosurveillance"


async def test_composite_message_embedding_tender_title_resolves_without_reclarifying():
    # Régression (bug du clic sur un bouton candidat) : après une clarification, le message peut
    # arriver enrobé de texte, le titre entre apostrophes — ex. observé :
    #   "Pour l'appel d'offre 'X', pouvez-vous me donner les informations sur le budget prévu ?"
    # Le service est agnostique à la formulation : dès que le LLM renvoie un tender_ref valide, il
    # résout et lance la recherche filtrée, sans repartir en clarification (pas de boucle).
    catalog = FakeTenderCatalog(_TENDERS)  # t-1 Refonte SI Mairie, t-2 Hébergement Cloud Région
    store = InMemoryConversationStore()
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "budget refonte SI mairie", "tender_ref": 1},
        tokens=["120k€"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="Budget: 120k€", tender_id="t-1")])

    composite = "Pour l'appel d'offre 'Refonte SI Mairie', pouvez-vous me donner le budget prévu ?"
    events = await _collect(_service(llm, rag, store, catalog).handle_message(None, composite))

    assert not any(event["type"] == "clarification" for event in events)  # pas de re-clarification
    assert rag.calls == [("budget refonte SI mairie", "t-1")]  # résolu et filtré sur le bon AO

    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.tender_id == "t-1"

    # Défense en profondeur côté décision : le prompt instruit de reconnaître un titre AU MILIEU
    # d'une phrase, et le message composite (titre entre apostrophes) est bien transmis au modèle.
    assert llm.last_decision_prompt is not None
    assert "au milieu" in llm.last_decision_prompt.lower()
    assert composite in llm.last_decision_prompt


async def test_out_of_range_invalid_tender_ref_on_ambiguous_catalog_triggers_clarification():
    # Numéro hors bornes/illisible sur un catalogue AMBIGU (>= 2 AO) : aucun tender fiable rattaché
    # -> on NE lance PAS de recherche (ni filtrée sur un mauvais AO, ni non filtrée trompeuse), on
    # force une clarification (premier tour, aucun risque de boucle).
    catalog = FakeTenderCatalog(_TENDERS)  # 2 AO -> seuls les numéros 1 et 2 sont valides
    llm = FakeLLM(decision={"action": "search", "refined_query": "q", "tender_ref": 9}, tokens=["ok"])
    rag = FakeRag(chunks=[RetrievedChunk(content="c")])
    store = InMemoryConversationStore()

    events = await _collect(_service(llm, rag, store, catalog).handle_message(None, "q"))

    assert any(event["type"] == "clarification" for event in events)  # clarification forcée
    assert rag.calls == []  # AUCUNE recherche lancée
    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.tender_id is None
    assert state.clarification_count == 1


# ── Régression : mapping numéro -> tender_id cohérent à TOUTES les positions ──

async def test_numbered_list_and_resolution_agree_for_every_position():
    # Bug rapporté : un numéro du MILIEU (6) résolvait vers le mauvais AO. On construit 7 AO
    # distincts et on vérifie, pour CHAQUE position (pas seulement extrêmes), que le numéro affiché
    # dans le prompt correspond exactement à l'id résolu côté serveur (prompt et résolution issus
    # de la MÊME numérotation source).
    tenders = [
        TenderRef(id="id-teletravail", title="Politique télétravail NovaTech"),
        TenderRef(id="id-videosurveillance", title="Projet vidéosurveillance"),
        TenderRef(id="id-cloud", title="Hébergement Cloud Région"),
        TenderRef(id="id-si", title="Refonte SI Mairie"),
        TenderRef(id="id-mobile", title="AO application mobile"),
        TenderRef(id="id-restauration", title="AO restauration collective hôpital"),
        TenderRef(id="id-voirie", title="Marché voirie communale"),
    ]

    prompt = ConversationalQueryService._build_decision_prompt(
        ConversationState(conversation_id="c"), tenders
    )
    # Liste numérotée 1-based, dans l'ordre exact des tenders fournis.
    for number, tender in enumerate(tenders, start=1):
        assert f"{number}. {tender.title}" in prompt

    # Chaque numéro (int ET chaîne) résout vers l'id du BON titre — le test qui aurait attrapé le bug.
    for number, tender in enumerate(tenders, start=1):
        assert ConversationalQueryService._resolve_tender_ref(number, tenders) == tender.id
        assert ConversationalQueryService._resolve_tender_ref(str(number), tenders) == tender.id

    # Cas précis du bug : le 6 doit résoudre vers "restauration", jamais "télétravail" (position 1).
    assert ConversationalQueryService._resolve_tender_ref(6, tenders) == "id-restauration"


async def test_resolve_tender_ref_rejects_out_of_range_and_invalid_values():
    # Défense du résolveur : hors bornes, bool, non-numérique, None, liste vide -> None (jamais
    # de correspondance approximative ou d'index erroné).
    tenders = [TenderRef(id="a", title="A"), TenderRef(id="b", title="B")]
    resolve = ConversationalQueryService._resolve_tender_ref
    assert resolve(0, tenders) is None          # < 1
    assert resolve(3, tenders) is None          # > len
    assert resolve(True, tenders) is None       # bool exclu (True -> 1 serait trompeur)
    assert resolve("x", tenders) is None        # non numérique
    assert resolve(None, tenders) is None        # absent
    assert resolve(1, []) is None               # liste vide : aucun index valide


# ── Régression : résolution par TITRE prioritaire sur un numéro mal compté par le LLM ──

_SEVEN_TENDERS = [
    TenderRef(id="id-teletravail", title="Politique télétravail NovaTech"),
    TenderRef(id="id-videosurveillance", title="Projet vidéosurveillance"),
    TenderRef(id="id-cloud", title="Hébergement Cloud Région"),
    TenderRef(id="id-si", title="Refonte SI Mairie"),
    TenderRef(id="id-mobile", title="AO application mobile"),
    TenderRef(id="id-charte", title="Charte télétravail agents"),
    TenderRef(id="id-restauration", title="AO restauration collective hôpital"),
]


async def test_title_hint_wins_over_wrong_number():
    # Cas de bug réel : le LLM comprend le sujet (bon titre, item 7) mais compte mal et renvoie le
    # numéro 6 (un autre AO). La résolution doit se fier au TITRE, pas au numéro erroné.
    decision = {
        "action": "search",
        "refined_query": "nombre repas patients restauration collective hopital",
        "tender_ref": "6",  # MAUVAIS numéro
        "tender_title_hint": "AO restauration collective hopital",  # BON titre (accent en moins)
    }
    # user_text référence bien l'AO (mots "restauration/collective/hopital") -> garde-fou satisfait.
    user_text = "combien de repas patients pour la restauration collective de l'hopital ? " + decision["refined_query"]
    resolved = ConversationalQueryService._resolve_tender(decision, _SEVEN_TENDERS, user_text)
    assert resolved == "id-restauration"  # le titre l'emporte
    # Preuve que le numéro 6 aurait donné un AO différent (le bug) :
    assert ConversationalQueryService._resolve_tender_ref(6, _SEVEN_TENDERS) == "id-charte"


async def test_title_resolution_filters_search_end_to_end():
    # Bout en bout : malgré tender_ref=6, la recherche RAG doit être filtrée sur l'AO du TITRE.
    catalog = FakeTenderCatalog(_SEVEN_TENDERS)
    llm = FakeLLM(
        decision={
            "action": "search",
            "refined_query": "nombre repas patients",
            "tender_ref": "6",
            "tender_title_hint": "AO restauration collective hôpital",
            "confidence": 95,
        },
        tokens=["ok"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9, tender_id="id-restauration")])
    store = InMemoryConversationStore()

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message(
            None, "combien de repas patients par jour pour la restauration collective de l'hôpital ?"
        )
    )

    assert rag.calls == [("nombre repas patients", "id-restauration")]  # filtré sur le BON AO
    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.tender_id == "id-restauration"


async def test_number_fallback_when_title_hint_absent():
    # Sans tender_title_hint, on retombe sur le numéro — qui résout correctement quand la demande
    # référence bien l'AO (recouvrement lexical présent).
    decision = {"action": "search", "tender_ref": 2}
    user_text = "budget projet vidéosurveillance"  # référence l'AO n°2
    assert ConversationalQueryService._resolve_tender(decision, _SEVEN_TENDERS, user_text) == "id-videosurveillance"


async def test_number_fallback_when_title_hint_too_weak():
    # Titre-indice sans rapport (sous le seuil) -> repli sur le numéro, qui résout car la demande
    # référence l'AO correspondant.
    decision = {"action": "search", "tender_ref": 3, "tender_title_hint": "zzz absent xyz"}
    user_text = "hébergement cloud région budget"  # référence l'AO n°3
    assert ConversationalQueryService._resolve_tender(decision, _SEVEN_TENDERS, user_text) == "id-cloud"


async def test_number_fallback_rejected_when_no_lexical_overlap():
    # Garde-fou étendu au NUMÉRO : un tender_ref valide mais sans aucun mot commun avec la demande
    # (numéro halluciné sur une question générale) n'est PAS retenu -> non résolu.
    decision = {"action": "search", "refined_query": "date limite remise des offres", "tender_ref": 1}
    user_text = "Quelle est la date limite de remise des offres ? date limite remise des offres"
    assert ConversationalQueryService._resolve_tender(decision, _SEVEN_TENDERS, user_text) is None


async def test_no_resolution_when_neither_title_nor_number_reliable():
    # Ni titre fiable, ni numéro valide -> aucune résolution forcée (None), pas de choix hasardeux.
    decision = {"action": "search", "tender_ref": 99, "tender_title_hint": "sujet totalement absent qwerty"}
    assert ConversationalQueryService._resolve_tender(decision, _SEVEN_TENDERS, "peu importe") is None


async def test_hallucinated_title_hint_without_lexical_overlap_is_rejected():
    # Régression : question GÉNÉRALE ("budget total") sans AO nommé. Le LLM hallucine un
    # tender_title_hint qui matche PARFAITEMENT un titre du catalogue ("AO application mobile") —
    # mais la demande ne partage AUCUN mot significatif avec ce titre. Le garde-fou lexical doit
    # rejeter ce hint (pas de résolution hasardeuse), même si son score de similarité est ~1.0.
    decision = {
        "action": "search",
        "refined_query": "budget total",
        "tender_title_hint": "AO application mobile livraisons",  # halluciné, matche id-mobile
    }
    user_text = "Quel est le budget total ? budget total"
    assert ConversationalQueryService._resolve_tender(decision, _SEVEN_TENDERS, user_text) is None


async def test_hallucinated_hint_and_number_trigger_clarification_end_to_end():
    # Cas de bug complet : question GÉNÉRALE ("budget total"), le LLM hallucine À LA FOIS un
    # tender_title_hint (rejeté par le garde-fou titre) ET un tender_ref plausible (rejeté par le
    # garde-fou numéro). Aucun AO fiable + catalogue ambigu -> le système NE filtre PAS sur un AO au
    # hasard, NE lance PAS non plus de recherche non filtrée (tout aussi trompeuse), mais force une
    # CLARIFICATION listant les AO.
    catalog = FakeTenderCatalog(_SEVEN_TENDERS)
    llm = FakeLLM(
        decision={
            "action": "search",
            "refined_query": "budget total",
            "tender_title_hint": "AO application mobile",  # halluciné
            "tender_ref": 1,  # halluciné (id-teletravail, sans lien avec "budget total")
            "confidence": 100,
        },
        tokens=["ok"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9)])
    store = InMemoryConversationStore()

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message(None, "Quel est le budget total ?")
    )

    clarifications = [event for event in events if event["type"] == "clarification"]
    assert len(clarifications) == 1  # clarification forcée
    assert rag.calls == []  # NI recherche filtrée, NI recherche non filtrée
    # La question de clarification liste les AO disponibles (Cas B1).
    assert "AO application mobile" in clarifications[0]["content"]
    assert len(clarifications[0]["candidates"]) == len(_SEVEN_TENDERS)  # candidats structurés
    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.tender_id is None  # aucun AO verrouillé


async def test_decision_prompt_forbids_inventing_title_for_general_question():
    # Le prompt doit interdire d'inventer un tender_title_hint et fournir le few-shot du cas
    # "question sans AO identifiable" (budget total -> clarify).
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "q", "tender_title_hint": "x", "confidence": 90},
        tokens=["ok"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9)])

    await _collect(_service(llm, rag, InMemoryConversationStore()).handle_message(None, "q"))

    prompt = llm.last_decision_prompt
    assert prompt is not None
    lowered = prompt.lower()
    assert "n'invente jamais un titre" in lowered  # règle anti-hallucination
    assert "sans appel d'offre identifiable" in lowered  # section few-shot dédiée
    assert "quel est le budget total" in lowered  # exemple concret du cas ambigu


# ── Priorité recherche : ne pas reclarifier quand l'AO est déjà résolu avec confiance ──

_CLARIFY_TENDERS = [
    TenderRef(id="id-si", title="Refonte SI Mairie"),
    TenderRef(id="id-cloud", title="Hébergement Cloud Région"),
    TenderRef(id="id-nettoyage", title="AO nettoyage locaux industriels"),
]


async def test_clarify_forced_to_search_when_ao_resolved_with_high_confidence():
    # Bug reproduit : après un 1er tour de clarification, l'utilisateur précise l'AO. Le LLM renvoie
    # ENCORE action="clarify" (reconfirmation inutile) alors que tender_ref=3 se résout parfaitement
    # (recouvrement lexical) et confidence=90. Le service doit FORCER la recherche, pas reclarifier.
    catalog = FakeTenderCatalog(_CLARIFY_TENDERS)
    llm = FakeLLM(
        decision={
            "action": "clarify",
            "question": "Vous parlez bien du nombre de lots ?",  # reconfirmation superflue
            "refined_query": "nombre lots nettoyage locaux industriels",
            "tender_ref": 3,  # -> id-nettoyage
            "confidence": 90,
        },
        tokens=["3 ", "lots."],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="3 lots", score=0.9, tender_id="id-nettoyage")])
    store = InMemoryConversationStore()

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message(None, "le nettoyage des locaux industriels")
    )

    assert not any(event["type"] == "clarification" for event in events)  # PAS de reclarification
    assert rag.calls == [("nombre lots nettoyage locaux industriels", "id-nettoyage")]  # recherche filtrée
    answer = "".join(event["content"] for event in events if event["type"] == "answer")
    assert answer == "3 lots."
    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.tender_id == "id-nettoyage"


async def test_clarify_preserved_when_resolution_fails():
    # Non-régression : clarification légitime (catalogue ambigu, aucun AO résolu — pas de
    # tender_ref/hint) -> toujours honorée, même avec confidence élevée.
    catalog = FakeTenderCatalog(_CLARIFY_TENDERS)
    llm = FakeLLM(
        decision={"action": "clarify", "question": "De quel appel d'offre parlez-vous ?", "confidence": 90},
        tokens=["ne doit pas être streamé"],
    )
    rag = FakeRag(chunks=[])
    store = InMemoryConversationStore()

    events = await _collect(_service(llm, rag, store, catalog).handle_message(None, "Combien de lots ?"))

    assert any(event["type"] == "clarification" for event in events)  # clarification honorée
    assert rag.calls == []  # aucune recherche lancée
    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.tender_id is None


async def test_clarify_preserved_when_resolved_but_low_confidence():
    # Comportement documenté : AO résolu (tender_ref valide + recouvrement) MAIS confidence < 70 ->
    # on GARDE la clarification. La confiance insuffisante reste un signal légitime d'incertitude :
    # on ne force pas la recherche dans ce cas.
    catalog = FakeTenderCatalog(_CLARIFY_TENDERS)
    llm = FakeLLM(
        decision={
            "action": "clarify",
            "question": "Vous parlez du nettoyage ?",
            "refined_query": "nombre lots nettoyage locaux industriels",
            "tender_ref": 3,  # -> id-nettoyage, résoluble
            "confidence": 40,  # < 70
        },
        tokens=["ne doit pas être streamé"],
    )
    rag = FakeRag(chunks=[])
    store = InMemoryConversationStore()

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message(None, "le nettoyage des locaux industriels")
    )

    assert any(event["type"] == "clarification" for event in events)  # confiance basse -> clarify conservé
    assert rag.calls == []
    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.tender_id is None  # pas verrouillé pendant la clarification


# ── Objectif 1 : boucle de clarification pilotée par le score de confiance ────

async def test_low_confidence_forces_clarification_even_on_search_action():
    # Le modèle a choisi "search" mais avec une confiance < 70 : le service traite malgré tout la
    # demande comme une clarification (aucune recherche lancée) et incrémente le compteur de tours.
    catalog = FakeTenderCatalog(_TENDERS)
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "q", "tender_ref": 1, "confidence": 45},
        tokens=["ne doit pas être streamé"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9)])
    store = InMemoryConversationStore()

    events = await _collect(_service(llm, rag, store, catalog).handle_message(None, "budget ?"))

    assert events[1]["type"] == "clarification"
    # Les candidats structurés du catalogue sont proposés pour lever l'ambiguïté.
    assert events[1]["candidates"] == [
        {"id": "t-1", "title": "Refonte SI Mairie"},
        {"id": "t-2", "title": "Hébergement Cloud Région"},
    ]
    assert rag.calls == []  # confiance faible -> pas de recherche
    assert not any(event["type"] == "answer" for event in events)

    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.clarification_count == 1
    assert state.tender_id is None  # aucun AO verrouillé pendant la clarification


async def test_low_confidence_fails_open_after_max_rounds():
    # Après MAX_CLARIFICATION_ROUNDS tours de clarification, une confiance faible NE bloque plus :
    # on lance la recherche malgré tout (fail-open).
    store = InMemoryConversationStore()
    existing = ConversationState(conversation_id="conv-x", clarification_count=MAX_CLARIFICATION_ROUNDS)
    existing.add_message("user", "message précédent")
    await store.save(existing)

    llm = FakeLLM(
        decision={"action": "search", "refined_query": "q affinée", "confidence": 10},
        tokens=["réponse"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9)])

    events = await _collect(_service(llm, rag, store).handle_message("conv-x", "encore ?"))

    assert not any(event["type"] == "clarification" for event in events)
    assert rag.calls == [("q affinée", None)]  # recherche bien lancée malgré la confiance faible
    answer = "".join(event["content"] for event in events if event["type"] == "answer")
    assert answer == "réponse"


async def test_high_confidence_search_proceeds_normally():
    # Confiance >= 70 sur une décision "search" : comportement nominal, recherche + réponse.
    catalog = FakeTenderCatalog(_TENDERS)
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "budget", "tender_ref": 1, "confidence": 95},
        tokens=["ok"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9, tender_id="t-1")])
    store = InMemoryConversationStore()

    events = await _collect(_service(llm, rag, store, catalog).handle_message(None, "budget refonte ?"))

    assert not any(event["type"] == "clarification" for event in events)
    assert rag.calls == [("budget", "t-1")]

    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.clarification_count == 0  # aucune clarification


async def test_missing_confidence_does_not_force_clarification():
    # Rétrocompatibilité : sans champ "confidence", on ne force pas la clarification (fail-open).
    llm = FakeLLM(decision={"action": "search", "refined_query": "q"}, tokens=["ok"])
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9)])
    store = InMemoryConversationStore()

    events = await _collect(_service(llm, rag, store).handle_message(None, "q"))

    assert not any(event["type"] == "clarification" for event in events)
    assert rag.calls == [("q", None)]


async def test_explicit_clarification_increments_counter():
    # Une clarification explicite du modèle incrémente aussi le compteur (budget partagé).
    llm = FakeLLM(decision={"action": "clarify", "question": "Lequel ?", "confidence": 90})
    store = InMemoryConversationStore()

    events = await _collect(_service(llm, FakeRag([]), store).handle_message(None, "aide"))

    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.clarification_count == 1


# ── Objectif 2 : seuil de pertinence post-retrieval ──────────────────────────

async def test_low_relevance_best_chunk_skips_generation():
    # Meilleur extrait sous le seuil (0.3 < 0.5) : aucune réponse générée à partir des extraits,
    # message d'information clair, et sources NON exposées (extraits jugés hors sujet).
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "q", "confidence": 90},
        tokens=["ne doit pas apparaître"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="hors sujet", score=0.3, tender_id="t-1")])
    store = InMemoryConversationStore()

    events = await _collect(_service(llm, rag, store).handle_message(None, "q"))

    answer_events = [event for event in events if event["type"] == "answer"]
    assert answer_events == [{"type": "answer", "content": LOW_RELEVANCE_MESSAGE}]
    assert events[-1] == {"type": "sources", "sources": []}  # pas de sources trompeuses

    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.messages[-1] == {"role": "assistant", "content": LOW_RELEVANCE_MESSAGE}


async def test_relevant_best_chunk_generates_answer():
    # Meilleur extrait au-dessus du seuil (0.8 >= 0.5) : réponse générée normalement, sources émises.
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "q", "confidence": 90},
        tokens=["La ", "réponse."],
    )
    chunks = [RetrievedChunk(content="pertinent", score=0.8, tender_id="t-1")]
    rag = FakeRag(chunks=chunks)
    store = InMemoryConversationStore()

    events = await _collect(_service(llm, rag, store).handle_message(None, "q"))

    answer = "".join(event["content"] for event in events if event["type"] == "answer")
    assert answer == "La réponse."
    assert events[-1]["sources"][0]["content"] == "pertinent"


async def test_relevance_threshold_is_configurable():
    # Seuil relevé à 0.9 : un extrait à 0.8 devient insuffisant (alors qu'il passerait au défaut).
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "q", "confidence": 90},
        tokens=["ignoré"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.8)])
    store = InMemoryConversationStore()

    events = await _collect(
        _service(llm, rag, store, relevance_threshold=0.9).handle_message(None, "q")
    )

    answer_events = [event for event in events if event["type"] == "answer"]
    assert answer_events == [{"type": "answer", "content": LOW_RELEVANCE_MESSAGE}]


async def test_none_score_does_not_block_generation():
    # score None (double de test qui ne renseigne pas relevance_score) : on ne bloque pas (fail-open).
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "q", "confidence": 90},
        tokens=["ok"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c")])  # score par défaut = None
    store = InMemoryConversationStore()

    events = await _collect(_service(llm, rag, store).handle_message(None, "q"))

    answer = "".join(event["content"] for event in events if event["type"] == "answer")
    assert answer == "ok"


# ── Régression : AO fixé + confiance basse ne doit PAS forcer une clarification ────

async def test_fixed_tender_low_confidence_still_searches_factual_question():
    # Reproduit le bug : AO déjà fixé (bouton « Discuter de cet AO » -> tender_id pré-rattaché au
    # 1er message), question factuelle simple dont la réponse est dans le document mais que le LLM
    # ne connaît pas a priori. Le modèle renvoie une confiance BASSE parce qu'il ignore la réponse.
    # Correctif : l'AO étant connu, aucune ambiguïté d'identité -> confiance forcée à 100 côté
    # serveur, donc PAS de clarification absurde ; la recherche RAG est bien lancée.
    store = InMemoryConversationStore()
    llm = FakeLLM(
        decision={
            "action": "search",
            "refined_query": "maître d'ouvrage rénovation bâtiment siège",
            "confidence": 20,
        },
        tokens=["La ", "MOA ", "est X."],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="MOA: Ville de X", score=0.8, tender_id="t-fixed")])

    events = await _collect(
        _service(llm, rag, store).handle_message(
            None, "Qui est le maître d'ouvrage ?", tender_id="t-fixed"
        )
    )

    assert not any(event["type"] == "clarification" for event in events)  # pas de clarification
    assert rag.calls == [("maître d'ouvrage rénovation bâtiment siège", "t-fixed")]  # RAG invoqué
    answer = "".join(event["content"] for event in events if event["type"] == "answer")
    assert answer == "La MOA est X."

    state = await store.get(events[0]["conversation_id"])
    assert state is not None
    assert state.clarification_count == 0  # aucun tour de clarification consommé


async def test_fixed_tender_low_confidence_via_resolved_previous_turn_also_searches():
    # Variante : le tender_id a été résolu à un tour précédent (pas via preset). Même garantie :
    # une confiance basse ne redéclenche pas de clarification puisque l'AO est acquis.
    store = InMemoryConversationStore()
    existing = ConversationState(conversation_id="conv-r", tender_id="t-1")
    existing.add_message("user", "Refonte SI Mairie : le budget ?")
    existing.add_message("assistant", "120k€")
    await store.save(existing)

    llm = FakeLLM(
        decision={"action": "search", "refined_query": "délais du projet", "confidence": 15},
        tokens=["3 mois"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="Délai: 3 mois", score=0.8, tender_id="t-1")])

    events = await _collect(_service(llm, rag, store).handle_message("conv-r", "et les délais ?"))

    assert not any(event["type"] == "clarification" for event in events)
    assert rag.calls == [("délais du projet", "t-1")]


# ── multi-tours : reconsidération du contexte d'AO fixé ───────────────────────

_MULTI_TENDERS = [
    TenderRef(id="id-nettoyage", title="Nettoyage des locaux industriels"),
    TenderRef(id="id-appmobile", title="Développement application mobile"),
]


async def test_fixed_tender_switches_context_when_followup_references_other_tender():
    # Reproduit le bug catégorie F : AO fixé au tour précédent (nettoyage), puis message de suivi qui
    # référence CLAIREMENT un autre AO du catalogue (« application mobile »). Le système doit BASCULER
    # tender_id vers le nouvel AO et lancer la recherche dessus — pas rester ancré sur le nettoyage.
    store = InMemoryConversationStore()
    existing = ConversationState(conversation_id="conv-f", tender_id="id-nettoyage")
    existing.add_message("user", "Combien coûte le nettoyage des locaux industriels ?")
    existing.add_message("assistant", "162 000 TND.")
    await store.save(existing)

    catalog = FakeTenderCatalog(_MULTI_TENDERS)
    # Décision d'un LLM correctement instruit : il reconnaît l'autre AO et le désigne (titre + numéro).
    llm = FakeLLM(
        decision={
            "action": "search",
            "refined_query": "budget développement application mobile",
            "tender_title_hint": "Développement application mobile",
            "tender_ref": 2,
            "confidence": 100,
        },
        tokens=["189 000 TND."],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="Budget: 189 000 TND", score=0.9, tender_id="id-appmobile")])

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message("conv-f", "Et pour l'application mobile ?")
    )

    assert not any(event["type"] == "clarification" for event in events)
    # Bascule : recherche filtrée sur le NOUVEL AO, pas sur l'ancien (nettoyage).
    assert rag.calls == [("budget développement application mobile", "id-appmobile")]
    answer = "".join(e["content"] for e in events if e["type"] == "answer")
    assert answer == "189 000 TND."

    state = await store.get("conv-f")
    assert state is not None
    assert state.tender_id == "id-appmobile"  # contexte basculé et mémorisé


async def test_fixed_tender_keeps_context_on_same_subject_followup():
    # Non-régression du correctif anti-clarification-redondante avec un catalogue MULTI-AO présent :
    # un suivi qui reste sur le même sujet ne doit NI reclarifier NI basculer par erreur vers un autre
    # AO. Le LLM ne désigne aucun autre AO (tender_ref null) -> contexte conservé, confiance forcée 100.
    store = InMemoryConversationStore()
    existing = ConversationState(conversation_id="conv-k", tender_id="id-nettoyage")
    existing.add_message("user", "Combien coûte le nettoyage des locaux industriels ?")
    existing.add_message("assistant", "162 000 TND.")
    await store.save(existing)

    catalog = FakeTenderCatalog(_MULTI_TENDERS)
    # Le modèle ignore la réponse factuelle et renvoie une confiance basse : ne doit PAS reclarifier.
    llm = FakeLLM(
        decision={
            "action": "search",
            "refined_query": "délai exécution nettoyage locaux industriels",
            "tender_ref": None,
            "confidence": 20,
        },
        tokens=["3 mois."],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="Délai: 3 mois", score=0.8, tender_id="id-nettoyage")])

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message("conv-k", "Et le délai d'exécution ?")
    )

    assert not any(event["type"] == "clarification" for event in events)  # pas de reclarification
    assert rag.calls == [("délai exécution nettoyage locaux industriels", "id-nettoyage")]  # AO conservé

    state = await store.get("conv-k")
    assert state is not None
    assert state.tender_id == "id-nettoyage"  # contexte inchangé (pas de fausse bascule)
    assert state.clarification_count == 0


async def test_fixed_tender_unmatched_followup_triggers_clarification_without_switching():
    # Cas limite : suivi qui change de sujet mais ne matche AUCUN AO du catalogue (ni l'ancien, ni un
    # autre). On ne doit PAS chercher dans le vide sur l'ancien AO -> clarification, et tender_id fixé
    # NON modifié à tort.
    store = InMemoryConversationStore()
    existing = ConversationState(conversation_id="conv-a", tender_id="id-nettoyage")
    existing.add_message("user", "Combien coûte le nettoyage des locaux industriels ?")
    existing.add_message("assistant", "162 000 TND.")
    await store.save(existing)

    catalog = FakeTenderCatalog(_MULTI_TENDERS)
    # Le modèle ne rattache le message à aucun AO connu -> clarify, aucun titre/numéro.
    llm = FakeLLM(
        decision={
            "action": "clarify",
            "question": "Je ne trouve pas d'appel d'offre correspondant. Duquel s'agit-il ?",
            "confidence": 30,
        }
    )
    rag = FakeRag(chunks=[])

    events = await _collect(
        _service(llm, rag, store, catalog).handle_message("conv-a", "Et pour la tonte des pelouses ?")
    )

    assert any(event["type"] == "clarification" for event in events)  # clarification déclenchée
    assert rag.calls == []  # aucune recherche dans le vide sur l'ancien AO

    state = await store.get("conv-a")
    assert state is not None
    assert state.tender_id == "id-nettoyage"  # AO fixé NON modifié à tort


async def test_same_question_yields_identical_refined_query_across_conversations():
    # Régression déterminisme : la même question, dans deux conversations séparées mais au contexte
    # identique, doit produire le MÊME refined_query -> même embedding -> classement stable. Le LLM
    # de décision est modélisé comme déterministe (réponse fixe pour une entrée donnée), reflétant
    # la génération à température 0 côté client Ollama.
    decision = {"action": "search", "refined_query": "maître d'ouvrage rénovation siège", "confidence": 95}

    llm_a = FakeLLM(decision=dict(decision), tokens=["ok"])
    rag_a = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9, tender_id="t-x")])
    await _collect(_service(llm_a, rag_a, InMemoryConversationStore()).handle_message(None, "Qui est la MOA ?", tender_id="t-x"))

    llm_b = FakeLLM(decision=dict(decision), tokens=["ok"])
    rag_b = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9, tender_id="t-x")])
    await _collect(_service(llm_b, rag_b, InMemoryConversationStore()).handle_message(None, "Qui est la MOA ?", tender_id="t-x"))

    assert rag_a.calls == rag_b.calls  # requête de recherche identique d'une conversation à l'autre
    assert rag_a.calls == [("maître d'ouvrage rénovation siège", "t-x")]


async def test_search_with_missing_refined_query_cleans_raw_question_and_warns(caplog):
    # Reproduit le bug : le modèle renvoie action="search" SANS refined_query (None). Le service
    # ne doit PAS retomber silencieusement sur la question brute intégrale : il logge un
    # avertissement et nettoie a minima la question (retrait des mots interrogatifs) avant recherche.
    llm = FakeLLM(decision={"action": "search", "confidence": 100}, tokens=["ok"])  # refined_query absent
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9)])
    store = InMemoryConversationStore()
    raw = "Quelle est la date limite des questions écrites ?"

    with caplog.at_level(logging.WARNING, logger="services.conversational_query_service"):
        await _collect(_service(llm, rag, store).handle_message(None, raw))

    used_query = rag.calls[0][0]
    assert "quelle" not in used_query.lower()  # mot interrogatif retiré
    assert "date limite des questions" in used_query  # mots-clés conservés
    assert used_query != raw  # ce n'est PAS la question brute intégrale
    # Avertissement explicite tracé (pas un fallback silencieux).
    assert any("refined_query manquant" in record.getMessage() for record in caplog.records)


async def test_missing_refined_query_all_interrogatives_falls_back_to_raw():
    # Cas limite : si le nettoyage vide entièrement la question, on garde la question brute (mieux
    # qu'une requête vide). Pas de mots-clés ici -> repli sur le brut.
    llm = FakeLLM(decision={"action": "search", "confidence": 100}, tokens=["ok"])
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9)])

    await _collect(_service(llm, rag, InMemoryConversationStore()).handle_message(None, "Comment"))

    assert rag.calls[0][0] == "Comment"  # nettoyage vide -> question brute conservée


async def test_decision_prompt_requires_refined_query_and_includes_fewshot():
    # Le prompt doit rendre refined_query obligatoire (non vide) et fournir des exemples few-shot
    # de reformulation question -> requête de recherche.
    llm = FakeLLM(decision={"action": "search", "refined_query": "q", "confidence": 90}, tokens=["ok"])
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9)])

    await _collect(_service(llm, rag, InMemoryConversationStore()).handle_message(None, "q"))

    prompt = llm.last_decision_prompt
    assert prompt is not None
    lowered = prompt.lower()
    assert "obligatoire et non vide" in lowered  # règle : refined_query obligatoire
    assert "exemples de reformulation" in lowered  # section few-shot
    assert "date limite questions écrites application mobile" in prompt  # 1er exemple attendu
    assert prompt.count("refined_query :") >= 3  # au moins 3-4 paires d'exemples


async def test_decision_prompt_states_corrected_confidence_semantics():
    # Le prompt de décision doit désormais (a) interdire de baisser la confiance faute de connaître
    # la réponse factuelle, et (b) interdire une clarification qui réclame une info documentaire.
    llm = FakeLLM(
        decision={"action": "search", "refined_query": "q", "confidence": 90},
        tokens=["ok"],
    )
    rag = FakeRag(chunks=[RetrievedChunk(content="c", score=0.9)])

    await _collect(_service(llm, rag, InMemoryConversationStore()).handle_message(None, "q"))

    prompt = llm.last_decision_prompt
    assert prompt is not None
    lowered = prompt.lower()
    # (a) La recherche documentaire — pas le LLM — est responsable de trouver la réponse factuelle.
    assert "trouver cette réponse est le rôle du système de recherche documentaire" in lowered
    # (b) Interdiction explicite de clarifier en réclamant une info censée être dans les documents.
    assert "figurer dans les documents indexés" in lowered

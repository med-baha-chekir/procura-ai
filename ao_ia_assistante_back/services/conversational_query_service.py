# services/conversational_query_service.py

import logging
import re
import unicodedata
import uuid
from collections.abc import AsyncIterator
from difflib import SequenceMatcher
from typing import Any, Protocol

from core.timing import log_duration
from models.schemas import RetrievedChunk, TenderRef
from providers.base.llm import BaseChatLLM
from providers.llm.ollama_client import OllamaUnavailableError
from services.conversation_store import ConversationState, ConversationStore
from services.synthesis_service import stream_answer

logger = logging.getLogger(__name__)

# Consignes de décision : le modèle choisit entre poser UNE clarification et lancer la recherche.
# format=json est imposé côté client (generate_json) ; on décrit ici le schéma attendu.
# La liste NUMÉROTÉE des appels d'offres est injectée dans le prompt (cf. _build_decision_prompt).
# Le modèle renvoie le NUMÉRO de l'AO choisi (pas son UUID) : le mapping numéro -> id exact se fait
# côté serveur (_resolve_tender_ref). On évite ainsi qu'un modèle faible recopie l'UUID de la
# mauvaise ligne (titre et UUID opaque désalignés) et filtre sur le mauvais appel d'offre.
DECISION_SYSTEM_PROMPT = """Tu es un assistant pour un cabinet de conseil IT spécialisé dans les \
appels d'offres. À partir de la conversation ET de la liste NUMÉROTÉE des appels d'offres existants, \
tu dois décider s'il faut poser UNE question de clarification à l'utilisateur, ou si tu as assez \
d'informations pour lancer une recherche documentaire ciblée sur le bon appel d'offre.

Réponds UNIQUEMENT avec un objet JSON valide, sans texte autour, avec ces clés :
- "action": "clarify" si la demande ne peut être rattachée à un appel d'offre précis, sinon "search"
- "question": si action vaut "clarify", la question de clarification à poser (string), sinon null
- "refined_query": dès que action vaut "search", ce champ est OBLIGATOIRE et NON VIDE (jamais \
null, jamais ""). C'est la requête envoyée TELLE QUELLE au moteur de recherche sémantique — PAS la \
question de l'utilisateur recopiée. Produis une reformulation concise, centrée sur les MOTS-CLÉS et \
ENTITÉS importants (sujet, type d'information recherchée, thème/titre de l'appel d'offre), en \
RETIRANT les tournures interrogatives ("quelle est", "qui est", "où", "combien", "est-ce que") et \
le vocabulaire de politesse/liaison ("pour l'appel d'offre", "pouvez-vous", "je voudrais savoir") \
qui n'apportent rien à une recherche vectorielle. Si action vaut "clarify", mets-la à null.
- "tender_title_hint": le TITRE de l'appel d'offre concerné, RECOPIÉ FIDÈLEMENT depuis la liste \
numérotée ci-dessous (copie exacte, jamais une invention ni une approximation). C'est le champ \
PRINCIPAL utilisé côté serveur pour identifier l'appel d'offre. Ne le renseigne QUE si la demande \
désigne un appel d'offre identifiable avec CERTITUDE — par son nom, par un thème explicite, ou \
parce qu'un appel d'offre est déjà fixé pour la conversation. Si la question est GÉNÉRALE et ne \
référence aucun appel d'offre précis (ex. "Quel est le budget total ?" posée en début de \
conversation, sans AO nommé), mets-le à null et choisis action="clarify" : n'invente JAMAIS un \
titre "au cas où" ni par déduction hasardeuse, même s'il ressemble à un AO du catalogue. Si action \
vaut "clarify", il vaut toujours null.
- "tender_ref": champ SECONDAIRE (repli). Si action vaut "search", le NUMÉRO (entier) de l'appel \
d'offre concerné, exactement tel qu'affiché dans la liste numérotée ci-dessous, sinon null. Recopie \
le numéro de la ligne dont le titre correspond ; n'invente jamais un numéro absent de la liste et ne \
réponds jamais avec un identifiant. En cas de doute entre plusieurs numéros, fie-toi d'abord au \
TITRE ("tender_title_hint") : c'est lui qui fait foi.
- "confidence": OBLIGATOIRE et TOUJOURS présent (ne l'omets jamais, jamais null). Un entier de 0 à \
100 mesurant UNIQUEMENT ta certitude sur DEUX points : (a) \
identifier DE QUEL appel d'offre parle l'utilisateur, et (b) formuler une "refined_query" pertinente \
pour la recherche documentaire. 100 = aucune ambiguïté sur l'appel d'offre visé et requête claire à \
formuler. NE FAIS JAMAIS BAISSER ce score parce que TOI tu ignores la réponse factuelle (un nom, un \
montant, une date, une référence, un maître d'ouvrage...) : trouver cette réponse est le rôle du \
système de recherche documentaire, PAS le tien. Une question factuelle simple et claire portant sur \
un appel d'offre identifié mérite une confiance ÉLEVÉE, même si tu n'en connais pas toi-même la \
réponse. En dessous de 70, une clarification sera déclenchée côté serveur : ne descends là QUE si \
l'appel d'offre visé ou le sens même de la demande est réellement ambigu.

Règles de décision :
- Si le message ne permet pas de rattacher la question à UN appel d'offre précis de la liste, \
choisis "clarify", mets "tender_ref" à null, et cite dans ta question les TITRES des appels d'offres \
candidats plausibles (pas la liste exhaustive si elle est longue, seulement les plus pertinents).
- Si un seul appel d'offre correspond clairement (référence, titre ou mots-clés distinctifs), \
choisis "search", RECOPIE son titre exact dans "tender_title_hint", et mets aussi son NUMÉRO dans \
"tender_ref". Quand un AO est ainsi identifié, le titre prime sur le numéro. MAIS si AUCUN appel \
d'offre ne peut être identifié avec CERTITUDE à partir de la demande, "tender_title_hint" DOIT \
rester null : tu choisis alors "clarify" plutôt que d'inventer ou de deviner un titre.
- Le titre d'un appel d'offre peut apparaître AU MILIEU d'une phrase, éventuellement entre \
guillemets, apostrophes ou quotes (ex. : Pour l'appel d'offre 'Refonte SI Mairie', quel est le \
budget ?). Dès qu'un titre de la liste est reconnaissable dans le message — même entouré d'autres \
mots ou légèrement reformulé — choisis "search" avec son NUMÉRO ; ne repose JAMAIS une \
clarification à laquelle l'utilisateur vient déjà de répondre en nommant un appel d'offre.
- S'il n'existe qu'UN SEUL appel d'offre dans la liste, utilise-le directement (action "search", \
"tender_ref" = 1) sans demander de clarification.
- NE POSE JAMAIS une question de clarification qui demande à l'utilisateur de te fournir une \
information censée figurer DANS les documents indexés (nom d'une entité, montant, date, référence, \
maître d'ouvrage, critère, délai...). C'est précisément le rôle de la recherche documentaire de \
retrouver ces éléments. Une clarification légitime porte UNIQUEMENT sur l'identification de l'appel \
d'offre concerné, ou sur la reformulation d'une demande trop vague — JAMAIS sur le contenu factuel \
recherché lui-même. Face à une question factuelle claire sur un appel d'offre identifié, choisis \
toujours "search".
- RAPPEL "refined_query" : quand action="search", "refined_query" doit TOUJOURS être une chaîne non \
vide. Ne le laisse JAMAIS à null : une recherche sans reformulation dégrade l'embedding de la \
requête et fait échouer la recherche même quand la réponse existe clairement dans les documents.

Exemples de reformulation (question de l'utilisateur -> refined_query attendu) :
- Question : "Quelle est la date limite des questions écrites pour l'AO application mobile ?"
  refined_query : "date limite questions écrites application mobile"
- Question : "Quel est l'email de contact pour l'AO vidéosurveillance ?"
  refined_query : "adresse électronique contact renseignements complémentaires vidéosurveillance"
- Question : "Pouvez-vous me dire quel est le budget prévu pour la refonte du SI ?"
  refined_query : "budget prévisionnel montant estimé refonte système information"
- Question : "Qui est le maître d'ouvrage du projet de rénovation du bâtiment siège ?"
  refined_query : "maître d'ouvrage rénovation bâtiment siège"

Exemple de question SANS appel d'offre identifiable (à NE PAS rattacher) :
- Question : "Quel est le budget total ?" (aucun appel d'offre nommé, début de conversation)
  Décision attendue : action="clarify", "tender_title_hint"=null, "tender_ref"=null, "confidence" \
bas, et une "question" demandant de préciser DE QUEL appel d'offre il s'agit (en citant quelques \
titres du catalogue). NE JAMAIS inventer "AO application mobile" ni aucun autre titre au hasard \
juste parce qu'il figure dans le catalogue.\""""

# Repli si le modèle demande une clarification sans fournir de question.
DEFAULT_CLARIFICATION = "Pouvez-vous préciser votre demande ?"

# Message renvoyé quand la recherche RAG ne remonte aucun extrait.
NO_RESULTS_MESSAGE = "Je n'ai trouvé aucun extrait pertinent pour répondre à cette question."

# Message renvoyé quand des extraits remontent mais que le meilleur est en dessous du seuil de
# pertinence : on préfère l'avouer plutôt que de répondre à partir d'extraits hors sujet.
LOW_RELEVANCE_MESSAGE = (
    "Je n'ai pas trouvé cette information dans les documents indexés pour cet appel d'offres. "
    "Essayez de reformuler votre question, ou vérifiez que le document concerné a bien été "
    "importé et indexé."
)

# En dessous de ce seuil de confiance (champ "confidence" de la décision, entier 0-100), on
# traite la demande comme une clarification même si le modèle avait choisi "search".
CLARIFICATION_CONFIDENCE_THRESHOLD = 70

# Plafond de tours de clarification par conversation : au-delà, on lance la recherche malgré une
# confiance faible (fail-open), pour ne pas enfermer l'utilisateur dans une boucle de questions.
MAX_CLARIFICATION_ROUNDS = 2

# Seuil de similarité (difflib.SequenceMatcher.ratio, dans [0, 1]) au-dessus duquel le rapprochement
# du titre-indice (tender_title_hint) renvoyé par le LLM avec un titre du catalogue est jugé fiable.
# 0.6 est la valeur pivot de difflib.get_close_matches (cutoff par défaut) : elle tolère les
# paraphrases/troncatures légères d'un petit LLM sans accepter un titre sans rapport. En dessous, on
# ne fixe rien par titre (repli sur le numéro ; sinon non résolu). Un petit modèle recopie un titre
# bien plus fidèlement qu'il ne compte une position dans une liste — d'où la priorité au titre.
TITLE_MATCH_THRESHOLD = 0.6

# Garde-fou anti-hallucination du titre (cf. _has_lexical_overlap) : mots vides + mots GÉNÉRIQUES à
# tous les appels d'offres, ignorés lors du contrôle de recouvrement lexical entre la demande de
# l'utilisateur et le titre proposé. On y met "ao/appel/offre/marche/projet..." car ils apparaissent
# dans presque tous les titres : les garder créerait un faux recouvrement systématique.
_TITLE_OVERLAP_STOPWORDS = frozenset({
    "le", "la", "les", "un", "une", "des", "de", "du", "au", "aux", "et", "ou", "pour", "par",
    "sur", "dans", "en", "ce", "cette", "ces", "son", "sa", "ses", "leur", "avec", "the",
    "quel", "quelle", "quels", "quelles", "qui", "que", "quoi", "comment", "combien", "quand",
    "pourquoi", "est", "sont", "total", "totale",
    "ao", "appel", "appels", "offre", "offres", "marche", "marches", "projet", "projets", "lot", "lots",
})
# Longueur minimale d'un token pour être jugé "significatif" (écarte le bruit type "d", "l", "si").
_MIN_SIGNIFICANT_TOKEN_LEN = 3

# Seuil de pertinence par défaut, aligné sur core.config.Settings.RAG_RELEVANCE_THRESHOLD. La
# valeur réelle est injectée par la route depuis la configuration ; ce défaut sert aux tests et
# aux appels directs du service.
DEFAULT_RELEVANCE_THRESHOLD = 0.5

# Filet de sécurité (cf. _fallback_search_query) : mots/locutions interrogatifs français les plus
# courants, retirés de la question brute quand le modèle omet "refined_query" malgré la consigne.
# But : dégrader le moins possible l'embedding de recherche plutôt que d'envoyer la phrase
# interrogative intégrale ("Quelle est... pour l'AO..."). Volontairement minimal : le vrai correctif
# est le prompt (règle + exemples) ; ceci n'est qu'un garde-fou tracé.
_INTERROGATIVE_PATTERN = re.compile(
    r"\b(qu'est-ce que|est-ce que|quelles|quels|quelle|quel|qui|où|comment|combien|quand|pourquoi)\b",
    re.IGNORECASE,
)


def _fallback_search_query(raw_question: str) -> str:
    """
    Construit une requête de repli à partir de la question brute, en retirant les mots
    interrogatifs les plus courants. Renvoie la question brute inchangée si le nettoyage la vide
    entièrement (mieux vaut une requête imparfaite que vide).
    """
    cleaned = _INTERROGATIVE_PATTERN.sub(" ", raw_question)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or raw_question


class SupportsRagSearch(Protocol):
    """Surface du pipeline RAG consommée par le service : la recherche seule."""

    async def search(self, query: str, tender_id: str | None = None) -> list[RetrievedChunk]:
        ...


class SupportsTenderCatalog(Protocol):
    """
    Surface du catalogue d'appels d'offres consommée par le service : l'énumération des
    identités (id + titre) seule. TenderService la satisfait par typage structurel.
    """

    async def list_identities(self, limit: int = 50) -> list[TenderRef]:
        ...


def _conversation_event(conversation_id: str) -> dict[str, Any]:
    return {"type": "conversation", "conversation_id": conversation_id}


def _clarification_event(question: str, candidates: list[TenderRef]) -> dict[str, Any]:
    # `candidates` (id + titre) permet au frontend d'afficher des boutons cliquables fiables,
    # au lieu de parser le texte libre de la question (guillemets/format non garantis par le LLM).
    # Vide si aucun catalogue n'est disponible à ce tour (ex. AO déjà rattaché à la conversation).
    return {
        "type": "clarification",
        "content": question,
        "candidates": [candidate.model_dump() for candidate in candidates],
    }


def _answer_event(token: str) -> dict[str, Any]:
    return {"type": "answer", "content": token}


def _sources_event(chunks: list[RetrievedChunk]) -> dict[str, Any]:
    return {"type": "sources", "sources": [chunk.model_dump() for chunk in chunks]}


def _error_event(message: str) -> dict[str, Any]:
    return {"type": "error", "content": message}


class ConversationalQueryService:
    """
    Orchestre un tour de chat : décision (clarifier vs chercher) via LLM, puis, en phase de
    réponse, recherche RAG + génération streamée bornée aux extraits.

    Avant la décision, tant qu'aucun appel d'offre n'est fixé, la liste NUMÉROTÉE des AO existants
    est fournie au LLM pour qu'il détecte une ambiguïté réelle (question pouvant concerner plusieurs
    AO) et propose une clarification citant les candidats, plutôt que de répondre avec une fausse
    certitude. Le rattachement à un AO n'est établi QUE sur une décision "search" (jamais pendant
    une clarification) et via le numéro renvoyé par le modèle, mappé à l'id exact côté serveur.
    Une fois le tender_id établi, il est conservé dans l'état et n'est plus redemandé.

    L'état de conversation est délégué à un ConversationStore (historique, tender_id, phase),
    ce qui rend le service indépendant du support de stockage (mémoire aujourd'hui, Postgres
    plus tard).
    """

    def __init__(
        self,
        rag_pipeline: SupportsRagSearch,
        llm: BaseChatLLM,
        store: ConversationStore,
        tender_catalog: SupportsTenderCatalog,
        relevance_threshold: float = DEFAULT_RELEVANCE_THRESHOLD,
    ) -> None:
        self._rag = rag_pipeline
        self._llm = llm
        self._store = store
        self._tender_catalog = tender_catalog
        self._relevance_threshold = relevance_threshold

    @staticmethod
    def _numbered_tenders(tenders: list[TenderRef]) -> list[tuple[int, TenderRef]]:
        """
        Numérotation 1-based des appels d'offres. SOURCE UNIQUE de la correspondance numéro <-> AO,
        consommée à la fois par _build_decision_prompt (liste montrée au LLM) et _resolve_tender_ref
        (résolution du numéro renvoyé). Comme le même objet `tenders` (récupéré une seule fois par
        tour, cf. _decide_and_respond) traverse les deux, aucun décalage de numérotation ni d'ordre
        n'est possible entre ce qui est affiché et ce qui est résolu.
        """
        return list(enumerate(tenders, start=1))

    @staticmethod
    def _parse_ref_number(ref: Any) -> int | None:
        """Normalise le tender_ref reçu (int ou chaîne de chiffres) en entier, ou None si illisible.

        bool est un sous-type de int en Python : on l'exclut (True -> 1 serait trompeur).
        """
        if isinstance(ref, bool):
            return None
        if isinstance(ref, int):
            return ref
        if isinstance(ref, str) and ref.strip().isdigit():
            return int(ref.strip())
        return None

    @classmethod
    def _resolve_tender_ref(cls, ref: Any, tenders: list[TenderRef]) -> str | None:
        """
        Mappe le NUMÉRO d'appel d'offre renvoyé par le modèle (1-based, dans la liste fournie à ce
        tour) à l'id exact correspondant, via un mapping EXPLICITE numéro -> id construit à partir
        de la même numérotation que celle présentée au LLM (_numbered_tenders).

        Renvoie None si le numéro est absent, hors bornes ou illisible : on ne devine jamais un id
        à partir d'un titre approximatif, et une liste vide n'a aucun index valide.
        """
        number_to_id = {number: tender.id for number, tender in cls._numbered_tenders(tenders)}
        index = cls._parse_ref_number(ref)
        return number_to_id.get(index) if index is not None else None

    @staticmethod
    def _normalize_title(title: str) -> str:
        """Casse et espaces normalisés, pour un rapprochement de titre robuste à ces variations."""
        return " ".join(title.lower().split())

    @staticmethod
    def _significant_tokens(text: str) -> set[str]:
        """
        Tokens "significatifs" d'un texte : minuscules, accents retirés, hors mots vides/génériques
        (_TITLE_OVERLAP_STOPWORDS) et d'au moins _MIN_SIGNIFICANT_TOKEN_LEN caractères. Sert au
        contrôle de recouvrement lexical (robuste aux accents : "hôpital" == "hopital").
        """
        stripped = "".join(
            c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c)
        )
        return {
            token
            for token in re.findall(r"[a-z0-9]+", stripped)
            if len(token) >= _MIN_SIGNIFICANT_TOKEN_LEN and token not in _TITLE_OVERLAP_STOPWORDS
        }

    @classmethod
    def _has_lexical_overlap(cls, user_text: str, title: str) -> bool:
        """
        Heuristique de sécurité (imparfaite, assumée) contre un tender_title_hint halluciné : renvoie
        True s'il existe au moins UN mot significatif commun entre ce que l'utilisateur a réellement
        écrit (question + refined_query) et le titre proposé.

        Si le titre ne contient aucun mot significatif (acronyme seul), l'heuristique est
        inapplicable : on ne bloque pas (on s'en remet alors au score de similarité).
        """
        title_tokens = cls._significant_tokens(title)
        if not title_tokens:
            return True
        return bool(title_tokens & cls._significant_tokens(user_text))

    @classmethod
    def _resolve_by_title(cls, hint: Any, tenders: list[TenderRef]) -> tuple[str, float] | None:
        """
        Rapproche le titre-indice (tender_title_hint) du catalogue par similarité de séquence
        (difflib). Renvoie (id, score) du meilleur candidat si son score atteint
        TITLE_MATCH_THRESHOLD, sinon None (aucun rapprochement assez fiable).
        """
        if not (isinstance(hint, str) and hint.strip()) or not tenders:
            return None
        normalized_hint = cls._normalize_title(hint)
        best_id: str | None = None
        best_score = -1.0
        for tender in tenders:
            score = SequenceMatcher(None, normalized_hint, cls._normalize_title(tender.title)).ratio()
            if score > best_score:
                best_score, best_id = score, tender.id
        if best_id is not None and best_score >= TITLE_MATCH_THRESHOLD:
            return best_id, best_score
        return None

    @classmethod
    def _resolve_tender(
        cls, decision: dict[str, Any], tenders: list[TenderRef], user_text: str
    ) -> str | None:
        """
        Résout l'AO concerné en DEUX temps, du plus fiable au moins fiable :
          1) rapprochement de TITRE (tender_title_hint) — un petit LLM recopie un titre bien plus
             fidèlement qu'il ne compte une position dans une liste (cause du bug de mauvais numéro) ;
          2) repli sur le NUMÉRO (tender_ref) seulement si le titre est absent/insuffisamment fiable.
        Renvoie None si aucune méthode n'est fiable (on ne force rien : traité comme non résolu).

        Garde-fou anti-hallucination : même un titre parfaitement scoré OU un numéro valide n'est
        retenu QUE s'il partage au moins un mot significatif avec ce que l'utilisateur a réellement
        écrit (`user_text` = question + refined_query). Sinon on considère la piste comme hallucinée
        (le LLM a pu inventer un titre/numéro plausible sans que l'utilisateur ait désigné d'AO) et
        on ne rattache rien — ce qui laisse la clarification jouer son rôle. Le garde-fou n'a de sens
        qu'en présence d'une AMBIGUÏTÉ réelle (>= 2 AO) : avec un seul AO, il n'existe aucun "mauvais"
        AO à écarter, on fait donc confiance à la résolution.
        """
        hint = decision.get("tender_title_hint")
        ref = decision.get("tender_ref")
        id_to_title = {tender.id: tender.title for tender in tenders}
        catalog = [f"{number}. {tender.title} => {tender.id}" for number, tender in cls._numbered_tenders(tenders)]
        guardrail_active = len(tenders) >= 2

        # 1) Résolution par TITRE (piste principale).
        title_match = cls._resolve_by_title(hint, tenders)
        if title_match is not None:
            resolved_id, score = title_match
            if not guardrail_active or cls._has_lexical_overlap(user_text, id_to_title.get(resolved_id, "")):
                logger.debug(
                    "[decision] résolution tender : méthode=titre score=%.2f (seuil=%.2f) hint=%r "
                    "-> id=%r | catalogue=%s", score, TITLE_MATCH_THRESHOLD, hint, resolved_id, catalog,
                )
                return resolved_id
            logger.debug(
                "[decision] résolution tender : titre REJETÉ (hint=%r bien scoré %.2f mais AUCUN "
                "mot significatif commun avec la demande %r — probable hallucination) -> repli numéro",
                hint, score, user_text,
            )

        # 2) Repli par NUMÉRO — soumis au MÊME garde-fou lexical (le numéro aussi peut être halluciné).
        resolved_id = cls._resolve_tender_ref(ref, tenders)
        if resolved_id is not None and guardrail_active and not cls._has_lexical_overlap(
            user_text, id_to_title.get(resolved_id, "")
        ):
            logger.debug(
                "[decision] résolution tender : numéro REJETÉ (tender_ref=%r -> id=%r mais AUCUN "
                "mot significatif commun avec la demande %r — probable hallucination) -> non résolu",
                ref, resolved_id, user_text,
            )
            resolved_id = None

        logger.debug(
            "[decision] résolution tender : méthode=numéro (repli) tender_ref=%r hint=%r -> id=%r "
            "| catalogue=%s", ref, hint, resolved_id, catalog,
        )
        return resolved_id

    @staticmethod
    def _catalog_clarification(tenders: list[TenderRef]) -> str:
        """
        Question de clarification listant les appels d'offres disponibles, pour que l'utilisateur
        choisisse (comportement du Cas B1). Repli sur DEFAULT_CLARIFICATION si le catalogue est vide.
        Les candidats structurés (id + titre) sont de toute façon transmis séparément au frontend.
        """
        if not tenders:
            return DEFAULT_CLARIFICATION
        shown = tenders[:8]
        titles = " ; ".join(f"« {tender.title} »" for tender in shown)
        suffix = " …" if len(tenders) > len(shown) else ""
        return (
            "Je ne suis pas certain de l'appel d'offre concerné. De quel appel d'offre s'agit-il ? "
            f"Appels d'offres disponibles : {titles}{suffix}."
        )

    @staticmethod
    def _coerce_confidence(raw: Any) -> int | None:
        """
        Normalise le champ "confidence" de la décision en entier borné [0, 100], ou None si
        illisible/absent.

        None signifie « pas d'information de confiance » : on ne force alors PAS de clarification
        (fail-open, on privilégie une réponse). bool est exclu (True->1 serait trompeur).
        """
        if isinstance(raw, bool):
            return None
        if isinstance(raw, (int, float)):
            value = int(raw)
        elif isinstance(raw, str) and raw.strip().lstrip("+-").isdigit():
            value = int(raw.strip())
        else:
            return None
        return max(0, min(100, value))

    async def _resolve_state(self, conversation_id: str | None) -> ConversationState:
        if conversation_id is not None:
            existing = await self._store.get(conversation_id)
            if existing is not None:
                return existing
        # Absent ou inconnu : nouvelle conversation avec un id neuf.
        return ConversationState(conversation_id=str(uuid.uuid4()))

    @classmethod
    def _build_decision_prompt(cls, state: ConversationState, tenders: list[TenderRef]) -> str:
        lines = [DECISION_SYSTEM_PROMPT, ""]

        if state.tender_id is not None:
            # Appel d'offre déjà fixé lors d'un tour précédent : contexte acquis PAR DÉFAUT. On
            # réinjecte tout de même le catalogue (NUMÉROTÉ, sans les UUID internes) pour que le
            # modèle puisse détecter un message de suivi renvoyant vers un AUTRE appel d'offre et
            # BASCULER le contexte — sinon la recherche resterait ancrée sur le mauvais AO.
            fixed_title = next((t.title for t in tenders if t.id == state.tender_id), None)
            fixed_desc = f" (« {fixed_title} »)" if fixed_title else ""
            lines.append(
                f"Un appel d'offre a déjà été identifié et fixé pour cette conversation{fixed_desc}. "
                "PAR DÉFAUT, considère ce contexte comme acquis : pour un message de suivi qui reste "
                "sur CE MÊME appel d'offre (même sujet/thème, simple précision ou question factuelle "
                "supplémentaire — ex. « et le lot câblage ? », « et le budget ? »), ne repose PAS de "
                "clarification d'identité, mets \"tender_ref\" à null, \"confidence\" à 100, choisis "
                "\"search\" et formule la \"refined_query\" — c'est la recherche documentaire qui "
                "trouvera la réponse factuelle.\n"
                "MAIS si le message référence MANIFESTEMENT un AUTRE appel d'offre de la liste "
                "ci-dessous (par son thème, un fragment de son titre, ou son numéro — ex. « et pour "
                "l'application mobile ? » alors que le contexte fixé portait sur autre chose), alors "
                "traite-le comme un NOUVEL appel d'offre : choisis \"search\", RECOPIE le titre exact "
                "de cet autre AO dans \"tender_title_hint\", mets son NUMÉRO dans \"tender_ref\", et "
                "formule la \"refined_query\" sur CE nouveau sujet (ne la reformule JAMAIS sur "
                "l'ancien contexte). Enfin, si le message change de sujet mais ne correspond à AUCUN "
                "appel d'offre de la liste, choisis \"clarify\"."
            )
            lines.append("")
            lines.append(
                "Appels d'offres existants (pour un éventuel changement de contexte, choisis-en un "
                "par son NUMÉRO) :"
            )
            if tenders:
                lines.extend(f"{number}. {tender.title}" for number, tender in cls._numbered_tenders(tenders))
            else:
                lines.append("(aucun appel d'offre enregistré)")
        else:
            lines.append("Appels d'offres existants (choisis-en un par son NUMÉRO) :")
            if tenders:
                # Même numérotation (source unique) que celle utilisée par la résolution serveur.
                lines.extend(f"{number}. {tender.title}" for number, tender in cls._numbered_tenders(tenders))
            else:
                lines.append("(aucun appel d'offre enregistré)")

        lines.append("")
        lines.append("Conversation :")
        for message in state.messages:
            speaker = "Utilisateur" if message["role"] == "user" else "Assistant"
            lines.append(f"{speaker}: {message['content']}")
        return "\n".join(lines)

    async def handle_message(
        self, conversation_id: str | None, message: str, tender_id: str | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """
        Traite un message et émet le flux d'événements du tour de chat.

        Si `tender_id` est fourni pour une conversation neuve (état encore vide, cas du chat
        ouvert depuis la page d'un AO précis), l'appel d'offre est fixé immédiatement : le
        catalogue n'est pas interrogé et aucune clarification d'identité n'est posée — le
        contexte est acquis pour la session, exactement comme après une résolution par
        clarification. Il est ignoré si la conversation existe déjà (contexte déjà établi).

        Événements émis (dans l'ordre) :
          - {"type": "conversation", "conversation_id": ...} (toujours en premier)
          - soit {"type": "clarification", "content": <question>, "candidates": [{id, title}...]}
          - soit une suite de {"type": "answer", "content": <token>} puis
            {"type": "sources", "sources": [...]}
          - {"type": "error", "content": ...} si la génération échoue en cours de route.
        """
        state = await self._resolve_state(conversation_id)
        yield _conversation_event(state.conversation_id)

        # Pré-rattachement à un AO connu, uniquement au tout premier message d'une conversation
        # neuve (état vierge). Sur une conversation reprise, le contexte prime : on n'écrase pas.
        if tender_id is not None and state.tender_id is None and not state.messages:
            state.tender_id = tender_id

        state.add_message("user", message)

        try:
            async for event in self._decide_and_respond(state):
                yield event
        except OllamaUnavailableError as exc:
            # Le flux HTTP (200) est déjà ouvert : on ne peut plus renvoyer un 503, on émet
            # un événement d'erreur explicite. L'état est tout de même sauvegardé.
            logger.warning("Génération interrompue (Ollama indisponible) : %s", exc)
            await self._store.save(state)
            yield _error_event(str(exc))

    async def _decide_and_respond(self, state: ConversationState) -> AsyncIterator[dict[str, Any]]:
        # AO fixé lors d'un tour précédent (ou pré-rattaché au 1er message), None sinon. Capturé
        # AVANT tout traitement : il sert de référence pour détecter un éventuel changement de contexte.
        fixed_tender_id = state.tender_id

        # Le catalogue est interrogé À CHAQUE TOUR, y compris quand un AO est déjà fixé. Auparavant on
        # l'évitait dans ce cas (contexte "acquis") — mais c'était précisément la cause du bug
        # multi-tours (catégorie F) : un message de suivi référençant un AUTRE AO (« et pour
        # l'application mobile ? ») ne pouvait pas être détecté sans le catalogue, et la recherche
        # restait ancrée sur le mauvais AO. Le surcoût d'une énumération d'identités est mineur devant
        # ce risque.
        tenders = await self._tender_catalog.list_identities()

        with log_duration(logger, "decision_llm"):
            decision = await self._llm.generate_json(self._build_decision_prompt(state, tenders))

        action = decision.get("action")
        confidence = self._coerce_confidence(decision.get("confidence"))

        # Diagnostic : trace complète de la décision brute du modèle (avant tout post-traitement),
        # pour repérer vite un cas où confidence/action/refined_query dérapent. %r sur les strings
        # conserve les accents lisibles (repr Python 3), utile pour vérifier l'encodage UTF-8.
        logger.debug(
            "[decision] action=%r confidence_raw=%r confidence=%r refined_query=%r "
            "tender_ref=%r question=%r tender_id_fixé=%r",
            action, decision.get("confidence"), confidence, decision.get("refined_query"),
            decision.get("tender_ref"), decision.get("question"), fixed_tender_id,
        )

        # Résolution de l'AO désigné par CE message (titre d'abord, puis numéro ; chacun soumis au
        # garde-fou de recouvrement lexical). Tentée dans TOUS les cas — y compris quand un AO est
        # déjà fixé : c'est le seul moyen de détecter un renvoi explicite vers un autre AO. On tente
        # aussi quand action="clarify" (le modèle a pu déjà identifier l'AO malgré tout).
        # `user_text` = ce que l'utilisateur a réellement écrit (dernier message) + la requête
        # reformulée : base du garde-fou lexical contre un titre/numéro halluciné.
        raw_refined = decision.get("refined_query")
        user_text = state.messages[-1]["content"]
        if isinstance(raw_refined, str) and raw_refined.strip():
            user_text = f"{user_text} {raw_refined}"
        resolved_id = self._resolve_tender(decision, tenders, user_text)

        # Arbitrage du contexte d'AO quand un AO est DÉJÀ fixé. On ne le fige plus aveuglément (l'ancien
        # correctif forçait confidence=100 sans jamais reconsidérer le contexte — cause du bug). Trois
        # issues mutuellement exclusives :
        #   - BASCULE : ce message désigne CLAIREMENT un AUTRE AO (résolu + garde-fou lexical passé sur
        #     ce message) -> on change d'AO ; la recherche filtrera sur le nouveau (via resolved_id).
        #   - NON-RATTACHÉ : le message quitte le sujet fixé sans matcher aucun AO (le modèle a choisi
        #     "clarify" et rien n'a pu être résolu) -> on NE cherche pas dans le vide sur l'ancien AO,
        #     on laisse la clarification jouer (garde-fou numéro), sans toucher à l'AO fixé.
        #   - CONSERVÉ : suivi sur le MÊME sujet (résout l'AO fixé, ou aucun autre alors que l'action
        #     reste "search") -> on garde l'AO fixé et on force confidence=100, exactement comme le
        #     correctif anti-clarification-redondante (une question factuelle simple ne reclarifie pas).
        if fixed_tender_id is not None:
            if resolved_id is not None and resolved_id != fixed_tender_id:
                logger.info(
                    "[decision] contexte AO reconsidéré : bascule de %r vers %r",
                    fixed_tender_id, resolved_id,
                )
                confidence = 100
            elif action == "clarify" and resolved_id is None:
                logger.info(
                    "[decision] sujet non rattaché à un AO : clarification (contexte fixé %r conservé)",
                    fixed_tender_id,
                )
                # On NE force PAS confidence=100 et on NE modifie PAS l'AO fixé : la branche clarify
                # ci-dessous prend le relais (action reste "clarify").
            else:
                logger.info(
                    "[decision] contexte AO conservé : aucun changement de sujet détecté (id=%r)",
                    fixed_tender_id,
                )
                confidence = 100
                # Réancre explicitement sur l'AO fixé : garantit le filtrage de recherche dessus et
                # évite que resolved_id=None soit traité en aval comme une ambiguïté non résolue.
                resolved_id = fixed_tender_id

        low_confidence = confidence is not None and confidence < CLARIFICATION_CONFIDENCE_THRESHOLD
        confidence_ok = confidence is not None and confidence >= CLARIFICATION_CONFIDENCE_THRESHOLD
        rounds_exhausted = state.clarification_count >= MAX_CLARIFICATION_ROUNDS

        # PRIORITÉ à la recherche quand l'AO est déjà résolu avec confiance suffisante : le seul rôle
        # légitime de la clarification dans ce flux est d'IDENTIFIER l'AO (ou un sujet trop vague).
        # Une fois l'AO résolu (titre/numéro validé par recouvrement lexical) ET confidence >= seuil,
        # redemander une confirmation n'apporte rien et dégrade l'expérience (double validation). Si
        # la recherche qui suit ne trouve rien, le seuil de pertinence post-recherche le dira
        # honnêtement — filet de sécurité suffisant. On n'honore donc PAS le clarify du modèle ici.
        # (Couvre aussi la bascule : le modèle a pu dire "clarify" tout en désignant un autre AO.)
        if action == "clarify" and resolved_id is not None and confidence_ok:
            logger.info(
                "[decision] action forcé de clarify vers search : AO déjà résolu (id=%r) avec "
                "confiance suffisante (%s >= %d)", resolved_id, confidence, CLARIFICATION_CONFIDENCE_THRESHOLD,
            )
            action = "search"

        # Ambiguïté non résolue : le modèle voulait chercher mais AUCUN AO fiable n'a pu être
        # rattaché alors que PLUSIEURS existent. Filtrer sur un AO halluciné OU chercher sans filtre
        # donneraient tous deux une fausse certitude (scores du reranker quasi identiques sur tous
        # les AO quand le champ existe partout) -> le seul repli sûr est la clarification. Ne concerne
        # PAS une clarification légitime (action="clarify" non résolu, déjà couvert par le clause a).
        # Exclut le cas d'un AO DÉJÀ fixé : il n'y a alors aucune ambiguïté (conservé ou basculé),
        # jamais de "recherche dans le vide" — le cas non-rattaché passe, lui, par action="clarify".
        unresolved_ambiguity = (
            fixed_tender_id is None
            and action != "clarify"
            and resolved_id is None
            and len(tenders) >= 2
        )

        # Décision de clarifier : (a) le modèle l'a demandé (et l'AO n'était pas déjà résolu avec
        # confiance, cf. ci-dessus), (b) sa confiance est trop faible, ou (c) l'AO n'a pas pu être
        # résolu de façon fiable sur un catalogue ambigu. (b) et (c) sont neutralisés une fois le
        # plafond de tours atteint (fail-open : on ne boucle pas). Au tout premier tour
        # clarification_count=0, donc forcer une clarification ne crée aucun risque de boucle.
        should_clarify = (
            action == "clarify"
            or (low_confidence and not rounds_exhausted)
            or (unresolved_ambiguity and not rounds_exhausted)
        )

        if should_clarify:
            # On NE fixe PAS de tender pendant une clarification : la demande est justement
            # ambiguë. Verrouiller ici un AO (même suggéré par le modèle) le figerait à tort pour
            # tous les tours suivants (contexte "acquis") — c'était la cause du filtrage sur le
            # mauvais appel d'offre. Question de repli : liste les AO disponibles (Cas B1).
            question = decision.get("question") or self._catalog_clarification(tenders)
            state.phase = "clarifying"
            state.clarification_count += 1
            state.add_message("assistant", question)
            await self._store.save(state)
            logger.info(
                "Clarification (tour %d/%d, action=%s, confidence=%s, ambiguïté_non_résolue=%s)",
                state.clarification_count, MAX_CLARIFICATION_ROUNDS, action, confidence, unresolved_ambiguity,
            )
            # On renvoie le catalogue récupéré à ce tour comme candidats (le LLM ne fournit pas de
            # liste structurée des AO qu'il cite ; `tenders` est [] si un AO est déjà rattaché).
            yield _clarification_event(question, tenders)
            return

        if (low_confidence or unresolved_ambiguity) and rounds_exhausted:
            # Trace explicite du fail-open : l'ambiguïté persiste mais on a épuisé le budget de
            # clarifications, donc on lance la recherche malgré tout (filtrée si un AO a pu être
            # rattaché, sinon non filtrée).
            logger.info(
                "Ambiguïté persistante (confidence=%s, résolution_AO_échouée=%s) mais plafond de "
                "clarifications atteint (%d) : recherche lancée malgré tout (fail-open)",
                confidence, unresolved_ambiguity, state.clarification_count,
            )

        # Chemin de recherche. C'est SEULEMENT ici qu'on rattache un AO (résolu plus haut, titre
        # d'abord puis numéro, chacun passé au garde-fou lexical).
        state.phase = "answering"
        if resolved_id is not None:
            state.tender_id = resolved_id

        # refined_query DOIT être fourni par le modèle (règle + exemples du prompt). S'il manque
        # malgré tout, on NE retombe PAS silencieusement sur la question brute intégrale (mots
        # interrogatifs -> embedding dégradé -> échecs de recherche observés) : on trace un
        # avertissement et on nettoie a minima la question brute avant de l'utiliser.
        refined_query = decision.get("refined_query")
        if not (isinstance(refined_query, str) and refined_query.strip()):
            raw_question = state.messages[-1]["content"]
            refined_query = _fallback_search_query(raw_question)
            logger.warning(
                "[decision] refined_query manquant (action=search) : fallback sur la question brute "
                "nettoyée (%r -> %r)", raw_question, refined_query,
            )

        chunks = await self._rag.search(refined_query, tender_id=state.tender_id)

        # Le reranker trie par relevance_score décroissant : chunks[0] est donc le meilleur extrait.
        # (score peut être None si un double de test ne le renseigne pas -> on ne bloque pas alors.)
        best_score = chunks[0].score if chunks else None

        answer_parts: list[str] = []
        emitted_sources: list[RetrievedChunk] = chunks
        if not chunks:
            answer_parts.append(NO_RESULTS_MESSAGE)
            yield _answer_event(NO_RESULTS_MESSAGE)
        elif best_score is not None and best_score < self._relevance_threshold:
            # Extraits remontés mais hors sujet : on NE génère PAS de réponse à partir d'eux et on
            # n'expose pas ces sources trompeuses. On invite à reformuler / vérifier l'indexation.
            logger.info(
                "Pertinence insuffisante (meilleur score=%.3f < seuil=%.3f) : réponse non générée",
                best_score, self._relevance_threshold,
            )
            answer_parts.append(LOW_RELEVANCE_MESSAGE)
            emitted_sources = []
            yield _answer_event(LOW_RELEVANCE_MESSAGE)
        else:
            contents = [chunk.content for chunk in chunks]
            with log_duration(logger, "answer_generation", chunks=len(contents)):
                async for token in stream_answer(self._llm, refined_query, contents):
                    answer_parts.append(token)
                    yield _answer_event(token)

        state.add_message("assistant", "".join(answer_parts))
        await self._store.save(state)
        yield _sources_event(emitted_sources)

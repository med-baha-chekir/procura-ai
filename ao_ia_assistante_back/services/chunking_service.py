# services/chunking_service.py

import logging
import re

from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

logger = logging.getLogger(__name__)

# Ordre = du plus haut niveau au plus bas. Sert UNIQUEMENT à découper le document en sections ;
# on ne s'appuie PLUS sur la hiérarchie de titres qu'il calcule (section.metadata["h1"/"h2"/"h3"])
# pour le contexte — voir _extract_document_identity ci-dessous pour le pourquoi.
HEADERS_TO_SPLIT_ON = [("#", "h1"), ("##", "h2"), ("###", "h3")]

# Plafond de longueur de l'identité de document réinjectée dans chaque chunk. Un préambule
# inhabituellement long (plusieurs paragraphes avant le premier tableau) polluerait sinon TOUS les
# chunks du document et diluerait leur contenu propre. 300 caractères suffisent au titre + à la
# phrase d'objet où vit le mot distinctif (« vidéosurveillance »...).
DOCUMENT_IDENTITY_MAX_CHARS = 300

_TABLE_ROW_PATTERN = re.compile(r"^\s*\|.*\|\s*$", re.MULTILINE)
_TABLE_SEPARATOR_PATTERN = re.compile(r"^\s*\|?\s*:?-{2,}:?(?:\s*\|\s*:?-{2,}:?)+\s*\|?\s*$", re.MULTILINE)

# Au-delà de cette taille, un chunk-tableau est découpé par groupes de lignes plutôt que
# conservé entier : un tableau de plusieurs pages produirait sinon un chunk unique de dizaines
# de milliers de caractères, coûteux à reranker et dilué sémantiquement.
MAX_TABLE_CHUNK_CHARS = 5000

# À partir de ce nombre de lignes de données, un tableau — MÊME petit (sous MAX_TABLE_CHUNK_CHARS) —
# est indexé EN PLUS ligne par ligne, en complément du chunk complet. Motivation : l'embedding d'un
# chunk multi-lignes moyenne les faits de chaque ligne et dilue la pertinence pour une question
# ciblant UNE seule ligne (ex. « date limite des questions écrites » dans un calendrier de 6 dates).
# Le chunk complet reste conservé pour les questions holistiques (« combien de lots ? »).
MIN_TABLE_ROWS_FOR_ROW_CHUNKS = 3


# --------------------------------------------------------------------------------------------------
# Identité du document — corrige la dilution de contexte, indépendamment des niveaux de titre
# --------------------------------------------------------------------------------------------------


def _extract_document_identity(first_section_content: str) -> str:
    """
    Extrait l'« identité » d'un document — son titre + le texte introductif (objet du marché) — à
    partir du contenu de la TOUTE PREMIÈRE section, en s'arrêtant AVANT le premier tableau.

    POURQUOI cette approche plutôt que section.metadata["h1"/"h2"] (approche précédente, ABANDONNÉE) :
    le sujet transverse d'un document (« vidéosurveillance »...) ne vit souvent que dans son titre,
    absent des sections comme « Article 4 — Décomposition en lots ». La première tentative réinjectait
    le titre via la hiérarchie h1/h2 calculée par MarkdownHeaderTextSplitter. MAIS cette hiérarchie
    dépend entièrement de la façon dont Docling structure CHAQUE document, ce qui n'est pas fiable :
    sur un appel d'offres PDF réel (vérifié en exécutant Docling directement), le titre du document ET
    les articles sortent TOUS au même niveau `##` — ce sont des sections FRÈRES, pas parent/enfant :

        ## APPEL D'OFFRES N° AO-2026-0142
        Fourniture, installation et maintenance d'un système de vidéosurveillance...
        | Référence | ... |
        ## Article 1 - Objet de l'appel d'offres
        ## Article 4 - Décomposition en lots...

    MarkdownHeaderTextSplitter ne renseigne alors AUCUN h1, et ÉCRASE la valeur h2 à chaque nouvel
    `##` (il remplace, il n'empile pas) : la section « Article 4 » n'a jamais le titre du document
    dans sa metadata. L'ancien correctif ne préfixait donc RIEN, silencieusement, sans échec visible
    (les tests ne couvraient qu'une vraie hiérarchie h1/h2). NE PAS revenir à l'approche metadata.

    Cette approche-ci est indépendante des niveaux de titre : on prend la 1re section telle quelle,
    quel que soit son niveau (#, ##...). On coupe au premier tableau (même motif _TABLE_ROW_PATTERN
    que le préambule des sections-tableau) car l'en-tête d'un AO est typiquement suivi d'un tableau
    récapitulatif (Référence, Maître d'ouvrage, montant...) : l'inclure polluerait chaque chunk. On
    plafonne enfin à DOCUMENT_IDENTITY_MAX_CHARS pour ne pas diluer les chunks avec un long préambule.
    """
    lines = first_section_content.splitlines()
    kept: list[str] = []
    for line in lines:
        if _TABLE_ROW_PATTERN.match(line):
            break
        kept.append(line)

    identity = "\n".join(kept).strip()
    if len(identity) > DOCUMENT_IDENTITY_MAX_CHARS:
        identity = identity[:DOCUMENT_IDENTITY_MAX_CHARS].rstrip()
    return identity


def _prepend_document_identity(content: str, identity: str) -> str:
    """
    Préfixe une section avec l'identité du document, pour que le sujet transverse (souvent présent
    uniquement dans le titre) irrigue TOUS les chunks dérivés (chunk simple, tableau complet,
    sous-chunks, chunks ligne par ligne) — le préfixage est fait UNE fois en amont, avant découpage.

    Ne préfixe pas si l'identité est vide, ni si elle figure déjà dans la section (garde-fou
    anti-duplication ; la toute première section, qui la contient par construction, est de toute
    façon exclue en amont par l'appelant).
    """
    if not identity or identity in content:
        return content
    return f"{identity}\n\n{content}"


# --------------------------------------------------------------------------------------------------
# Parsing de la structure d'un tableau markdown (source de vérité unique)
# --------------------------------------------------------------------------------------------------


def _contains_markdown_table(text: str) -> bool:
    return bool(_TABLE_ROW_PATTERN.search(text) and _TABLE_SEPARATOR_PATTERN.search(text))


def _parse_table_section(text: str) -> tuple[str, str, list[str], str] | None:
    """
    Extrait la structure d'une section contenant un tableau Markdown :
    (préambule, bloc d'en-tête [ligne d'en-tête + séparateur], lignes de données, texte de fin).

    Renvoie None si le texte ne comporte pas au moins un en-tête + une ligne de données (structure
    non exploitable). Source de vérité unique partagée par le découpage des gros tableaux
    (_split_table_section) et l'indexation ligne par ligne (_table_row_chunks).

    IMPORTANT : on ne considère que le PREMIER bloc CONTIGU de lignes de tableau. Une table Markdown
    est une suite ininterrompue de lignes `|...|` ; on s'arrête à la première ligne non-tableau.
    Sinon, si la section contient la table DEUX fois (cas réel : Docling réémet l'en-tête d'une
    table docx à un saut de page, produisant deux tables séparées par une ligne vide), on prendrait
    `table_end` = dernière ligne `|` de toute la section et on fusionnerait les deux tables : leurs
    lignes répétées se retrouveraient dans data_rows -> chunks-ligne STRICTEMENT dupliqués. Le
    contenu au-delà du premier bloc part dans `trailing` (conservé dans le chunk complet).
    """
    lines = text.splitlines()
    is_table_row = [bool(_TABLE_ROW_PATTERN.match(line)) for line in lines]
    if True not in is_table_row:
        return None

    table_start = is_table_row.index(True)
    # Étend le bloc tant que les lignes sont des lignes de tableau, MAIS s'arrête dès qu'une SECONDE
    # ligne-séparateur (`|---|`) apparaît : un tableau Markdown n'a qu'UN séparateur, juste après
    # son en-tête ; un second séparateur signale une NOUVELLE table (dont l'en-tête est la ligne qui
    # le précède). Nécessaire car MarkdownHeaderTextSplitter SUPPRIME la ligne vide entre deux
    # tables accolées : sans cette détection, deux tables consécutives (cas Docling d'un tableau
    # docx réémis à un saut de page) seraient fusionnées et leurs lignes répétées -> doublons.
    table_end = table_start
    i = table_start + 1
    while i < len(lines) and is_table_row[i]:
        if i > table_start + 1 and _TABLE_SEPARATOR_PATTERN.match(lines[i]):
            table_end = i - 2  # exclut l'en-tête (ligne i-1) de la nouvelle table
            break
        table_end = i
        i += 1

    preamble = "\n".join(lines[:table_start]).strip("\n")
    header_block = "\n".join(lines[table_start:table_start + 2])
    data_rows = lines[table_start + 2:table_end + 1]
    trailing = "\n".join(lines[table_end + 1:]).strip("\n")

    if not data_rows:
        return None
    return preamble, header_block, data_rows, trailing


def _assemble_table_chunk(preamble: str, header_block: str, rows: list[str], include_preamble: bool) -> str:
    parts = [preamble] if include_preamble and preamble else []
    parts.append(header_block)
    parts.extend(rows)
    return "\n".join(parts)


# --------------------------------------------------------------------------------------------------
# Découpage d'une section-tableau (gros tableau par groupes de lignes / indexation ligne par ligne)
# --------------------------------------------------------------------------------------------------


def _split_table_section(text: str, max_chars: int) -> list[str]:
    """
    Découpe une section contenant un tableau markdown trop long en sous-chunks,
    par groupes de lignes de tableau (jamais au milieu d'une ligne), en répétant
    la ligne d'en-tête et la ligne de séparation sur chaque sous-chunk pour
    garder le contexte des colonnes.

    Si le tableau ne comporte pas au moins un en-tête + une ligne de données, ou si
    le texte ne contient pas de bloc de lignes `|...|` exploitable, le texte est
    retourné tel quel (pas de découpage possible).
    """
    parsed = _parse_table_section(text)
    if parsed is None:
        return [text]
    preamble, header_block, data_rows, trailing = parsed

    budget = len(header_block) + (len(preamble) + 1 if preamble else 0)

    sub_chunks: list[str] = []
    current_rows: list[str] = []
    current_len = budget

    for row in data_rows:
        row_len = len(row) + 1
        if current_rows and current_len + row_len > max_chars:
            sub_chunks.append(_assemble_table_chunk(preamble, header_block, current_rows, not sub_chunks))
            current_rows = []
            current_len = budget
        current_rows.append(row)
        current_len += row_len

    if current_rows:
        sub_chunks.append(_assemble_table_chunk(preamble, header_block, current_rows, not sub_chunks))

    if trailing:
        sub_chunks[-1] = f"{sub_chunks[-1]}\n{trailing}"

    return sub_chunks


def _table_row_chunks(text: str) -> list[str]:
    """
    Indexation fine complémentaire : produit UN texte par ligne de données du tableau, chacun
    reconstituant le contexte minimal — titre/préambule de la section + ligne d'en-tête + ligne
    de séparateur + la ligne de données. Même format que les sous-chunks des gros tableaux
    (_assemble_table_chunk), réutilisé ici.

    Renvoie une liste vide si la structure du tableau n'est pas exploitable. Le texte de fin
    (trailing) est volontairement omis : chaque chunk fin doit rester focalisé sur SA ligne.
    """
    parsed = _parse_table_section(text)
    if parsed is None:
        return []
    preamble, header_block, data_rows, _trailing = parsed
    return [
        _assemble_table_chunk(preamble, header_block, [row], include_preamble=True)
        for row in data_rows
    ]


def _log_table_split(sub_texts: list[str], section_len: int) -> None:
    """Trace le résultat du découpage d'une section-tableau (découpée en sous-chunks vs non découpable)."""
    if len(sub_texts) > 1:
        logger.info(
            "Tableau découpé en %d sous-chunk(s) (section de %d caractères, seuil=%d)",
            len(sub_texts),
            section_len,
            MAX_TABLE_CHUNK_CHARS,
        )
    else:
        logger.warning(
            "Section-tableau conservée entière malgré le dépassement de "
            "MAX_TABLE_CHUNK_CHARS (%d > %d caractères) : structure non découpable",
            section_len,
            MAX_TABLE_CHUNK_CHARS,
        )


def _chunk_table_section(content: str, metadata: dict) -> list[Document]:
    """
    Produit les chunks d'une section contenant un tableau Markdown.

    Deux régimes MUTUELLEMENT EXCLUSIFS (pas de double traitement) :
    - Tableau volumineux (> MAX_TABLE_CHUNK_CHARS) : découpé par groupes de lignes, en-tête répété
      (_split_table_section). Pas d'indexation ligne par ligne en plus (déjà fin, éviterait
      l'explosion du volume).
    - Tableau tenant sous le seuil : on CONSERVE le chunk complet (questions holistiques /
      dénombrement), et SI le tableau compte assez de lignes de données
      (>= MIN_TABLE_ROWS_FOR_ROW_CHUNKS) on AJOUTE un chunk fin par ligne (contexte titre + en-tête
      répété), pour les questions ciblant une seule ligne.

    Chaque chunk reçoit sa propre copie du metadata (dict indépendant, pas de partage muté).
    Le chunk_index unique est attribué plus tard, à l'ingestion (rag_pipeline), par énumération.
    """
    if len(content) > MAX_TABLE_CHUNK_CHARS:
        sub_texts = _split_table_section(content, MAX_TABLE_CHUNK_CHARS)
        _log_table_split(sub_texts, len(content))
        return [Document(page_content=sub_text, metadata=dict(metadata)) for sub_text in sub_texts]

    # Chunk "tableau complet" conservé tel quel (ne casse rien pour les vues d'ensemble).
    documents = [Document(page_content=content, metadata=dict(metadata))]

    row_texts = _table_row_chunks(content)
    if len(row_texts) >= MIN_TABLE_ROWS_FOR_ROW_CHUNKS:
        documents.extend(Document(page_content=text, metadata=dict(metadata)) for text in row_texts)
        logger.info(
            "Tableau de %d lignes indexé aussi ligne par ligne (+%d chunk(s) fin(s), en plus du "
            "chunk complet)", len(row_texts), len(row_texts),
        )
    return documents


def _chunk_section(
    content: str,
    metadata: dict,
    chunk_size: int,
    fallback_splitter: RecursiveCharacterTextSplitter,
) -> list[Document]:
    """
    Produit les chunks d'une seule section (au contenu déjà préfixé de son contexte de titre).
    Les early returns reproduisent trois branches mutuellement exclusives et exhaustives :
    - section avec tableau -> conservée entière ou découpée par lignes (_chunk_table_section) ;
    - section courte (len <= chunk_size) -> conservée entière ;
    - section longue sans tableau (le else inconditionnel) -> fallback RecursiveCharacterTextSplitter.
    """
    if _contains_markdown_table(content):
        return _chunk_table_section(content, metadata)
    if len(content) <= chunk_size:
        return [Document(page_content=content, metadata=dict(metadata))]
    return fallback_splitter.split_documents(
        [Document(page_content=content, metadata=dict(metadata))]
    )


# --------------------------------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------------------------------


def chunk_documents(documents: list[Document], chunk_size: int, chunk_overlap: int) -> list[Document]:
    """
    Découpe des Document Markdown en chunks, sans jamais couper un tableau en plein milieu.

    1. Split par en-têtes Markdown (respecte les sections).
    2. L'IDENTITÉ du document (titre + objet introductif, hors tableau d'en-tête) est extraite UNE
       fois de la première section, puis PRÉFIXÉE à toutes les autres sections — en amont du
       découpage — pour que le sujet transverse (souvent présent uniquement dans le titre) irrigue
       TOUS les chunks dérivés et ne soit plus dilué. Approche indépendante des niveaux de titre :
       voir _extract_document_identity pour pourquoi la hiérarchie h1/h2 a été abandonnée.
    3. Fallback en RecursiveCharacterTextSplitter pour les sections trop longues sans tableau.
    4. Une section contenant un tableau Markdown est conservée entière si elle ne dépasse pas
       MAX_TABLE_CHUNK_CHARS, sinon le tableau est découpé par groupes de lignes (en-tête répété
       sur chaque sous-chunk).
    5. En complément (petits tableaux d'au moins MIN_TABLE_ROWS_FOR_ROW_CHUNKS lignes), un chunk
       fin par ligne de données est ajouté — en PLUS du chunk complet — pour améliorer le retrieval
       des questions ciblant une seule ligne (dates, critères pondérés, contacts...).

    Args:
        documents: Document(s) source (contenu Markdown), typiquement issus de DoclingLoader.
        chunk_size: Taille cible maximale d'un chunk, en caractères.
        chunk_overlap: Chevauchement entre chunks consécutifs issus du fallback.

    Returns:
        Liste de chunks (Document), metadata minimal `{"source": ...}` conservé.
    """
    header_splitter = MarkdownHeaderTextSplitter(HEADERS_TO_SPLIT_ON, strip_headers=False)
    fallback_splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    chunks: list[Document] = []
    for document in documents:
        source = document.metadata.get("source")
        sections = header_splitter.split_text(document.page_content)
        if not sections:
            continue

        # Identité calculée une seule fois sur la 1re section (titre + objet), réutilisée pour toutes.
        identity = _extract_document_identity(sections[0].page_content)

        for index, section in enumerate(sections):
            # La 1re section contient déjà l'identité par construction : on ne la repréfixe pas.
            content = (
                section.page_content
                if index == 0
                else _prepend_document_identity(section.page_content, identity)
            )
            metadata = {"source": source} if source else {}
            chunks.extend(_chunk_section(content, metadata, chunk_size, fallback_splitter))

    chunks = _deduplicate_chunks(chunks)

    logger.info(
        "Chunking terminé : %d chunk(s) produit(s) à partir de %d document(s)",
        len(chunks),
        len(documents),
    )
    return chunks


def _deduplicate_chunks(chunks: list[Document]) -> list[Document]:
    """
    Retire les chunks au contenu STRICTEMENT identique (même page_content), en conservant le
    premier de chaque groupe et l'ordre.

    Garde-fou à la SOURCE (production des chunks à l'ingestion, PAS au moment de la recherche) :
    Docling peut émettre un même contenu plusieurs fois — table docx dont l'en-tête/les lignes se
    répètent à un saut de page, ou titre de section réémis produisant deux sections identiques.
    Indexer deux vecteurs byte-identiques est inutile et fait remonter le même extrait en double
    dans les résultats, avec un score rigoureusement identique. Deux chunks distincts par
    construction ne sont jamais byte-identiques : ne sont éliminés que de vrais doublons.
    """
    unique_chunks: list[Document] = []
    seen: set[str] = set()
    for chunk in chunks:
        if chunk.page_content in seen:
            continue
        seen.add(chunk.page_content)
        unique_chunks.append(chunk)

    removed = len(chunks) - len(unique_chunks)
    if removed:
        logger.info("Dédoublonnage : %d chunk(s) strictement identique(s) retiré(s)", removed)
    return unique_chunks

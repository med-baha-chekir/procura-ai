# tests/test_chunking_service.py

from langchain_core.documents import Document

from services.chunking_service import chunk_documents


def test_document_identity_propagates_when_titles_are_siblings_same_level():
    # Cas réel confirmé sur un AO PDF (Docling) : le titre du document ET les articles sortent TOUS
    # au MÊME niveau `##` — sections FRÈRES, pas parent/enfant. MarkdownHeaderTextSplitter ne calcule
    # alors aucune hiérarchie h1/h2 exploitable (il écrase h2 à chaque `##`), et l'ancienne approche
    # metadata["h1"/"h2"] ne préfixait RIEN. La nouvelle approche extrait l'identité de la 1re section
    # (titre + objet, hors tableau d'en-tête) et la réinjecte partout. Le mot distinctif
    # « vidéosurveillance » n'existe QUE dans la 1re section.
    markdown = (
        "## APPEL D'OFFRES N° AO-2026-0142\n\n"
        "Fourniture, installation et maintenance d'un système de vidéosurveillance pour les locaux.\n\n"
        "| Référence | AO-2026-0142 |\n"
        "| --- | --- |\n"
        "| Maître d'ouvrage | Collectivité |\n\n"
        "## Article 1 - Objet de l'appel d'offres\n\n"
        "Le présent marché porte sur la sûreté des bâtiments.\n\n"
        "## Article 4 - Décomposition en lots et estimation budgétaire\n\n"
        "| Lot | Désignation | Quantité | Unité | Estimation (€ HT) |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| 1 | Caméras extérieures IP anti-vandalisme | 24 | unité | 96 000 |\n"
        "| 2 | Enregistreurs réseau NVR + stockage | 4 | unité | 72 000 |\n"
        "| 3 | Câblage, goulottes et installation | 1 | forfait | 138 000 |\n"
    )
    documents = [Document(page_content=markdown, metadata={"source": "Appel_Offre_Exemple.pdf"})]

    chunks = chunk_documents(documents, chunk_size=1000, chunk_overlap=100)

    # 1) TOUS les chunks portent le mot distinctif du titre — y compris ceux des sections « frères »
    #    (Article 1 narratif, tableau de l'Article 4 et ses lignes), là où l'ancienne approche échouait.
    for chunk in chunks:
        assert "vidéosurveillance" in chunk.page_content, (
            f"identité de document manquante dans un chunk : {chunk.page_content!r}"
        )

    # 2) L'identité s'arrête AVANT le tableau d'en-tête : le tableau récapitulatif (Référence, Maître
    #    d'ouvrage) ne doit PAS polluer les chunks des autres sections.
    other_section_chunks = [c.page_content for c in chunks if "Article 4" in c.page_content]
    assert other_section_chunks
    for content in other_section_chunks:
        assert "Maître d'ouvrage" not in content
        assert "| Référence |" not in content

    # 3) Le chunk-tableau complet existe (les 3 lots ensemble) ET porte l'identité.
    whole_table = [
        c.page_content for c in chunks
        if "Caméras extérieures" in c.page_content and "Câblage" in c.page_content
    ]
    assert len(whole_table) == 1
    assert "vidéosurveillance" in whole_table[0]
    assert "Décomposition en lots" in whole_table[0]

    # 4) Les chunks ligne par ligne existent (3 lignes >= seuil), isolés et contextualisés : une ligne
    #    « NVR » seule, avec l'identité du document, le titre d'article et l'en-tête de colonnes répétés.
    nvr_rows = [
        c.page_content for c in chunks
        if "NVR" in c.page_content and "Caméras extérieures" not in c.page_content
    ]
    assert len(nvr_rows) == 1
    row = nvr_rows[0]
    assert "vidéosurveillance" in row  # identité réinjectée
    assert "Décomposition en lots" in row  # titre d'article (préambule de la section)
    assert "| Lot | Désignation | Quantité | Unité | Estimation (€ HT) |" in row  # en-tête répété


def test_document_identity_propagates_with_real_h1_h2_hierarchy():
    # Non-régression de l'autre structure possible : une VRAIE hiérarchie (h1 titre + h2 articles).
    # L'identité extraite de la 1re section doit tout autant irriguer les sections suivantes.
    markdown = (
        "# Cahier des charges vidéosurveillance AO-2026-0142\n\n"
        "Fourniture d'un système de sûreté pour la collectivité.\n\n"
        "## Article 4 — Décomposition en lots et estimation budgétaire\n\n"
        "| Lot | Désignation | Quantité | Unité | Estimation (€ HT) |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| 1 | Caméras extérieures IP anti-vandalisme | 24 | unité | 96 000 |\n"
        "| 2 | Enregistreurs réseau NVR + stockage | 4 | unité | 72 000 |\n"
        "| 3 | Câblage, goulottes et installation | 1 | forfait | 138 000 |\n"
    )
    documents = [Document(page_content=markdown, metadata={"source": "Cahier.pdf"})]

    chunks = chunk_documents(documents, chunk_size=1000, chunk_overlap=100)

    for chunk in chunks:
        assert "vidéosurveillance" in chunk.page_content

    nvr_rows = [
        c.page_content for c in chunks
        if "NVR" in c.page_content and "Caméras extérieures" not in c.page_content
    ]
    assert len(nvr_rows) == 1
    assert "Décomposition en lots" in nvr_rows[0]


def test_first_section_is_not_prefixed_twice():
    # Garde-fou anti-duplication : la 1re section contient DÉJÀ l'identité par construction. Elle ne
    # doit pas être réinjectée en tête de ses propres chunks.
    markdown = "## Introduction vidéosurveillance\n\nTexte court de présentation."
    documents = [Document(page_content=markdown, metadata={"source": "rc.pdf"})]

    chunks = chunk_documents(documents, chunk_size=1000, chunk_overlap=100)

    assert len(chunks) == 1
    assert chunks[0].page_content.count("Introduction vidéosurveillance") == 1


def test_table_section_whole_chunk_preserved_for_holistic_questions():
    # Un tableau sous MAX_TABLE_CHUNK_CHARS conserve TOUJOURS son chunk "complet" (toutes les
    # lignes ensemble), indispensable aux questions holistiques / de dénombrement ("combien de
    # lignes ?"). Des chunks fins par ligne sont ajoutés EN PLUS (cf. test dédié), sans supprimer
    # le chunk complet — c'est ce qu'on vérifie ici (non-régression du cas qui marchait déjà).
    table_rows = "\n".join(
        f"| Critère {i} | Poids {i} | Description assez longue pour le test numéro {i} |" for i in range(50)
    )
    markdown = (
        "# Grille de notation\n\n"
        "| Critère | Poids | Description |\n"
        "| --- | --- | --- |\n"
        f"{table_rows}\n"
    )
    documents = [Document(page_content=markdown, metadata={"source": "cctp.pdf"})]

    chunks = chunk_documents(documents, chunk_size=200, chunk_overlap=20)

    # Le chunk complet doit exister : il contient à la fois la 1re et la dernière ligne.
    whole_chunks = [c for c in chunks if "Critère 0 " in c.page_content and "Critère 49 " in c.page_content]
    assert len(whole_chunks) == 1
    assert "Grille de notation" in whole_chunks[0].page_content
    assert whole_chunks[0].metadata["source"] == "cctp.pdf"


def test_small_table_adds_per_row_chunks_with_repeated_context():
    # Reproduit le cas "Article 5 — Calendrier prévisionnel" : petit tableau (4 lignes, largement
    # sous 5000 car.) contenant plusieurs faits distincts. On doit obtenir le chunk complet PLUS un
    # chunk fin par ligne, chacun ré-embarquant titre de section + en-tête + séparateur.
    markdown = (
        "## Article 5 — Calendrier prévisionnel\n\n"
        "| Étape | Date |\n"
        "| --- | --- |\n"
        "| Publication de l'avis | 1 juillet 2026 |\n"
        "| Date limite des questions écrites | 15 août 2026 |\n"
        "| Remise des offres | 1 septembre 2026 |\n"
        "| Notification | 15 septembre 2026 |\n"
    )
    documents = [Document(page_content=markdown, metadata={"source": "AO_Application_Mobile.docx"})]

    chunks = chunk_documents(documents, chunk_size=1000, chunk_overlap=100)
    contents = [c.page_content for c in chunks]

    # 1) Chunk "tableau complet" toujours présent (les 4 lignes ensemble).
    whole = [c for c in contents if "Publication de l'avis" in c and "Notification" in c]
    assert len(whole) == 1
    assert "15 août 2026" in whole[0]

    # 2) Un chunk fin isolant la ligne "questions écrites" (sans les autres lignes de données),
    #    avec le contexte répété (titre de section + en-tête + séparateur).
    row_chunks = [c for c in contents if "15 août 2026" in c and "Publication de l'avis" not in c]
    assert len(row_chunks) == 1
    row = row_chunks[0]
    assert "Article 5 — Calendrier prévisionnel" in row  # titre de section répété
    assert "| Étape | Date |" in row  # ligne d'en-tête répétée
    assert "| --- | --- |" in row  # ligne de séparateur répétée
    assert "Date limite des questions écrites" in row

    # 3) Volume maîtrisé : 1 chunk complet + 4 chunks ligne = 5 (pas d'explosion).
    assert len(chunks) == 5
    # Chaque chunk garde son metadata, en dict indépendant (pas de partage muté).
    for chunk in chunks:
        assert chunk.metadata["source"] == "AO_Application_Mobile.docx"
    chunks[0].metadata["relevance_score"] = 0.5
    assert "relevance_score" not in chunks[1].metadata


def test_duplicated_table_content_produces_no_duplicate_chunks():
    # Régression : le tableau "Article 4 — Critères" du cas réel remonte des chunks STRICTEMENT
    # identiques en double. Cause : Docling réémet une table docx (en-tête/lignes) à un saut de
    # page, produisant DEUX tables accolées dans la même section (MarkdownHeaderTextSplitter
    # supprime la ligne vide entre elles). Le test passe par chunk_documents (l'entrée réelle
    # d'ingestion, du début à la fin), pas par une fonction interne — c'est le niveau où le bug se
    # manifeste, ce que l'ancien test (table unique et propre) ne pouvait pas reproduire.
    table = (
        "| Critère | Pondération |\n"
        "| --- | --- |\n"
        "| Qualité nutritionnelle | 40 |\n"
        "| Prix | 30 |\n"
        "| Délai de livraison | 20 |\n"
        "| Démarche RSE | 10 |\n"
    )
    # Table émise DEUX fois dans la même section (accolées après collapse de la ligne vide).
    markdown = "## Article 4 — Critères d'évaluation des offres\n\n" + table + "\n" + table
    documents = [Document(page_content=markdown, metadata={"source": "AO_Restauration_Collective.docx"})]

    chunks = chunk_documents(documents, chunk_size=1000, chunk_overlap=100)
    contents = [c.page_content for c in chunks]

    # 1) AUCUN chunk strictement identique en double (le cœur du bug).
    assert len(contents) == len(set(contents)), "des chunks strictement identiques ont été produits"

    # 2) Nombre exact : 1 chunk "tableau complet" + 4 chunks "une ligne", ni plus ni moins.
    assert len(chunks) == 5

    # 3) Le chunk complet existe (les 4 critères ensemble) et chaque ligne est isolée une seule fois.
    whole = [c for c in contents if "Qualité nutritionnelle" in c and "Démarche RSE" in c]
    assert len(whole) == 1
    qualite_rows = [c for c in contents if "Qualité nutritionnelle" in c and "Prix" not in c]
    assert len(qualite_rows) == 1  # une seule occurrence, pas deux


def test_repeated_section_heading_is_deduplicated():
    # Variante : Docling réémet le TITRE de section à un saut de page -> deux sections identiques.
    # Le dédoublonnage à la source garantit qu'aucun chunk n'est indexé deux fois.
    table = (
        "| Critère | Pondération |\n"
        "| --- | --- |\n"
        "| Qualité nutritionnelle | 40 |\n"
        "| Prix | 30 |\n"
        "| Délai de livraison | 20 |\n"
        "| Démarche RSE | 10 |\n"
    )
    heading = "## Article 4 — Critères d'évaluation des offres\n\n"
    markdown = heading + table + "\n" + heading + table
    documents = [Document(page_content=markdown, metadata={"source": "AO_Restauration_Collective.docx"})]

    chunks = chunk_documents(documents, chunk_size=1000, chunk_overlap=100)
    contents = [c.page_content for c in chunks]

    assert len(contents) == len(set(contents))  # aucun doublon strict
    assert len(chunks) == 5  # 1 complet + 4 lignes, dédoublonnés


def test_two_row_table_stays_whole_without_per_row_chunks():
    # En dessous du seuil (MIN_TABLE_ROWS_FOR_ROW_CHUNKS = 3), pas d'indexation ligne par ligne :
    # un tableau de 2 lignes reste un unique chunk (pas de sur-découpage inutile).
    markdown = (
        "## Petit tableau\n\n"
        "| Clé | Valeur |\n"
        "| --- | --- |\n"
        "| A | 1 |\n"
        "| B | 2 |\n"
    )
    documents = [Document(page_content=markdown, metadata={"source": "x.docx"})]

    chunks = chunk_documents(documents, chunk_size=1000, chunk_overlap=100)

    assert len(chunks) == 1  # 2 lignes < seuil -> pas de chunks par ligne


def test_long_section_without_table_is_split():
    long_text = "Ceci est une clause juridique répétée pour dépasser la taille de chunk. " * 100
    markdown = f"# Clause\n\n{long_text}"
    documents = [Document(page_content=markdown, metadata={"source": "ccap.pdf"})]

    chunks = chunk_documents(documents, chunk_size=500, chunk_overlap=50)

    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.metadata["source"] == "ccap.pdf"


def test_oversized_table_is_split_with_header_repeated():
    table_rows = "\n".join(
        f"| Critère {i} | Poids {i} | Description assez longue pour dépasser le seuil numéro {i} |"
        for i in range(200)
    )
    markdown = (
        "# Grille de notation\n\n"
        "| Critère | Poids | Description |\n"
        "| --- | --- | --- |\n"
        f"{table_rows}\n"
    )
    documents = [Document(page_content=markdown, metadata={"source": "cctp.pdf"})]

    chunks = chunk_documents(documents, chunk_size=200, chunk_overlap=20)

    assert len(chunks) > 1
    for chunk in chunks:
        assert "| Critère | Poids | Description |" in chunk.page_content
        assert len(chunk.page_content) <= 5000 + 200  # marge : une ligne de donnée peut dépasser légèrement
        assert chunk.metadata["source"] == "cctp.pdf"
    assert "Critère 0 " in chunks[0].page_content
    assert "Critère 199 " in chunks[-1].page_content
    # Chaque sous-chunk doit avoir son propre dict de metadata (pas de partage muté par erreur)
    chunks[0].metadata["relevance_score"] = 0.5
    assert "relevance_score" not in chunks[1].metadata


def test_short_section_is_kept_as_single_chunk():
    documents = [Document(page_content="# Introduction\n\nTexte court.", metadata={"source": "rc.pdf"})]

    chunks = chunk_documents(documents, chunk_size=1000, chunk_overlap=100)

    assert len(chunks) == 1
    assert chunks[0].page_content.strip().endswith("Texte court.")
    assert chunks[0].metadata["source"] == "rc.pdf"

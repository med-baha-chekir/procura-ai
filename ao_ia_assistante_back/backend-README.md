# Procura AI — Backend

API FastAPI de recherche et d'assistance conversationnelle sur les appels d'offres, combinant un pipeline RAG hybride (recherche sémantique + lexicale) et un chat contextuel capable de clarifier une demande ambiguë avant de répondre.

## Sommaire

- [Architecture](#architecture)
- [Stack technique](#stack-technique)
- [Fonctionnalités](#fonctionnalités)
- [Structure du projet](#structure-du-projet)
- [Démarrage rapide](#démarrage-rapide)
- [Authentification (JWT)](#authentification-jwt)
- [Tests Postman](#tests-postman)
- [Variables d'environnement](#variables-denvironnement)
- [CI/CD](#cicd)
- [Notes techniques](#notes-techniques)

## Architecture

Le backend orchestre 4 systèmes de stockage/traitement autour d'un pipeline RAG :

```
┌──────────────────┐     ┌─────────────┐
│   FastAPI (API)  │────▶│  PostgreSQL │  métadonnées AO/fichiers
│                  │────▶│    MinIO    │  fichiers bruts
│                  │────▶│    Qdrant   │  vecteurs (RAG)
│                  │────▶│    Ollama   │  génération (mistral)
└──────────────────┘     └─────────────┘
```

- **Ingestion** (`FileService`) : un document uploadé traverse Postgres → MinIO → Qdrant. L'indexation RAG est *best-effort* : un échec n'empêche pas la conservation du fichier (statut `index_failed`).
- **Suppression** (`StoragePurger`) : purge symétrique, best-effort côté Qdrant, stricte côté MinIO (pour ne jamais perdre le pointeur vers l'objet sans succès de suppression).
- **Chat conversationnel** (`ConversationalQueryService`) : un LLM de décision détermine s'il faut poser une question de clarification ou lancer une recherche documentaire ciblée sur le bon appel d'offre, avant de générer une réponse strictement bornée aux extraits trouvés.

## Stack technique

- FastAPI (Python 3.12)
- RAG : Qdrant (vecteurs), embeddings BGE-M3 + BM25 (recherche hybride), reranking par cross-encoder
- PostgreSQL (SQLAlchemy async) — métadonnées des appels d'offres et fichiers
- MinIO — stockage objet des documents bruts
- Ollama — décision de clarification, synthèse des réponses ; modèle supporté : `mistral` (configurable via `OLLAMA_MODEL`)
- LangChain (`langchain-text-splitters`) — chunking Markdown avec traitement dédié des tableaux
- Docling — parsing des documents en Markdown
- Docker Compose
- CI/CD : Jenkins + SonarQube

## Fonctionnalités

### Chat conversationnel intelligent
- Décision automatique **clarifier vs chercher** à partir de la conversation et du catalogue d'appels d'offres.
- Résolution robuste de l'appel d'offre visé (rapprochement par titre en priorité, repli sur numéro), avec garde-fou anti-hallucination par recouvrement lexical.
- Limitation du nombre de tours de clarification (fail-open au-delà de 2 tours pour ne jamais bloquer l'utilisateur).
- Réponses strictement bornées aux extraits retrouvés, avec message explicite en cas de pertinence insuffisante.
- Rattachement possible dès l'ouverture du chat depuis la fiche d'un appel d'offre précis (« Discuter de cet AO »).

### Recherche documentaire (RAG)
- Recherche hybride sémantique (BGE-M3) + lexicale (BM25), avec reranking cross-encoder.
- Chunking Markdown respectant la structure des documents (titres) et **ne coupant jamais un tableau en plein milieu** :
  - tableaux volumineux découpés par groupes de lignes (en-tête répété) ;
  - petits tableaux indexés à la fois en entier (questions globales) et ligne par ligne (questions ciblées) ;
  - dédoublonnage des chunks strictement identiques (artefacts Docling sur sauts de page).

### Gestion des appels d'offres et documents
- CRUD des appels d'offres.
- Upload/suppression de documents avec synchronisation Postgres/MinIO/Qdrant.
- Suppression en cascade d'un appel d'offre avec purge best-effort de tous ses artefacts.
- URLs de téléchargement présignées (MinIO).

## Structure du projet

```
backend/
├── alembic/                            # Migrations de schéma (gérées hors create_all)
├── api/                                 # Routes FastAPI
├── core/                                # Config, clients (MinIO), timing
├── models/                              # Modèles SQLAlchemy + schémas Pydantic
├── pipeline/                            # Pipeline RAG (Qdrant, embeddings, reranking)
├── providers/                           # Clients LLM (Ollama) et abstractions (BaseChatLLM)
├── services/
│   ├── conversational_query_service.py   # Orchestration du chat (décision + réponse)
│   ├── conversation_store.py             # État de conversation (in-memory, extensible Postgres)
│   ├── synthesis_service.py              # Génération de réponses en streaming
│   ├── chunking_service.py               # Découpage Markdown / tableaux
│   ├── file_service.py                   # Upload/suppression de documents
│   ├── tender_service.py                 # CRUD appels d'offres
│   └── storage_purge.py                  # Purge Qdrant/MinIO
├── tests/                                # Suite pytest (unitaires + e2e)
├── utils/                                # Fonctions utilitaires (uploads, fichiers temporaires...)
├── alembic.ini
├── docker-compose.yml
├── Dockerfile
├── Jenkinsfile
├── main.py                               # Point d'entrée FastAPI
├── pytest.ini
├── requirements.txt
├── sonar-project.properties.example
├── .env.example
├── .dockerignore
└── .gitignore
```

## Démarrage rapide

### Prérequis
- Docker + Docker Compose
- Un modèle Ollama téléchargé :
  ```bash
  ollama pull mistral
  ```

### Lancer le backend

```bash
cd backend
docker compose up -d
```

> Le backend partage un réseau externe `app_network` avec le frontend : vérifiez qu'il existe (`docker network create app_network`) avant de démarrer les services.

## Authentification (JWT)

Toutes les routes `/api/*` exigent un jeton JWT, sauf `/api/auth/register` et `/api/auth/login`
(`/health` reste publique).

| Méthode | Route | Rôle | Codes |
|---|---|---|---|
| POST | `/api/auth/register` | Crée un compte (`email`, `password` ≥ 8 caractères, `full_name`) | 201, 409, 422 |
| POST | `/api/auth/login` | Retourne `{access_token, token_type: "bearer", expires_in, user}` | 200, 401 |
| GET | `/api/auth/me` | Utilisateur du jeton | 200, 401 |

- Mots de passe hachés avec **bcrypt** (`core/security.py`), jamais stockés en clair.
- Jeton **HS256** signé avec `JWT_SECRET_KEY`, valable `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (60 min).
- Envoi du jeton : en-tête `Authorization: Bearer <jeton>`. Absent, invalide ou expiré → **401**
  avec `WWW-Authenticate: Bearer`.
- Protection appliquée dans `api/router.py` (`dependencies=[Depends(get_current_user)]`).
- Swagger (`/api/docs`) : bouton **Authorize** pour coller le jeton.
- Table `users` créée par la migration Alembic `0002_users`.

## Tests Postman

Collection complète (auth, CRUD, upload, RAG, chat SSE) dans [`postman/`](postman/README.md) :

```bash
cd postman
postman collection run Procura_API.postman_collection.json -e Procura_local.postman_environment.json --working-dir .
```

## Variables d'environnement

Principales variables consommées par le backend (voir `core/config.py`) :

| Variable | Description |
|---|---|
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Connexion PostgreSQL |
| `MINIO_HOST`, `MINIO_PORT`, `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `MINIO_BUCKET_NAME` | Connexion MinIO (upload) |
| `MINIO_PUBLIC_HOST`, `MINIO_PUBLIC_PORT` | Génération d'URLs présignées accessibles côté client |
| `QDRANT_HOST`, `QDRANT_PORT` | Connexion Qdrant |
| `OLLAMA_HOST`, `OLLAMA_PORT` | Connexion au service Ollama |
| `OLLAMA_MODEL` | Modèle utilisé pour la décision/synthèse (`mistral`) |
| `MAX_UPLOAD_SIZE_MB` | Taille maximale d'un fichier uploadé |
| `RAG_RELEVANCE_THRESHOLD` | Seuil de score en dessous duquel une réponse RAG est jugée hors sujet |
| `DEBUG` | Active `--reload` uvicorn (à éviter en profil mémoire contraint) |
| `BACKEND_PORT` | Port d'écoute du backend |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Signature et durée de validité des jetons JWT |

## CI/CD

Le pipeline Jenkins (`Jenkinsfile`) exécute :
1. **Checkout** du code
2. **Setup Python** — environnement virtuel, installation de PyTorch CPU-only en amont de `requirements.txt` (évite de résoudre les paquets `nvidia-*`)
3. **Lint et Type Check** — `flake8` et `mypy` (non bloquants)
4. **Tests** — `pytest` avec couverture, contre des services PostgreSQL/MinIO/Qdrant de test
5. **SonarQube Analysis** — sur pull request uniquement
6. **Build Docker Image** — sur la branche `develop`
7. **Quality Gate** — bloque la pipeline si le Quality Gate SonarQube échoue (PR uniquement)

> Toujours utiliser `docker compose -f docker-compose.ci.yml` (jamais le fichier par défaut) pour les opérations sur la stack CI.

## Notes techniques

- **Chunking des tableaux** : un tableau Markdown de plusieurs pages est découpé par lignes plutôt que laissé en un chunk unique ; les petits tableaux (≥ 3 lignes) sont indexés à la fois en entier et ligne par ligne pour améliorer le retrieval sur des questions ciblées (ex. une date précise dans un calendrier).
- **Décision clarifier/chercher** : la résolution de l'appel d'offre visé combine rapprochement par titre (`difflib`) et repli par numéro, chacun filtré par un contrôle de recouvrement lexical pour éviter qu'un LLM faible ne rattache la conversation au mauvais appel d'offre.
- **Cohérence best-effort vs stricte** : l'indexation RAG et sa purge sont best-effort (ne bloquent jamais Postgres/MinIO) ; la suppression MinIO reste stricte lors de la suppression d'un fichier seul, mais devient best-effort lors d'une suppression en cascade d'un appel d'offre complet.

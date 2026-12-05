# ao_ia_assistante_back

Backend de l'assistant appels d'offres : API FastAPI, pipeline RAG hybride (Qdrant
dense + sparse, reranking cross-encoder) et chat conversationnel avec génération LLM (Ollama).

## Chat conversationnel (Ollama)

L'endpoint `POST /api/chat` pose des questions de clarification puis répond via RAG + LLM,
en streaming (Server-Sent Events).

### ⚠️ Modèle Ollama à pré-télécharger

Le service Ollama démarre **sans aucun modèle préchargé**. Après le premier démarrage de la
stack, tirez le modèle configuré (`OLLAMA_CHAT_MODEL`, `mistral` par défaut) :

```bash
docker compose exec ollama ollama pull mistral
```

(ou `ollama pull mistral` directement si Ollama tourne sur l'hôte).

Tant que le modèle n'est pas disponible, `POST /api/chat` renvoie **503** avec un message
explicite (l'API démarre malgré tout ; seul le chat est indisponible).

### Configuration

| Variable | Défaut | Rôle |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | URL de l'API Ollama |
| `OLLAMA_CHAT_MODEL` | `mistral` | Modèle de génération du chat |

### Contrat SSE

Chaque événement est une ligne `data: {json}` dont le JSON porte une clé `type` :

- `conversation` — `{conversation_id}` : toujours en premier (id neuf si `conversation_id` absent) ;
- `clarification` — `{content}` : question de clarification (fin du tour) ;
- `answer` — `{content}` : fragment de réponse rédigée, émis en continu ;
- `sources` — `{sources: [...]}` : extraits RAG utilisés, après la réponse ;
- `error` — `{content}` : échec de génération survenu après l'ouverture du flux.

Entrée : `{"conversation_id": string | null, "message": string}`.

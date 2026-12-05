# Tests Postman — Procura API

| Fichier | Rôle |
|---|---|
| `Procura_API.postman_collection.json` | Collection : 23 requêtes, 61 assertions |
| `Procura_local.postman_environment.json` | Environnement : `baseUrl = http://localhost:5000` |
| `fixtures/AO-2026-042.docx` | Document d'appel d'offres fictif utilisé pour l'upload |

## Contenu

1. **Santé** : `GET /health` (publique)
2. **Authentification (JWT)** : inscription (201), email déjà pris (409), données invalides (422),
   mauvais mot de passe (401), connexion (200, le jeton est stocké dans `{{token}}`), `/me`,
   accès sans jeton (401), jeton invalide (401)
3. **Appels d'offres (CRUD)** : POST, GET (liste et détail), PATCH, erreurs 422 et 404
4. **Documents** : upload multipart (201), format refusé (422), lien de téléchargement MinIO présigné
5. **Recherche et chat (RAG)** : `POST /api/query` puis `POST /api/chat` (flux SSE, réponse du LLM)
6. **Nettoyage** : suppression du document et de l'AO (204), puis vérification (404)

L'authentification Bearer est définie **au niveau de la collection** (`Authorization: Bearer {{token}}`) :
toutes les requêtes en héritent, sauf celles marquées *No Auth* (inscription, connexion, tests 401).

## Lancer la collection

Dans l'application Postman : *Import* → les deux fichiers JSON → choisir l'environnement
« Procura - local » → *Run collection*.

En ligne de commande (Postman CLI), depuis ce dossier :

```powershell
postman collection run Procura_API.postman_collection.json -e Procura_local.postman_environment.json --working-dir . --timeout-request 180000
```

Le backend doit tourner (`docker compose up -d`). La requête de chat peut prendre ~40 s (LLM local).

## Compte de démonstration (local uniquement)

Un compte de test a été créé sur la base locale pour les démos dans l'interface :

- email : `demo@example.com`
- mot de passe : `Demo12345!`

À ne jamais réutiliser ailleurs. Pour en créer un autre : bouton « Créer un compte » dans
l'interface, ou la requête *Inscription* de la collection.

# Procura AI — Frontend

Interface React de recherche et d'assistance conversationnelle sur les appels d'offres, avec un chat en streaming (SSE) branché sur le backend RAG.

## Sommaire

- [Stack technique](#stack-technique)
- [Fonctionnalités](#fonctionnalités)
- [Structure du projet](#structure-du-projet)
- [Démarrage rapide](#démarrage-rapide)
- [Variables d'environnement](#variables-denvironnement)
- [CI/CD](#cicd)

## Stack technique

- React + TypeScript + Vite
- Tailwind CSS
- `react-markdown` + `remark-gfm` pour le rendu des réponses (tableaux, titres, listes)
- Chat en streaming (SSE) via un hook `useChat`
- CI/CD : Jenkins + SonarQube

## Fonctionnalités

- **Chat conversationnel** : réponses en streaming (SSE), rendu Markdown une fois la réponse figée (texte brut pendant le streaming), affichage des sources retrouvées par le RAG sous forme de cartes.
- **Clarification interactive** : lorsque le backend a besoin de préciser l'appel d'offre concerné, les candidats proposés s'affichent sous forme de boutons cliquables.
- **Chat rattaché à un appel d'offre** : ouverture du chat depuis la fiche d'un AO précis (« Discuter de cet AO »), avec bandeau de contexte dans la conversation.
- **Recherche rapide** : mode alternatif au chat conversationnel (`QuickSearch`), pour une recherche documentaire directe.

## Structure du projet

```
ao_ia_assistante_front/
├── ci-infra/                  # Stack CI (Jenkins, SonarQube) dédiée au frontend
├── public/                    # Assets statiques
├── src/
│   ├── assets/                # Images, icônes
│   ├── components/            # Chat, QuickSearch, ResultCard, ...
│   ├── config/                # Configuration applicative
│   ├── context/                # Contextes React
│   ├── hooks/                 # useChat (SSE), ...
│   ├── pages/                  # Pages de l'application
│   ├── services/               # Appels API
│   ├── test/                   # Tests Vitest
│   ├── types/                  # Types partagés (ChatMessage, ...)
│   ├── App.tsx
│   ├── index.css
│   └── main.tsx
├── docker-compose.yml
├── Dockerfile
├── Jenkinsfile
├── eslint.config.js
├── index.html
├── package.json / package-lock.json
├── sonar-project.properties.example
├── tsconfig.json / tsconfig.app.json / tsconfig.node.json
├── vite.config.ts
├── .env.example
├── .dockerignore
└── .gitignore
```

## Démarrage rapide

### Prérequis
- Node.js
- Docker + Docker Compose (pour un lancement conteneurisé)

### Lancer le frontend

```bash
cd ao_ia_assistante_front
npm install
npm run dev
```

> Le frontend partage un réseau externe `app_network` avec le backend : vérifiez qu'il existe (`docker network create app_network`) avant de démarrer les services conteneurisés.

## Variables d'environnement

| Variable | Description |
|---|---|
| `VITE_BACKEND_URL` | URL du backend côté frontend (attention au double contexte proxy/navigateur — utiliser des URLs relatives côté navigateur) |

## CI/CD

Le pipeline Jenkins (`Jenkinsfile`) exécute typiquement :
1. **Checkout** du code
2. **Lint** — `eslint`
3. **Tests** — `Vitest`
4. **SonarQube Analysis** — sur pull request
5. **Build Docker Image** — sur la branche `develop`
6. **Quality Gate** — bloque la pipeline si le Quality Gate SonarQube échoue (PR uniquement)

> Toujours utiliser `docker compose -f docker-compose.ci.yml` (jamais le fichier par défaut) pour les opérations sur la stack CI.

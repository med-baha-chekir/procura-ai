# CI/CD Procura AI : Jenkins + SonarQube + registre + staging

Intégration et déploiement continus des **deux** projets du dépôt (backend FastAPI + frontend React),
entièrement en Docker et configurés par code : aucun clic d'installation dans Jenkins.

- **Niveau 1 : CI**. Tests, lint et analyse SonarQube avec Quality Gate, sur chaque branche.
- **Niveau 2 : CD**. Images de production publiées dans un registre privé, puis déploiement automatique
  de `develop` sur un environnement **staging**.

```
 GitHub ──(scan toutes les 5 min)──► Jenkins :8080 ──analyse──► SonarQube :9050
                                       │      ◄──Quality Gate (webhook)──┘
                                       │ develop / main : docker push
                                       ▼
                               Registre :5001  (interface web :5002)
                                       │ develop : docker compose pull + up --wait
                                       ▼
                    Staging : frontend nginx :8088 ──/api──► backend :5050
                              (Postgres, MinIO, Qdrant, Ollama partagés via app_network)
```

| Fichier | Rôle |
|---|---|
| `docker-compose.ci.yml` | Les 3 services : `sonarqube`, `sonar-init` (ponctuel), `jenkins` |
| `jenkins/Dockerfile` | Image Jenkins + Node 22 + client Docker + sonar-scanner + plugins |
| `jenkins/plugins.txt` | Plugins Jenkins installés dans l'image |
| `jenkins/casc.yaml` | *Configuration as Code* : compte admin, serveur SonarQube, credentials, création des 2 jobs |
| `jenkins/sonar-init.sh` | Change le mot de passe admin SonarQube, génère le jeton de Jenkins, déclare le webhook |
| `.env.example` | Variables à copier dans `.env` (jamais versionné) |
| `staging.env.example` | Configuration et secrets du backend staging, à copier dans `staging.env` (jamais versionné) |
| `../Dockerfile.prod`, `../nginx/` | Image de production du frontend (build Vite + nginx, relais `/api`) |
| `../../deploy/docker-compose.staging.yml` | Définition de l'environnement staging |

> **Niveau 3** (Kubernetes + Prometheus/Grafana, déploiement de `main`) : voir [`k8s/README.md`](../../k8s/README.md).

## Ce que font les pipelines

**Backend** : checkout → build de l'image Docker → flake8/mypy (non bloquants) → pytest + couverture
(dans l'image, sans installer Python sur Jenkins) → analyse SonarQube → Quality Gate →
*Publish image* → *Deploy staging*.

**Frontend** : checkout → `npm ci` → lint ESLint → build Vite → tests Vitest + couverture →
analyse SonarQube → Quality Gate → *Build image* (nginx) → *Publish image* → *Deploy staging*.

| Branche | CI (tests + Sonar) | Image publiée | Déployée sur staging |
|---|---|---|---|
| `develop` | ✅ | ✅ | ✅ |
| `main` / `master` | ✅ | ✅ | : → déployée sur **Kubernetes** (niveau 3) |
| autres (fonctionnalités) | ✅ | : | : |

Chaque image reçoit deux étiquettes :
- une **immuable** (`develop-12`), qui est celle qu'on déploie : on sait toujours quel build tourne ;
- une **mobile** (`develop`), qui désigne la dernière version publiée de la branche.

Le déploiement ne réussit que si le conteneur devient **healthy** (`/health` = 200 pour le backend,
c'est-à-dire modèles chargés et Qdrant joignable). Sinon, le build échoue et affiche les logs du conteneur.

### Revenir à une version précédente (rollback)

Toutes les versions restent dans le registre (voir <http://localhost:5002>). Depuis la racine du dépôt :

```powershell
$env:BACKEND_TAG = "develop-12"
docker compose -f deploy/docker-compose.staging.yml up -d --no-deps --wait backend
```

Les résultats des tests (JUnit) s'affichent dans Jenkins, la couverture et la qualité du code dans SonarQube.

## Démarrage

Prérequis : Docker Desktop avec **au moins 6 Go de RAM libres** (SonarQube 3 Go + Jenkins 2 Go +
le build du backend). Si la machine est juste, arrêter l'application pendant la CI
(`docker stop procura-ollama backend_app`).

```powershell
cd ao_ia_assistante_front/ci-infra
copy .env.example .env                  # puis éditer .env (voir ci-dessous)
copy staging.env.example staging.env    # puis reprendre les mots de passe de ao_ia_assistante_back/.env
docker compose -f docker-compose.ci.yml up -d --build
```

Dans `.env` :

- `REPO_URL` : URL HTTPS du dépôt qui contient `ao_ia_assistante_back/` et `ao_ia_assistante_front/`.
- Dépôt **privé** : `GIT_USERNAME` + `GIT_TOKEN` (jeton d'accès personnel en lecture seule :
  GitHub → *Settings › Developer settings › Fine-grained tokens*, droit *Contents: Read*).
- `JENKINS_ADMIN_PASSWORD`, `SONAR_ADMIN_PASSWORD` (SonarQube : 12 caractères min., majuscule,
  minuscule, chiffre et caractère spécial).

Premier démarrage ≈ 3–5 min (SonarQube est long à démarrer). Ensuite :

- Jenkins : <http://localhost:8080> (`JENKINS_ADMIN_ID` / `JENKINS_ADMIN_PASSWORD`)
- SonarQube : <http://localhost:9050> (`admin` / `SONAR_ADMIN_PASSWORD`)
- Registre : <http://localhost:5002> (images publiées)
- Staging, après un build de `develop` : <http://localhost:8088> (application), <http://localhost:5050/api/docs> (API)

Le staging réutilise Postgres, MinIO, Qdrant, Ollama et le cache des modèles de l'environnement local :
**la stack du backend (`ao_ia_assistante_back/docker-compose.yml`) doit tourner**. Les comptes et les appels
d'offres sont donc les mêmes que sur l'application locale, mais pas les sessions de connexion (`JWT_SECRET_KEY` propre au staging).

Jenkins scanne le dépôt toutes les 5 minutes et lance un build par branche modifiée.
Pour lancer tout de suite : job → **Scan Multibranch Pipeline Now**, puis branche → **Build Now**.

> **Important** : Jenkins lit les Jenkinsfiles **depuis le dépôt distant**. Les modifications
> locales (Jenkinsfiles, `sonar-project.properties.example`, ce dossier) doivent être
> **poussées** (`git push`) pour être prises en compte.

## Commandes utiles

```powershell
docker compose -f docker-compose.ci.yml ps                # état des services
docker compose -f docker-compose.ci.yml logs sonar-init   # initialisation SonarQube
docker compose -f docker-compose.ci.yml logs -f jenkins   # logs Jenkins
docker compose -f docker-compose.ci.yml stop              # arrêter (les données sont conservées)
docker compose -f docker-compose.ci.yml down -v           # tout supprimer, volumes compris
```

Après une modification de `casc.yaml`, `plugins.txt` ou du `Dockerfile` :
`docker compose -f docker-compose.ci.yml up -d --build`.

## Dépannage

| Symptôme | Cause / solution |
|---|---|
| `sonar-init` en erreur « SONAR_ADMIN_PASSWORD ne correspond pas » | Le mot de passe a été changé dans `.env` après le premier démarrage. Remettre l'ancien, ou `down -v` pour repartir de zéro. |
| Étape *Quality Gate* bloquée jusqu'au timeout | Le webhook SonarQube → Jenkins n'arrive pas. SonarQube bloque les adresses privées sauf celles de *Allowed addresses* (`sonar.validateWebhooks.allowedAddresses`), que `sonar-init` règle sur `CI_SUBNET`. Vérifier dans SonarQube : *Administration › Configuration › Webhooks › Jenkins › Last delivery*, puis relancer `docker compose -f docker-compose.ci.yml up sonar-init`. |
| `Pool overlaps with other one on this address space` au démarrage | `CI_SUBNET` est déjà utilisé par un autre réseau Docker : choisir une autre plage dans `.env`. |
| Aucune branche trouvée par le job | `REPO_URL` incorrecte, dépôt privé sans `GIT_TOKEN`, ou Jenkinsfile absent de la branche (vérifier `BACKEND_JENKINSFILE` / `FRONTEND_JENKINSFILE`). |
| *Deploy staging* : `network app_network not found` ou `volume ... not found` | La stack du backend n'a jamais été lancée : `docker network create app_network` puis `docker compose up -d` dans `ao_ia_assistante_back`. |
| *Deploy staging* expire (backend jamais healthy) | Premier démarrage lent (chargement des modèles) ou mémoire insuffisante : voir les logs affichés par le build, `docker logs procura-staging-backend`. |
| Jenkins ne démarre pas, erreur sur `/run/staging/staging.env` | `staging.env` absent : le créer à partir de `staging.env.example` (si Docker a créé un *dossier* `staging.env` à la place, le supprimer d'abord). |
| SonarQube redémarre en boucle | Mémoire insuffisante : augmenter la RAM de Docker Desktop ou arrêter d'autres conteneurs. |
| `permission denied` sur `/var/run/docker.sock` | Docker Desktop doit être lancé ; sous Linux, le conteneur Jenkins tourne en root pour cette raison. |

## Sécurité (limites assumées pour un projet local)

- Jenkins a accès au socket Docker de l'hôte (nécessaire pour construire l'image du backend) :
  ne pas exposer le port 8080 sur Internet.
- Les mots de passe sont dans `.env` et `staging.env` (ignorés par Git). Le jeton SonarQube est dans un volume
  Docker partagé entre `sonar-init` et Jenkins, et la configuration du staging dans un credential Jenkins
  (`staging-env`). Aucun secret n'est écrit dans les Jenkinsfiles.
- Le registre est en HTTP sans authentification : Docker l'accepte uniquement parce qu'il est sur `localhost`.
  Sur un vrai serveur, il faudrait HTTPS + identifiants (ou un registre géré : GHCR, Docker Hub, Nexus).

# CI Procura AI : Jenkins + SonarQube (niveau 1)

Intégration continue des **deux** projets du dépôt (backend FastAPI + frontend React),
entièrement en Docker et configurée par code : aucun clic d'installation dans Jenkins.

```
 Dépôt Git (GitHub/GitLab) ──(scan toutes les 5 min)──► Jenkins :8080
                                                          │  procura-backend   (ao_ia_assistante_back/Jenkinsfile)
                                                          │  procura-frontend  (ao_ia_assistante_front/Jenkinsfile)
                                                          ▼
                                   analyse + couverture ──► SonarQube :9050
                                   Quality Gate ◄──webhook──┘
```

| Fichier | Rôle |
|---|---|
| `docker-compose.ci.yml` | Les 3 services : `sonarqube`, `sonar-init` (ponctuel), `jenkins` |
| `jenkins/Dockerfile` | Image Jenkins + Node 22 + client Docker + sonar-scanner + plugins |
| `jenkins/plugins.txt` | Plugins Jenkins installés dans l'image |
| `jenkins/casc.yaml` | *Configuration as Code* : compte admin, serveur SonarQube, credentials, création des 2 jobs |
| `jenkins/sonar-init.sh` | Change le mot de passe admin SonarQube, génère le jeton de Jenkins, déclare le webhook |
| `.env.example` | Variables à copier dans `.env` (jamais versionné) |

## Ce que font les pipelines

**Backend** : checkout → build de l'image Docker → flake8/mypy (non bloquants) → pytest + couverture
(dans l'image, sans installer Python sur Jenkins) → analyse SonarQube → Quality Gate →
tag de l'image `procura-backend:latest` sur `main`/`master`/`develop`.

**Frontend** : checkout → `npm ci` → lint ESLint → build Vite → tests Vitest + couverture →
analyse SonarQube → Quality Gate.

Les résultats des tests (JUnit) s'affichent dans Jenkins, la couverture et la qualité du code dans SonarQube.

## Démarrage

Prérequis : Docker Desktop avec **au moins 6 Go de RAM libres** (SonarQube 3 Go + Jenkins 2 Go +
le build du backend). Si la machine est juste, arrêter l'application pendant la CI
(`docker stop procura-ollama backend_app`).

```powershell
cd ao_ia_assistante_front/ci-infra
copy .env.example .env      # puis éditer .env (voir ci-dessous)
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
| SonarQube redémarre en boucle | Mémoire insuffisante : augmenter la RAM de Docker Desktop ou arrêter d'autres conteneurs. |
| `permission denied` sur `/var/run/docker.sock` | Docker Desktop doit être lancé ; sous Linux, le conteneur Jenkins tourne en root pour cette raison. |

## Sécurité (limites assumées pour un projet local)

- Jenkins a accès au socket Docker de l'hôte (nécessaire pour construire l'image du backend) :
  ne pas exposer le port 8080 sur Internet.
- Les mots de passe sont dans `.env` (ignoré par Git), le jeton SonarQube dans un volume Docker
  partagé entre `sonar-init` et Jenkins ; aucun secret n'est écrit dans les Jenkinsfiles.

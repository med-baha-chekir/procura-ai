# Niveau 3 : Kubernetes (minikube) + monitoring Prometheus / Grafana

La branche **`main`** est déployée par Jenkins sur un cluster Kubernetes local, appelé ici
« production ». Le cluster est surveillé par Prometheus et Grafana.

```
 GitHub main ──► Jenkins ──► registre :5001 ──► Kubernetes (minikube, profil « procura »)
                    │                            namespace procura
                    │ kubectl set image            ├─ procura-frontend  2 pods nginx   :30080
                    │ + rollout status             └─ procura-backend   1 pod FastAPI  :30050
                    │ (rollback auto si échec)          │ /metrics
                    │                            namespace monitoring
                    └─────── /prometheus/ ──────►  ├─ Prometheus  :30090  (pods, cAdvisor, Jenkins)
                                                   └─ Grafana     :30300  (2 tableaux de bord)
 Données : Postgres, MinIO, Qdrant, Ollama de l'environnement Docker du PC (host.minikube.internal)
```

| Environnement | Branche | Où | Adresse |
|---|---|---|---|
| Développement | : | `docker compose` (code monté, rechargement à chaud) | :5173 / :5000 |
| Staging | `develop` | `docker compose` (`deploy/`) | :8088 / :5050 |
| **Production** | **`main`** | **Kubernetes (`k8s/`)** | **:30080 / :30050** |

## Contenu

| Fichier | Rôle |
|---|---|
| `app/backend.yaml` | Deployment + Service du backend : sondes de démarrage/disponibilité/vie, limites CPU/RAM, mise à jour progressive sans interruption, cache des modèles monté depuis le nœud |
| `app/frontend.yaml` | Deployment (2 réplicas) + Service du frontend nginx |
| `app/backend-config.yaml` | Configuration non secrète (ConfigMap) |
| `app/jenkins-deployer.yaml` | Compte de service de Jenkins : il peut seulement mettre à jour les Deployments du namespace `procura` (RBAC) |
| `monitoring/prometheus.yaml` | Prometheus : découverte automatique des pods annotés, CPU/RAM des conteneurs (cAdvisor), métriques Jenkins |
| `monitoring/grafana.yaml` + `monitoring/grafana/` | Grafana, avec la source de données et les tableaux de bord fournis par fichiers |
| `secrets.env.example` | Secrets à copier dans `secrets.env` (jamais versionné) → Secrets Kubernetes |
| `bootstrap.sh` | Prépare tout le cluster en une commande |

## Installation (une fois)

Prérequis : minikube et kubectl installés. Les stacks Docker du backend
(`ao_ia_assistante_back`) et de la CI (`ci-infra`) doivent tourner. Prévoir **6 Go de RAM** pour le cluster.

```powershell
copy k8s\secrets.env.example k8s\secrets.env    # puis remplir (mots de passe de ao_ia_assistante_back/.env)
bash k8s/bootstrap.sh                           # Git Bash, depuis la racine du dépôt
```

Ce que fait `bootstrap.sh` (et qu'on peut relancer sans risque) :
1. crée le cluster minikube `procura` (6 Go, 4 CPU, registre local autorisé, ports 30xxx publiés sur le PC) ;
2. copie le cache des modèles IA (~7 Go) dans le nœud, pour éviter de les retélécharger ;
3. crée les Secrets à partir de `k8s/secrets.env` ;
4. applique `k8s/app` et `k8s/monitoring` (`kubectl apply -k`) ;
5. écrit le kubeconfig du compte `jenkins-deployer` dans `ao_ia_assistante_front/ci-infra/kube/config` ;
6. attend que tout soit prêt.

Pour relier Jenkins au cluster :

```powershell
cd ao_ia_assistante_front\ci-infra
docker compose -f docker-compose.ci.yml -f docker-compose.k8s.yml up -d --build
```

Avant le premier merge sur `main`, il n'existe pas encore d'image `main` dans le registre. Pour
déployer les images de `develop` : `IMAGE_TAG=develop bash k8s/bootstrap.sh`.

> **Attention** : `kubectl apply -k k8s/app` remet les images sur l'étiquette `main` écrite dans les
> manifestes. Tant qu'aucune image `main` n'existe, le nouveau pod reste en `ImagePullBackOff`. Grâce à
> `maxUnavailable: 0`, l'ancien pod continue alors de servir : il n'y a pas de coupure. Relancer
> `IMAGE_TAG=develop bash k8s/bootstrap.sh` pour revenir aux images de `develop`.

## Adresses

- Application : <http://localhost:30080>
- API (Swagger) : <http://localhost:30050/api/docs>
- Grafana : <http://localhost:30300> (`admin` / `GRAFANA_ADMIN_PASSWORD` de `k8s/secrets.env`). Dossier **Procura AI** :
  - *Application et Kubernetes* : requêtes/s, taux d'erreurs 5xx, latence p95 par route, RAM/CPU par pod ;
  - *CI/CD (Jenkins)* : résultat et durée des builds, fréquence de livraison, file d'attente.
- Prometheus : <http://localhost:30090> (*Status › Targets* pour voir ce qui est collecté)

## Commandes utiles (démo)

Le cluster s'appelle `procura` : toujours préciser `--context procura` (le contexte par défaut reste
celui de ton autre cluster minikube).

```powershell
kubectl --context procura -n procura get pods -o wide            # état des pods
kubectl --context procura -n procura rollout history deployment/procura-backend   # versions déployées
kubectl --context procura -n procura rollout undo deployment/procura-backend      # revenir à la précédente
kubectl --context procura -n procura scale deployment/procura-frontend --replicas=3
kubectl --context procura -n procura delete pod -l app=procura-frontend           # auto-réparation : recréés aussitôt
kubectl --context procura -n procura logs -f deployment/procura-backend
minikube -p procura stop        # arrêter le cluster (libère la RAM) ; « minikube -p procura start » pour reprendre
```

## Choix et limites (à assumer en présentation)

- **Données hors du cluster** : Postgres, MinIO et Qdrant restent dans Docker, partagés avec les autres
  environnements. Les passer dans Kubernetes (StatefulSets + volumes) doublerait la RAM nécessaire.
  En vrai production, on utiliserait plutôt des services managés.
- **Un seul pod backend** : chaque pod charge environ 2 Go de modèles IA. La mise à jour progressive en lance
  brièvement un deuxième (`maxSurge: 1`), d'où la limite de 6 Go du cluster.
- **Sonde de vie volontairement simple** (port TCP) : si `/health` servait de sonde de vie, une panne de Qdrant
  ferait redémarrer le backend en boucle. `/health` sert donc seulement à décider si le pod reçoit du trafic.
- **`/metrics` non protégé** mais jamais exposé au navigateur : le nginx du frontend ne relaie que `/api`.
- **Accès** par NodePort publiés sur le PC (`--ports` de minikube) plutôt qu'un Ingress, qui demanderait
  `minikube tunnel` sous Windows.

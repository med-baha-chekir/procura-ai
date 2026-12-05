# Guide de test — Procura AI (gestion des appels d'offres)

Coche chaque case `[ ]` → `[x]` au fur et à mesure. Pour chaque test : **ce que tu fais**, puis
**ce que tu dois voir**. Si un résultat ne correspond pas, note-le dans la section « Problèmes » en bas.

Documents de test : dossier [`documents_test/`](documents_test/)

| Fichier | Contenu | Réponses attendues |
|---|---|---|
| `AO-2026-042_maintenance_informatique_Lyon.docx` | Maintenance informatique, Mairie de Lyon | Date limite **25 janvier 2027 à 12h00** · budget **450 000 € HT/an** · certifications **ISO 27001 et ISO 9001** · intervention en **4 h** |
| `AO-2026-057_groupe_scolaire_Marseille.pdf` | Construction d'un groupe scolaire, Marseille | Date limite **3 février 2027 à 16h00** · visite obligatoire **12 janvier 2027 à 9h30** · budget **8 200 000 € HT** · **3 lots** · **Qualibat** |
| `AO-2026-063_cantines_Bordeaux.docx` | Repas des cantines, Bordeaux | Date limite **20 janvier 2027 à 12h00** · **12 000 repas/jour** · **25 % bio** · **6 500 000 € HT/an** |
| `fichier_non_supporte.txt` | Fichier texte | Doit être **refusé** |

---

## 0. Démarrage

- [ ] **0.1** Docker Desktop est lancé.
- [ ] **0.2** Démarrer le backend (PowerShell) :
  ```powershell
  docker compose -f "D:\I2\service web\projet\ao_ia_assistante_back\docker-compose.yml" -f "D:\I2\service web\projet\ao_ia_assistante_back\docker-compose.override.yml" up -d
  ```
- [ ] **0.3** Ouvrir http://localhost:5000/health → `{"status":"ok","rag_pipeline":"ready","qdrant":"ok"}`
  (au démarrage, attendre ~1 min que les modèles se chargent).
- [ ] **0.4** Démarrer le frontend :
  ```powershell
  npm --prefix "D:\I2\service web\projet\ao_ia_assistante_front" run dev
  ```
- [ ] **0.5** Ouvrir http://localhost:5173 → l'écran **Connexion** s'affiche.

---

## 1. Authentification (JWT)

- [ ] **1.1 Inscription — mot de passe trop court** : « Créer un compte », email `etudiant@example.com`,
  mot de passe `1234` → message *« Le mot de passe doit contenir au moins 8 caractères. »*
- [ ] **1.2 Inscription réussie** : même email, un mot de passe d'au moins 8 caractères, ton nom
  → tu arrives directement dans l'application ; ton nom et ton email s'affichent en bas de la barre latérale.
- [ ] **1.3 Déconnexion** : icône de sortie en bas à gauche → retour à l'écran de connexion.
- [ ] **1.4 Email déjà utilisé** : « Créer un compte » avec le même email → *« Un compte existe déjà avec cet email. »*
- [ ] **1.5 Mauvais mot de passe** : connexion avec un faux mot de passe → *« Email ou mot de passe incorrect. »*
- [ ] **1.6 Connexion réussie** : bon mot de passe → l'application s'ouvre.
- [ ] **1.7 Session conservée** : recharger la page (F5) → tu restes connecté.
- [ ] **1.8 API protégée** : ouvrir http://localhost:5000/api/tenders/ dans un nouvel onglet
  → `{"detail":"Authentification requise."}` (le navigateur n'envoie pas le jeton).

---

## 2. Appels d'offres (CRUD)

Menu **Appels d'Offres**.

> Les données de test sont **déjà chargées** : 4 AO, dont 3 avec leur document déjà indexé.
>
> | AO | Statut | Document |
> |---|---|---|
> | Maintenance du parc informatique de la Mairie de Lyon | En cours | `AO-2026-042.docx` |
> | Construction d'un groupe scolaire à Marseille | En cours | `AO-2026-057_groupe_scolaire_Marseille.pdf` |
> | Fourniture de repas pour les cantines scolaires de Bordeaux | Actif | `AO-2026-063_cantines_Bordeaux.docx` |
> | AO de test à supprimer | En cours | aucun |

- [ ] **2.1 Liste** : les 4 AO ci-dessus sont visibles, avec leur statut et leur nombre de fichiers.
- [ ] **2.2 Supprimer** : sélectionner « AO de test à supprimer » → bouton rouge de suppression → une
  **fenêtre de confirmation** s'affiche → confirmer → l'AO disparaît de la liste.
- [ ] **2.3 Création — validation** : « + Nouvel AO », titre `AO`, description `court` → message d'erreur
  (titre ≥ 3 caractères, description ≥ 10).
- [ ] **2.4 Création réussie** : « + Nouvel AO », titre `Rénovation de la piscine municipale de Nantes`,
  description `Rénovation complète des bassins et des vestiaires.` → il apparaît avec le statut **En cours**
  et 0 fichier.
- [ ] **2.5 Recherche** : taper `Marseille` dans « Rechercher un AO… » → seul l'AO de Marseille reste.
- [ ] **2.6 Modifier puis annuler** : AO de Lyon → « Modifier » → changer le statut et le commentaire
  → « Annuler » → rien n'a changé.
- [ ] **2.7 Modifier et enregistrer** : « Modifier » → statut **Actif**, commentaire `Dossier prioritaire`
  → « Enregistrer » → le badge passe à **Actif** dans la liste.
- [ ] **2.8 Persistance** : recharger la page (F5) → le statut et le commentaire sont toujours là.

---

## 3. Documents

- [ ] **3.1 Documents déjà présents** : ouvrir les AO de Lyon, Marseille et Bordeaux → chacun a son
  document avec le badge **indexé**.
- [ ] **3.2 Upload** : sur l'AO de Nantes créé en 2.4, ajouter `AO-2026-042_maintenance_informatique_Lyon.docx`
  (n'importe quel PDF ou DOCX convient) → le fichier apparaît ; son badge passe à **indexé** après
  quelques secondes.
- [ ] **3.3 Upload PDF** : sur le même AO, ajouter `AO-2026-057_groupe_scolaire_Marseille.pdf` → **indexé**.
- [ ] **3.4 Format refusé** : essayer d'ajouter `fichier_non_supporte.txt` → le sélecteur ne le propose pas
  ou un message d'erreur s'affiche ; le fichier n'est pas ajouté.
- [ ] **3.5 Téléchargement** : icône de téléchargement sur un fichier → le document s'ouvre / se télécharge
  (lien MinIO temporaire).
- [ ] **3.6 Suppression d'un fichier** : sur l'AO de Nantes, supprimer le PDF avec l'icône corbeille
  → il disparaît, le DOCX reste.
- [ ] **3.7 Nettoyage** : supprimer l'AO de Nantes (ses fichiers sont des copies des autres AO, ils
  fausseraient les réponses du chat de la section 4).

---

## 4. Chat conversationnel

Menu **Chat**, onglet **Chat**. La première réponse peut prendre ~1 min (chargement du modèle), ensuite
~30 s par réponse. La réponse s'affiche **mot à mot** (streaming).

- [ ] **4.1 Question précise** : `Quelle est la date limite de remise des offres pour la construction du groupe scolaire de Marseille ?`
  → **3 février 2027 à 16h00**, avec des **cartes de sources** sous la réponse (`AO-2026-057…pdf`).
- [ ] **4.2 Sources** : sur une carte → « Voir l'extrait complet » (le texte s'affiche) puis
  « Télécharger le fichier » (le document s'ouvre).
- [ ] **4.3 Clarification** : nouvelle page (F5) puis `Quelle est la date limite de remise des offres ?`
  (sans préciser l'AO) → l'assistant **demande de quel AO il s'agit** et propose des **boutons**.
  Cliquer sur « Bordeaux » → **20 janvier 2027 à 12h00**.
- [ ] **4.4 Suite de conversation** : enchaîner `Et quel est le budget ?` → **6 500 000 € HT par an**
  (il se souvient qu'on parle de Bordeaux).
- [ ] **4.5 Autres questions** (au choix) :
  - `Quelles certifications sont exigées pour la maintenance informatique de Lyon ?` → ISO 27001 et ISO 9001
  - `Combien de lots compte le marché du groupe scolaire de Marseille ?` → 3 lots
  - `Quelle part de bio est demandée pour les cantines de Bordeaux ?` → 25 %
- [ ] **4.6 Hors sujet** : `Quel est le budget de la rénovation du stade de Nice ?` → l'assistant dit
  qu'il **ne trouve pas l'information** au lieu d'inventer.

## 5. « Discuter de cet AO »

- [ ] **5.1** Appels d'Offres → AO de Lyon → « Discuter de cet AO » → le chat s'ouvre avec un
  **bandeau indiquant l'AO**.
- [ ] **5.2** `Quel est le délai d'intervention exigé ?` → **4 heures ouvrées**, sans question de clarification.

## 6. Recherche rapide

- [ ] **6.1** Chat → onglet **Recherche rapide** → `visite de site obligatoire` → des **cartes de résultats**
  avec un **% de pertinence** ; la première vient du PDF de Marseille (12 janvier 2027 à 9h30).
  Pas de texte rédigé : c'est une recherche directe, sans LLM, donc quasi instantanée.

## 7. Suppression en cascade

- [ ] **7.1** Supprimer l'AO de Bordeaux (avec ses fichiers).
- [ ] **7.2** Recherche rapide `cantines repas bio` → plus aucun résultat venant du document de Bordeaux
  (ses extraits ont été retirés de Qdrant et son fichier de MinIO).

## 8. Expiration de session

- [ ] **8.1** Appuyer sur F12 → onglet *Application* → *Local Storage* → `http://localhost:5173`
  → supprimer `procura_token` → recharger la page (F5) → retour à l'écran de connexion.

---

## 9. Côté API (ce que la professeure voudra voir)

- [ ] **9.1 Swagger** : http://localhost:5000/api/docs → toutes les routes documentées.
- [ ] **9.2 Sans jeton** : « Try it out » sur `GET /api/tenders/` → **401**.
- [ ] **9.3 Avec jeton** : `POST /api/auth/login` (Try it out, ton email + mot de passe) → copier
  `access_token` → bouton **Authorize** en haut → coller → `GET /api/tenders/` → **200** avec tes AO.
- [ ] **9.4 Postman (application)** : *Import* →
  `ao_ia_assistante_back/postman/Procura_API.postman_collection.json` et `Procura_local.postman_environment.json`
  → environnement « Procura - local » → *Run collection* → tout en vert.
- [ ] **9.5 Postman (ligne de commande)** :
  ```powershell
  cd "D:\I2\service web\projet\ao_ia_assistante_back\postman"; postman collection run Procura_API.postman_collection.json -e Procura_local.postman_environment.json --working-dir . --timeout-request 180000
  ```
  → **23 requêtes, 61 assertions, 0 échec**.

## 10. Tests automatisés

- [ ] **10.1 Backend** (209 tests) :
  ```powershell
  docker exec backend_app python -m pytest -q -p no:cacheprovider
  ```
- [ ] **10.2 Frontend** (114 tests) :
  ```powershell
  cd "D:\I2\service web\projet\ao_ia_assistante_front"; npx vitest run
  ```

## 11. Coulisses (bonus)

- [ ] **11.1 MinIO** : http://localhost:9001 (identifiants `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD`
  du fichier `ao_ia_assistante_back/.env`) → bucket `procura-documents` → tes fichiers.
- [ ] **11.2 Qdrant** : http://localhost:6333/dashboard → collection `rag_chunks` → les extraits indexés.
- [ ] **11.3 Postgres** : tables `tenders`, `tender_files`, `users` (le mot de passe y est **haché**) :
  ```powershell
  docker exec procura-postgres psql -U procura -d procura_db -c "select email, left(hashed_password, 20) as hash from users;"
  ```

---

## Problèmes rencontrés

| Test | Ce qui s'est passé | Ce qui était attendu |
|---|---|---|
| | | |

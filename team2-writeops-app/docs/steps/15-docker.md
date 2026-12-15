# Étape 15 — Docker, prêt pour Kubernetes (handbook §19, §25 ; équipe 4 §13–15)

## En mots simples

On met l'application dans des **images Docker**. Une image = l'app + tout ce qu'il faut pour la
lancer, identique sur ton PC et dans le cluster Kubernetes. **L'équipe 4** gère le cluster, les
namespaces et les charts Helm. **Nous (équipe 2)**, on fournit les images et on dit à l'équipe 4
comment les lancer (le tableau plus bas).

## À retenir

1. **2 images** seulement : une image Python pour api, worker, relay, indexer et migrations (même
   code, commande différente), et une image pour le site web.
2. **Prêt pour Kubernetes** : utilisateur non-root, réglages par variables d'environnement, logs sur
   la sortie standard, arrêt propre sur SIGTERM, `/healthz` (vivant) et `/readyz` (base OK).
3. **Mémoire** : un pod qui charge les modèles du RAG demande ~2,7 Go, avec un pic à ~4,1 Go.

## Fichiers

| Fichier | Quoi | Pourquoi |
|---|---|---|
| `deploy/Dockerfile` | image Python, 2 étapes (installation avec `uv`, puis image finale sans outils de build) ; modèles du RAG inclus ; user 10001 | une image, 5 usages ; démarre sans rien télécharger |
| `.dockerignore` | exclut `.env`, `.venv`, tests, docs, `web/` | jamais de secrets dans l'image ; build plus rapide |
| `web/Dockerfile` + `web/.dockerignore` | image Next.js `standalone`, 3 étapes, user `node` | petite image : seulement `server.js` et les fichiers utiles |
| `web/next.config.ts` | `output: "standalone"` | nécessaire pour l'image du site |
| `deploy/docker-compose.app.yml` | migrate (une fois) → api, relay, worker, indexer, web | toute l'app en conteneurs, sur le réseau des services de dev |
| `api/app/routers/health.py` | `/readyz` vérifie maintenant la base (503 sinon) | Kubernetes n'envoie du trafic qu'à un pod prêt |
| `Makefile` | `make build`, `make up`, `make down` | une commande par tâche |

**Un piège évité** : `next.config.ts` est lu au **build**. L'adresse de l'API est donc figée dans
l'image du site. On utilise `http://writeops-api:8000`, le **nom du service** de l'API, identique dans
Docker Compose et dans Kubernetes (le handbook de l'équipe 4 l'appelle déjà `writeops-api`).

## Lancer

```bash
make build      # construit writeops/team2-app:dev et writeops/team2-web:dev
make up         # services de dev + l'app : site http://localhost:3100, API http://localhost:8100/docs
make down       # arrête l'app (les services de dev et les données restent)
```

Ports 3100 / 8100 (et pas 3001 / 8000) : `make web` et `make api` peuvent tourner à côté.

## Pour l'équipe 4 : comment lancer nos images dans Kubernetes

Namespace `writeops-app`. Toutes les adresses et tous les secrets viennent de variables
d'environnement (ConfigMap + Secret).

| Déploiement | Image | Commande | Port | Probes | Mémoire (request / limit) | Réplicas |
|---|---|---|---|---|---|---|
| `writeops-api` (Service `writeops-api:8000`) | `team2-app` | défaut (uvicorn) | 8000 | liveness `/healthz`, readiness `/readyz` | 512 Mi / 4,5 Gi* | 1–3 (HPA CPU) |
| `writeops-web` | `team2-web` | défaut (`node server.js`) | 3000 | `/login` | 256 Mi / 512 Mi | 1–2 |
| `agent-worker` | `team2-app` | `python -m agent.worker` | — | aucune (le process s'arrête s'il plante) | 3 Gi / 4,5 Gi | 1 (KEDA sur le lag Kafka : optionnel) |
| `outbox-relay` | `team2-app` | `python -m app.services.outbox_relay` | — | aucune | 128 Mi / 256 Mi | 1 (2 possible : `FOR UPDATE SKIP LOCKED`, pas de doublon) |
| `rag-indexer` | `team2-app` | `python -m rag.indexer` | — | aucune | 2,5 Gi / 3,5 Gi | 1 |
| migrations (Job / init container) | `team2-app` | `alembic upgrade head` (dossier `/app/api`) | — | — | 256 Mi | une fois par déploiement |

\* L'API charge les modèles seulement quand quelqu'un utilise « Related news » (ou l'endpoint
`/retrieval/search` de l'équipe 3).

**Variables** : `DATABASE_URL`, `KAFKA_BOOTSTRAP`, `SCHEMA_REGISTRY_URL`, `QDRANT_URL`, `REDIS_URL`,
`LANGFUSE_HOST`, `CLASSIFIER_URL`, `CORS_ORIGINS`, `OUTBOX_RELAY_IN_API=false` ; secrets :
`JWT_SECRET`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `NVIDIA_NIM_API_KEY`, `LANGFUSE_PUBLIC_KEY`,
`LANGFUSE_SECRET_KEY`.

**Points d'attention à remonter à l'équipe 4 :**
- Le handbook de l'équipe 4 prévoit **4 Go** pour tout `writeops-app` (api, worker, web, Postgres,
  Qdrant, Redis). Le worker seul a un pic à ~4,1 Go et l'indexer prend ~2,2 Go : il faut **plus**
  (environ 9–10 Go en limite), ou lancer l'indexer seulement quand de nouvelles news arrivent.
- **Cookies** : avec `ENV=staging` ou `prod`, l'API pose des cookies `Secure` (HTTPS seulement).
  Le site doit donc être servi en **HTTPS** par l'ingress. En local sur http : `ENV=dev`.
- Le proxy devant le site ne doit **pas** compresser `text/event-stream` (décision 14).
- L'image Python fait ~4 Go à cause des modèles (2,7 Go) : la tirer une fois par nœud.

## Vérification

- Tests : 154 verts ; `/readyz` → `{"status":"ready","database":"ok"}` sur l'API de dev.
- `docker compose config` valide.
- `make build` : `writeops/team2-app:dev` (≈3,9 Go réels : modèles 2,9 Go + paquets 0,8 Go ; Docker
  affiche 5,9 Go car il compte aussi la copie compressée) et `writeops/team2-web:dev` (383 Mo).
  Utilisateur dans l'image : `uid=10001(app)`, pas root.
- `make up` (2026-12-08) : `migrate` → `Exited (0)` (tables à jour), puis api, relay, worker, indexer, web
  démarrés ; `/readyz` → `{"status":"ready","database":"ok"}` ; site `/login` → 200.
- Mémoire au repos : indexer 2,85 Go, worker 1,75 Go, api 88 Mo, relay 63 Mo, web 55 Mo.
- **Test de bout en bout, tout en conteneurs** (login → communiqué → direct → trace) via le site :3100 :

| Ce qu'on vérifie | Résultat |
|---|---|
| login + cookies à travers le conteneur web | ✅ (après `ENV=dev`, voir plus haut) |
| flux en direct SSE à travers le site standalone | ✅ 17 événements `node`, 748 `token`, 1 `done` ; premier mot à 20,9 s |
| worker en conteneur → brouillon | ✅ `IN_REVIEW` après 80 s |
| trace Langfuse depuis le conteneur (`host.docker.internal:3000`) | ✅ trace `7acb6f52…` = execution_id, 13 generations avec prompt + version |

**Attention aux tests** : les tests d'intégration utilisent la même base et le même Kafka que l'app.
Un worker qui tourne à côté (conteneur ou `make worker`) prend leurs messages → échecs au hasard.
Mesuré : avec les conteneurs, 1–2 échecs différents à chaque fois ; après `make down`, **154 verts 3 fois
de suite**. Règle : `make down` (et Ctrl+C sur `make worker`) **avant** `make test`.

**Le bug trouvé** : avec `ENV: docker`, l'API posait des cookies `Secure` → sur http, le client ne les
renvoyait pas → 401 après le login. Correction : `ENV: dev` dans le compose local (en prod, HTTPS).

# Étape 10 — Le flux en direct : SSE + Redis (handbook §15)

> **En simple**
> L'IA met environ 1 minute pour faire un article. Pendant ce temps, au lieu d'un écran vide,
> le journaliste voit l'avancement (« recherche… écriture… vérification… ») et les mots du
> brouillon qui apparaissent. Le worker envoie chaque événement à **Redis**, l'API le transmet
> au navigateur avec **SSE**.

**L'histoire :** Sara soumet son communiqué → l'API répond **202** avec `stream_url` → le navigateur
ouvre `GET /api/v1/articles/{id}/stream` → le worker publie `node extract started`, … , les mots du
brouillon, puis `done DRAFT_READY` → l'API transmet tout → à `done`, le navigateur charge le
brouillon enregistré avec `GET /api/v1/articles/{id}`.

**À retenir (présentation) :**
1. **Pourquoi SSE ?** On envoie seulement du serveur vers le navigateur. SSE = du HTTP normal, le
   navigateur se reconnecte tout seul. WebSocket (dans les deux sens) serait plus compliqué pour rien.
2. **Pourquoi Redis ?** L'IA tourne dans le **worker**, le navigateur est connecté à l'**API** :
   deux programmes différents. Redis pub/sub fait le pont.
3. **Redis en panne ≠ article perdu.** Le worker continue et enregistre le brouillon ; seul le
   direct manque (l'API répond 503, le navigateur recharge l'article plus tard).

---

## Le chemin d'un mot

```
write (LLM) --on_token--> worker --PUBLISH tokens:{id}--> Redis --> API (SUBSCRIBE) --SSE--> navigateur
```

## Les événements

| Événement | Données | Quand |
|---|---|---|
| `node` | `{"node": "write", "status": "started"}` ou `"done"` | chaque étape de l'agent (barre de progression) |
| `token` | `{"t": " The"}` | chaque morceau du brouillon (nœud `write`) |
| `done` | `{"status": "DRAFT_READY"}` | brouillon enregistré → le flux se ferme |
| `error` | `{"status": "FAILED", "message": "..."}` | l'IA a échoué → le journaliste peut faire « retry » |

Règle pour l'écran : quand `write` **recommence** (boucle éditoriale), on vide le texte et on
réécrit avec les nouveaux mots.

## Fichiers

| Fichier | Quoi | Pourquoi |
|---|---|---|
| `agent/streaming.py` | `StreamPublisher` : `node()`, `token()`, `done()`, `error()` → `PUBLISH` dans Redis | côté worker ; **ne lève jamais d'erreur** : Redis en panne n'arrête pas l'IA |
| `agent/worker.py` | crée un publisher par exécution ; envoie `node` started/done (`stream_mode=["tasks","updates"]`), donne `token` au nœud `write`, envoie `done`/`error` **après** l'enregistrement en base | le navigateur qui recharge à `done` trouve bien le brouillon |
| `api/app/routers/stream.py` | `GET /api/v1/articles/{id}/stream` : vérifie le droit (propriétaire ou éditeur), `SUBSCRIBE`, transmet | côté API ; si l'article n'est plus en génération → envoie juste `done` |
| `agent/llm/litellm_provider.py` | **429 → fournisseur suivant tout de suite** (`RetryPolicy`, `LLM_RATE_LIMIT_RETRIES=0`) ; timeout / 5xx → 4 essais comme avant | voir « Mesure » : attendre Groq coûtait des minutes |
| `api/app/config.py` | `STREAM_REDIS_TIMEOUT_SECONDS=0.5`, `STREAM_PING_SECONDS=15`, `LLM_RATE_LIMIT_RETRIES=0` | réglages, pas de valeurs cachées dans le code |
| `scripts/stream_check.py` (`make stream-check`) | soumet 1 communiqué et chronomètre le flux | vérifier T2-AC1 avec les vrais modèles |
| `tests/unit/test_streaming.py`, `tests/integration/test_stream.py` | Redis en panne, flux complet, arrivée tardive, rôles, 503 | voir plus bas |

**Détails à connaître :**
- `EventSource` (navigateur) ne peut pas envoyer d'en-tête `Authorization` → le token est accepté
  aussi dans le cookie `access_token` (déjà prévu à l'étape 3).
- `X-Accel-Buffering: no` : sinon un proxy (nginx) garde les événements et tout arrive à la fin.
- `ping` toutes les 15 s : la connexion reste ouverte à travers les proxies.
- L'API rend sa connexion PostgreSQL **avant** de commencer le flux (le flux peut durer des minutes).
- Pub/sub ne garde rien : un événement envoyé avant que le navigateur écoute est perdu. Pas grave :
  le navigateur s'abonne juste après le 202, et à `done` il charge le brouillon complet depuis l'API.

## Mesure réelle (modèles gratuits, 1 article, 2026-12-08)

| | 1er essai | après « 429 → fournisseur suivant » |
|---|---|---|
| Réponse 202 | 14 ms | 12 ms |
| 1er événement | 68 s (un ancien article attendait dans Kafka) | **0,36 s** |
| 1er mot | 162 s | **20,5 s** |
| Article entier (`done`) | 258 s | **63 s** |

- Le nœud `write` lui-même est rapide : **1er mot 0,7 s après son début**.
- Le temps est **avant** `write` : `research` ≈ 17 s (≈ 5 s d'appels LLM + ≈ 12 s de recherche locale
  sur CPU : embeddings e5-large + reranker de l'étape 9).
- **T2-AC1 (1er mot < 5 s) : pas atteint** avec les modèles gratuits et la recherche sur CPU.
  Le flux SSE marche ; le délai vient des étapes qui préparent l'écriture.

## Vérifier soi-même

```bash
make dev-up            # Redis doit tourner
make test              # 142 tests (arrêter relay + worker avant : ils partagent la base et Kafka)
make api               # terminal 1
make relay             # terminal 2
make worker            # terminal 3
make stream-check      # terminal 4 : 1 article réel, temps de chaque étape
```

À la main (token de Sara dans `$T`) :
```bash
curl -N -H "Authorization: Bearer $T" http://localhost:8000/api/v1/articles/<id>/stream
```

## Questions possibles

**Pourquoi pas renvoyer le brouillon d'un coup ?** C'est possible (le navigateur demanderait toutes les
2 s). Mais l'écran resterait figé 1 minute. SSE montre l'avancement en direct, et le handbook le demande (§15).

**Pourquoi pas WebSocket ?** On n'a besoin que du sens serveur → navigateur. SSE est plus simple,
passe par HTTP normal et se reconnecte tout seul.

**Si Redis tombe ?** L'article est quand même écrit et enregistré. Seul le direct manque (503).

**Si l'API a plusieurs copies (pods) ?** Le worker publie dans Redis ; la copie qui tient la connexion du
navigateur est abonnée : ça marche quelle que soit la copie.

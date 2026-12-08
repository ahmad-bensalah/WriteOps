# Étape 9 — Le RAG avec Qdrant (handbook §14)

> **En simple**
> On donne à l'agent une **bibliothèque de vraies news** (celles de l'équipe 1).
> Avant d'écrire, l'agent **cherche** dans cette bibliothèque les morceaux de news qui parlent du même sujet.
> Le rédacteur s'en sert comme **contexte**, et le vérificateur s'en sert comme **preuves**.
> Tout tourne **en local** (3 modèles sur ton PC) : gratuit, sans quota, même sans internet.

**L'histoire :** Sara envoie un communiqué sur la pension des anciens mineurs. L'agent demande
« Mineworkers' Pension Scheme £1.2 billion transfer ». La recherche trouve 3 morceaux d'une vraie
news gov.uk (envoyée par l'équipe 1). Le vérificateur confirme alors *« plus de 100 000 anciens
mineurs concernés »* avec la preuve `f85540b05f10-0`, un fait qui **n'était pas** dans le communiqué.

**À retenir (présentation) :**
1. **Deux chemins** : l'**indexation** (news → morceaux → vecteurs → Qdrant) et la **recherche**
   (question → hybride → juge → 6 morceaux avec leur URL).
2. **Recherche hybride** : le **sens** (e5) + les **mots exacts** (BM25), fusionnés par **RRF** ;
   puis un **juge** (reranker) relit les 30 candidats et garde les 6 meilleurs.
3. **Mesuré** : hit rate@6 et MRR sur 40 questions, pour 3 versions (naïve → hybride → juge).

> Les bases (sens, BM25, HNSW, juge, chunking) sont aussi expliquées dans la
> [Partie 2 du deep dive](07-agent-and-rag-deep-dive.md#partie-2--le-rag-qdrant-version-avancée).
> Cette page explique **ce qui a été construit** et **comment le vérifier**.

---

## 1. La vue d'ensemble

```mermaid
flowchart LR
    subgraph T1["Équipe 1"]
        F[Flux gov.uk] --> P[poller]
    end
    P -->|news.article.ingested| K[(Kafka)]
    subgraph IDX["INDEXATION — rag/indexer.py (make indexer)"]
        K --> R[lire l'événement]
        R --> C["découper<br/>~400 tokens"]
        C --> E["2 vecteurs<br/>sens + mots"]
        E --> Q[(Qdrant<br/>news_chunks)]
    end
    subgraph AG["RECHERCHE — nœud research de l'agent"]
        L["LLM : 2-3 requêtes courtes"] --> H["recherche hybride<br/>(par requête)"]
        H --> J["juge : 1 seule fois<br/>30 → 6"]
        J --> W["write + fact_check"]
    end
    Q --> H
    G["data/guidelines/*.md"] --> Q2[(Qdrant<br/>editorial_guidelines)]
    Q2 --> H
```

**Ce qu'il faut comprendre :** deux programmes différents. L'**indexeur** tourne en continu et
remplit la bibliothèque. L'**agent** la lit quand il prépare un article. Ils ne se parlent pas
directement : Qdrant est entre les deux.

---

## 2. Les 3 modèles locaux (dans `models/`)

| Modèle | Rôle | Taille | Détail important |
|---|---|---|---|
| `intfloat/multilingual-e5-large` | le **sens** (1024 nombres) | 2,1 Go | lit 512 tokens ; en/fr/ar ; exige les préfixes `query:` / `passage:` (fastembed ne les met pas : **nous** les ajoutons) |
| `Qdrant/bm25` | les **mots exacts** | 112 Ko | un document et une question sont pondérés différemment (`embed` / `query_embed`) |
| `BAAI/bge-reranker-v2-m3-int8` | le **juge** | 561 Mo | multilingue ; int8 = compressé ; ~0,3 s par morceau sur CPU |

- Téléchargement une seule fois : `make models` (2,7 Go). Le dossier `models/` est dans le `.gitignore`.
- Ensuite le code les charge **hors ligne** (`HF_HUB_OFFLINE=1`).
- **Pourquoi local** et pas Groq/OpenRouter : Groq n'a aucun modèle d'embeddings ; une API consommerait
  le quota gratuit, peut tomber, et changer de modèle obligerait à tout réindexer.

---

## 3. L'indexation, pas à pas

```mermaid
flowchart TB
    EV["Événement Kafka de l'équipe 1<br/>payload = texte JSON"] --> PA{"parse_news_event()"}
    PA -->|"pas de texte"| S1[ignoré]
    PA -->|"langue ≠ en/fr/ar"| S2[ignoré]
    PA -->|OK| CH["chunk_text()<br/>par paragraphes, ≤ 400 tokens,<br/>chevauchement 60"]
    CH --> TI["titre + morceau<br/>(en-tête de contexte)"]
    TI --> DV["vecteur sens<br/>'passage: ...'"]
    TI --> SV["vecteur BM25"]
    DV --> UP["upsert Qdrant<br/>id = uuid5(doc_id:n°)"]
    SV --> UP
    UP --> DEL["supprimer les anciens morceaux<br/>en trop du même article"]
    DEL --> CM[commit Kafka]
```

| Étape | Fichier | Pourquoi |
|---|---|---|
| Lire l'événement | `rag/indexer.py` `parse_news_event()` | le `payload` de l'équipe 1 est un **texte JSON** (leur format Phase 1) ; on prend `content`, sinon `summary` |
| Découper | `rag/chunking.py` | un article de 3 000 mots = trop de sujets dans un seul vecteur ; e5 ne lit que 512 tokens |
| Compter les tokens | `rag/embeddings.py` `count_tokens()` | avec **le vrai tokenizer du modèle** : « 400 tokens » = 400 tokens pour e5 |
| En-tête de contexte | `rag/indexer.py` `build_points()` | un morceau qui dit « the scheme » est quand même trouvé par « miners pension » grâce au titre |
| Id déterministe | `rag/store.py` `point_id()` | le même événement reçu 2 fois **écrase** au lieu de dupliquer |
| Nettoyage | `index_doc()` | un article devenu plus court ne laisse pas de vieux morceaux |
| Commit après l'écriture | `run_forever()` | si l'indexeur meurt, l'événement revient et est simplement réécrit |

**Le découpage, avec un exemple :**

```mermaid
flowchart LR
    A["§1 (120 tokens)"] --> M1["Morceau 0<br/>§1 + §2 + §3<br/>= 380 tokens"]
    B["§2 (130 tokens)"] --> M1
    C["§3 (130 tokens)"] --> M1
    D["§4 (150 tokens)"] --> M2["Morceau 1<br/>fin du morceau 0 (≤ 60 tokens)<br/>+ §4 + §5"]
    E["§5 (140 tokens)"] --> M2
```

Un paragraphe n'est **jamais coupé** s'il tient. Un paragraphe géant est coupé par phrases.

---

## 4. Qdrant : ce qui est stocké

| | `news_chunks` | `editorial_guidelines` |
|---|---|---|
| Contenu | les news de l'équipe 1 | le guide de style (`data/guidelines/`, 5 fichiers) |
| Vecteurs | `dense` (1024, cosinus) + `bm25` (sparse, IDF ajouté par Qdrant) | pareil |
| Payload | `doc_id`, `chunk_id`, `chunk_no`, `url`, `title`, `text`, `language`, `published_at`, `source`… | pareil |
| Index de payload | `language`, `published_at`, `doc_id` | pareil |

- **Les filtres sont appliqués pendant la recherche**, pas après (grâce aux index) : on obtient
  vraiment 30 candidats récents en anglais, et pas « 30 candidats dont 2 restent après le filtre ».
- `chunk_id` (ex. `f85540b05f10-0`) est **l'identifiant que le LLM cite** comme preuve.
- Si la collection a été créée avec un autre modèle (autre taille de vecteur) → erreur claire
  `WrongVectorSize` : on ne mélange jamais deux modèles.
- Dashboard : http://localhost:6333/dashboard

---

## 5. La recherche dans l'agent (nœud `research`)

```mermaid
sequenceDiagram
    participant N as nœud research
    participant L as LLM (gpt-oss-20b)
    participant R as retriever (rag/retriever.py)
    participant Q as Qdrant
    participant J as juge (reranker)
    N->>L: faits + outils
    L-->>N: search_news("Mineworkers Pension Scheme £1.2 billion")
    N->>R: search_news (hybride)
    R->>Q: sens top 30 + BM25 top 30, filtres langue + 30 jours, fusion RRF
    Q-->>R: 30 candidats
    R-->>N: candidats (le LLM voit les 5 premiers)
    L-->>N: search_news("former miners pension Chancellor")
    Note over N,L: maximum 4 recherches
    L-->>N: "done"
    N->>J: les 30 meilleurs candidats de TOUTES les recherches,<br/>comparés au sujet (titre + 3 faits)
    J-->>N: notes → on garde les 6 meilleurs (note ≥ -3)
```

**Pourquoi le juge une seule fois ?** Il met ~9 s pour 30 morceaux sur ton CPU. Une fois par
recherche = jusqu'à 4 × 9 s = 36 s. Une fois à la fin = **9 s**, avec la **même règle** du handbook
(« 30 candidats → juge → 6 meilleurs »).

**Pourquoi un seuil (-3) ?** On gardait toujours 6 morceaux, même hors sujet (le juge leur donnait
-7 ou -8). Le rédacteur recevait alors du bruit (un discours du MI6 dans un article sur les mineurs).
Maintenant : un morceau noté sous -3 (≈ moins de 5 % de chances d'être utile) n'est pas transmis.

**La fusion RRF, en 1 ligne :** `score = 1/(60 + rang_sens) + 1/(60 + rang_BM25)`.
Un morceau bien classé **dans les deux** listes passe devant.

---

## 6. Si Qdrant est en panne (T2-AC5)

```mermaid
flowchart LR
    Q{"Qdrant répond ?"} -->|oui| OK["6 morceaux + URL<br/>preuves pour le fact-check"]
    Q -->|non| D["rag_unavailable = True<br/>+ avertissement :<br/>'Related news search is unavailable'"]
    D --> W["l'article est QUAND MÊME écrit"]
    W --> F["fact-check : 'unsupported' → 'unverified'"]
```

Vérifié le 2026-12-07 : `docker compose stop qdrant` → l'agent a écrit l'article, s'est mis en pause
à `human_review`, avec `rag_unavailable = True` et l'avertissement.

---

## 7. L'endpoint pour l'équipe 3

`GET /api/v1/retrieval/search?q=...&language=en&days=30&k=6&mode=rerank`

| Paramètre | Défaut | Rôle |
|---|---|---|
| `q` | — | la question (2 à 300 caractères) |
| `language` | `en` | filtre `en` / `fr` / `ar` |
| `days` | 30 | news des N derniers jours ; `0` = toutes |
| `k` | 6 | nombre de résultats (1 à 30) |
| `mode` | `rerank` | `dense` / `hybrid` / `rerank` |

- Réservé aux utilisateurs connectés (tous les rôles). Qdrant en panne → **503**.
- L'équipe 3 envoie ses questions ici et calcule Ragas (context precision / recall).

---

## 8. L'évaluation (`make eval-retrieval`)

40 questions écrites à la main (`data/retrieval_eval.jsonl`), 2 niveaux :
- **article** (22) : le bon article est-il dans les 6 premiers ? (questions reformulées, mots exacts,
  pièges entre 2 articles proches, questions **en français** sur des news en anglais)
- **fait** (18) : le morceau qui **contient la réponse** (« 1,886 political prisoners ») est-il dans les
  6 premiers ? C'est ce dont le fact-check a besoin.

| Mesure | Signification |
|---|---|
| **Hit rate@6** | part des questions trouvées dans le top 6 |
| **MRR** | moyenne de 1/rang : 1er = 1 ; 2e = 0,5 ; 3e = 0,33 ; absent = 0 |

**Résultats :** voir [09-retrieval-eval.md](09-retrieval-eval.md) (généré par le script, avec le
détail question par question).

RESULTS_PLACEHOLDER

---

## 9. Fichiers

| Fichier | Quoi |
|---|---|
| `rag/chunking.py` | découpage par paragraphes, ≤ 400 tokens, chevauchement 60 |
| `rag/embeddings.py` | les 2 vecteurs (sens + mots exacts), préfixes e5, compteur de tokens |
| `rag/rerank.py` | le juge |
| `rag/store.py` | collections Qdrant, index, ids déterministes, `chunk_id` |
| `rag/indexer.py` | l'indexeur Kafka → Qdrant + le guide de style (`make indexer`) |
| `rag/retriever.py` | la recherche : `dense` / `hybrid` / `rerank`, filtres, juge, seuil |
| `agent/nodes/research.py` | recherches du LLM (hybride) + **juge une seule fois** à la fin |
| `agent/worker.py` | `default_retriever()` : branche Qdrant dans l'agent (charge les modèles au démarrage) |
| `api/app/routers/retrieval.py` | `GET /api/v1/retrieval/search` pour l'équipe 3 |
| `api/app/config.py` | tous les réglages `RAG_*` (modèles, tailles, seuils) |
| `data/team1_sample/` | 20 **vraies** news, faites par le poller de l'équipe 1 |
| `data/guidelines/` | le guide de style (chiffres, titres, citations, ton, sources) |
| `data/retrieval_eval.jsonl` | les 40 questions d'évaluation |
| `data/sample_press_release_uk.json` | communiqué de test lié à une news (démo) |
| `scripts/download_models.py` | télécharge les 3 modèles (`make models`) |
| `scripts/export_team1_sample.py` | refait `data/team1_sample/` avec le poller de l'équipe 1 |
| `scripts/replay_team1.py` | envoie ces news dans Kafka (`make replay-news`) |
| `scripts/eval_retrieval.py` | le tableau hit@6 / MRR (`make eval-retrieval`) |
| `deploy/docker-compose.dev.yml` | Qdrant passé en **v1.20.3** (même version que la bibliothèque Python) |
| tests | `test_rag_chunking.py`, `test_research_rerank.py` (unit), `test_rag_qdrant.py`, `test_retrieval_api.py` (vrai Qdrant / API) |

---

## 10. Comment vérifier toi-même

```bash
make dev-up                # Qdrant, Kafka, Postgres...
make models                # une seule fois (2,7 Go)
make indexer               # terminal 1 : l'indexeur (laisse-le tourner)
make replay-news           # terminal 2 : envoie les 20 news de l'équipe 1
# -> Qdrant : 78 morceaux dans news_chunks, 5 dans editorial_guidelines
make eval-retrieval        # le tableau (≈ 6 min à cause du juge)
make agent-demo ARGS="--file data/sample_press_release_uk.json"   # l'agent avec RAG
make test                  # 136 tests
```

**Panne de Qdrant (T2-AC5) :**
```bash
docker compose -f deploy/docker-compose.dev.yml stop qdrant
make agent-demo ARGS="--file data/sample_press_release_uk.json"   # écrit quand même + avertissement
docker compose -f deploy/docker-compose.dev.yml start qdrant
```

---

## 11. Décisions et limites (à dire honnêtement)

| Sujet | Décision / limite |
|---|---|
| Modèles | locaux (fastembed) ; Groq n'a pas d'embeddings ; OpenRouter a 3 modèles gratuits (option future) |
| Juge | une fois par article (≈ 9 s) au lieu d'une fois par recherche (≈ 36 s) |
| Seuil du juge | -3 : réglage de départ, à ajuster avec plus de données |
| Petit corpus | 20 news / 78 morceaux : la recherche est déjà presque parfaite, donc le juge n'améliore pas encore le score ; son intérêt apparaît avec des milliers de morceaux |
| Filtre de langue | une news en anglais n'est pas proposée pour un communiqué en français (règle du handbook) ; le modèle saurait le faire (vérifié : questions en français → news en anglais) |
| Volume Qdrant | les données sont **recalculables** depuis Kafka (`make replay-news`) : pour la mise à jour 1.15 → 1.20, on a repris un Qdrant vide et réindexé |
| Pas fait exprès | découpage sémantique (plus lent, peu utile sur des news propres), HyDE, GraphRAG |

---

## 12. Questions possibles

| Question | Réponse |
|---|---|
| Pourquoi hybride et pas seulement les vecteurs ? | Le sens rate les noms, sigles et chiffres exacts ; BM25 les trouve. Mesuré : au niveau « fait », l'hybride fait passer la question « Autumn Budget security » de la 6e à la 1re place. |
| Pourquoi un juge si l'hybride suffit ici ? | Sur 78 morceaux, oui. Sur des milliers, beaucoup de morceaux se ressemblent : le juge, qui lit la question **et** le morceau ensemble, les départage. |
| Comment éviter les doublons ? | id = uuid5(doc_id:n°) → le même morceau a toujours le même id → réécriture. |
| Et si on change de modèle ? | La taille des vecteurs change → `WrongVectorSize` → on supprime la collection et on réindexe depuis Kafka. |
| Le LLM peut-il inventer une source ? | Non : le fact-check supprime tout identifiant qui n'est pas dans les morceaux trouvés (étape 7). |

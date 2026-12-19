# Étape 8 — Le worker Kafka + la validation humaine (handbook §12.2, §23)

> **En simple**
> L'API ne fait pas tourner l'IA : elle répond tout de suite **202** et écrit un événement.
> Le **worker** est un programme à part qui lit les événements dans Kafka, lance l'agent (étape 7),
> enregistre le brouillon, puis **attend** la décision humaine sans bloquer quoi que ce soit.
> S'il est tué au milieu, un autre worker **reprend là où il s'est arrêté**.

**L'histoire :** Sara soumet son communiqué → l'API répond 202 (`QUEUED`) → le relay envoie
`press-release.received` dans Kafka → le worker le lit, passe l'article en `GENERATING`, lance l'agent
→ l'agent s'arrête à `human_review` → le worker enregistre le brouillon (`DRAFT_READY`).
Sara ouvre l'article (`IN_REVIEW`), Karim l'approuve (`APPROVED`) → l'événement `article.reviewed` arrive
→ le worker reprend le graphe → `finalize` → l'exécution est `completed`.

**À retenir (présentation) :**
1. Le worker lit 3 topics et **décide** quoi faire en regardant 2 choses : le **statut** en base et le
   **checkpoint** du graphe.
2. L'offset Kafka est validé **seulement après** la pause ou la fin → un worker tué = le message revient
   → le checkpoint évite de refaire le travail (**T2-AC2**, vérifié avec un vrai `kill -9`).
3. Chaque enregistrement = **une transaction** (brouillon + affirmations + exécution + événements).

---

## Les 3 événements que le worker lit

| Topic | Envoyé par | Le worker fait |
|---|---|---|
| `press-release.received` | API (soumission ou retry) | lance l'agent, ou **continue** après un crash |
| `article.regeneration-requested` | API (`POST /articles/{id}/regenerate`) — **nouveau, interne à AI Application** | reprend le graphe avec « regenerate » + les instructions |
| `article.reviewed` (`approved`) | API (l'éditeur approuve) | reprend le graphe avec « approve » → `finalize` |

Seuls les événements avec `source = "writeops-api"` sont traités (Data Platform publie aussi des communiqués
venant de flux RSS : le worker les ignore).

## La table de décision (`decide()`, une fonction pure, testée seule)

| Situation | Action |
|---|---|
| article inconnu, ou `execution_id` ancien (une régénération a eu lieu depuis) | `skip` |
| communiqué, statut `QUEUED`, aucun checkpoint | `start` |
| statut `QUEUED`/`GENERATING`, checkpoint **au milieu** | `continue` (un worker est mort ici, ou retry après échec) |
| graphe en pause **pour cette exécution**, mais statut encore `GENERATING` | `save_pause` (le worker est mort juste avant d'enregistrer : on enregistre, **sans appel LLM**) |
| régénération demandée, graphe en pause sur l'ancienne exécution | `regenerate` |
| `article.reviewed` approuvé, graphe en pause | `approve` |
| tout le reste (déjà fait, message reçu deux fois) | `skip` |

## Fichiers

| Fichier | Quoi | Pourquoi |
|---|---|---|
| `agent/worker.py` | `decide()` + `AgentWorker.handle()` + la boucle Kafka (`make worker`) | séparer la décision (pure), l'exécution et Kafka → chaque partie se teste seule |
| `api/app/services/generation.py` | ce que le worker écrit : `start_run`, `draft_ready`, `execution_done`, `run_failed` | une transaction par fonction ; chaque fonction peut être appelée 2 fois sans dégât |
| `api/app/services/events.py` | + `article.generated`, `agent.execution.completed`, `article.regeneration-requested` | format de Data Platform, `event_id` déterministe |
| `api/app/services/articles.py` | + transition `regenerate` → `QUEUED`, nouvelle exécution ; `prompt_version` rempli dans `article.published` et `feedback.received` | LLMOps sait quel prompt a produit chaque article |
| `api/app/routers/articles.py` | `POST /articles/{id}/regenerate` (202) | le journaliste demande une réécriture avec des instructions |
| `schemas/avro/article_regeneration_requested.avsc`, `scripts/create_topics.py` | le nouveau topic + son schéma | commande interne pour le worker |
| `api/alembic/versions/d2b4e6f8a0c1_...` | `fact_checks.verdict` accepte `unverified` | Qdrant en panne ≠ « pas de preuve » |
| `agent/nodes/__init__.py` | chaque appel LLM est marqué avec son `execution_id` | les tokens d'une exécution sont comptés même après un crash (ils sont dans le checkpoint) |

## Le flux, avec le code

```python
# agent/worker.py — la boucle (simplifiée)
msg = consumer.poll(1.0)
envelope = deserialize(msg.value(), ...)            # Avro -> dict
outcome = await worker.handle(msg.topic(), envelope)
consumer.commit(message=msg, asynchronous=False)    # SEULEMENT maintenant
```

```python
# AgentWorker.handle — décider, puis lancer
snapshot = await self.graph.aget_state(thread(article_id))       # le checkpoint
decision = decide(event_type, payload, status, current, snapshot)
if decision.action == "start":      graph_input = start_state(article)
elif decision.action == "continue": graph_input = None            # "continue où tu en étais"
elif decision.action == "regenerate":
    graph_input = Command(resume={"action": "regenerate", "instructions": ...},
                          update={"execution_id": execution_id})  # nouvelle exécution
else:                               graph_input = Command(resume={"action": "approve"})
```

```python
# AgentWorker._run — exécuter et enregistrer
async for update in self.graph.astream(graph_input, thread(article_id), context=ctx,
                                       stream_mode="updates"):
    nodes.append(...)                                   # log "node done" pour chaque nœud
...
except Exception as e:                                  # un nœud a échoué après ses retries
    status = "budget_exceeded" if isinstance(e, BudgetExceeded) else "failed"
    await generation.run_failed(...)                    # FAILED, le journaliste peut faire retry
...
if snap.interrupts:                                     # pause à human_review
    await generation.draft_ready(...)                   # DRAFT_READY
```

**Erreur ≠ crash :**
- une **erreur** (les 3 fournisseurs LLM en panne, budget dépassé) est attrapée → `FAILED` + événement ;
  l'offset est validé ; le journaliste clique « retry » → le graphe **continue depuis le nœud qui a échoué**.
- un **crash** (`kill -9`, panne de la machine) n'est pas attrapé → pas de commit → Kafka redonne le
  message → `continue`.

**Pourquoi un seul worker par article ?** Tous les messages d'un article ont la clé `article_id` → même
partition Kafka → dans un groupe de consommateurs, une partition n'est lue que par un seul worker.

## Comment vérifier

```bash
make dev-up && make migrate && make topics
make test                       # 106 tests
make api                        # terminal 1
make relay                      # terminal 2
make worker                     # terminal 3 — soumettre un communiqué dans Swagger (/docs)
```

**Résultat réel (2026-12-06, modèles gratuits Groq) :**
1. Communiqué soumis → 202. Le worker 1 fait `extract → research → write → fact_check → editorial → write`.
2. `kill -9` pendant le 2e `fact_check` → l'article reste `GENERATING` (pas de commit Kafka).
3. Worker 2 démarré : `event continue "a previous worker stopped here"` → `fact_check → editorial →
   draft ready`. **`extract`, `research` et `write` n'ont pas été refaits.** ✅ T2-AC2
4. En base : `DRAFT_READY`, exécution `awaiting_review`, `article-writer:1`, `groq/openai/gpt-oss-120b`,
   9 472 tokens en entrée (y compris ceux du worker 1, grâce au checkpoint), 10 `supported` + 4 `unverified`.
5. Sara ouvre, Karim approuve → `human_review → finalize` → `APPROVED` / exécution `completed`.

**Limite connue :** `latency_ms` compte le temps des workers qui ont **terminé** leur passage ; le temps
du worker tué est perdu (il n'a rien pu enregistrer).

## Questions possibles

| Question | Réponse |
|---|---|
| Pourquoi un worker séparé de l'API ? | L'IA prend 20-90 s ; l'API doit répondre tout de suite (202). On peut lancer plusieurs workers. |
| Et si le même message arrive deux fois ? | `decide()` voit que c'est fait → `skip`. Les fonctions de `generation.py` vérifient le statut avant d'écrire. |
| Pourquoi un nouveau topic pour la régénération ? | C'est une commande avec des instructions ; aucun événement de Data Platform ne la porte. Interne à AI Application. |
| Pourquoi une nouvelle exécution pour une régénération ? | Nouveau coût, nouvelles affirmations, nouvelle trace Langfuse : LLMOps compare les deux. |
| Que se passe-t-il si le worker meurt après la pause mais avant d'enregistrer ? | Le message revient ; `decide()` → `save_pause` : on enregistre le brouillon depuis le checkpoint, sans appel LLM. |

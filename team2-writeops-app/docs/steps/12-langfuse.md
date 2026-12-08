# Étape 12 — Langfuse, registre de prompts, classifier (handbook §12.3, §16.2, §24)

## En mots simples

Langfuse est un **journal de bord de l'IA**. Pour chaque article, on y voit tout ce que l'agent a
fait : chaque étape (extract, research, write…), chaque appel au modèle, le prompt utilisé (nom +
version), les tokens, le coût et la durée. L'équipe 3 s'en sert pour comparer les versions de
prompts et améliorer la qualité. Le **classifier** de l'équipe 4 devine le type de correction
faite par la journaliste (erreur de fait, style…) et pré-coche les tags du feedback.

## L'histoire

Sara envoie son communiqué. Le worker ouvre une **trace** dont l'id est l'`execution_id`. Chaque
nœud du graphe devient un **span** ; chaque appel LLM, une **generation** avec le prompt
`article-writer` v1. Sara corrige le texte puis donne son feedback : le classifier a déjà coché
« Missing info ». L'équipe 3 retrouve la trace grâce à l'`execution_id` présent dans les événements.

## À retenir

1. **Trace id = execution_id, session = article_id** : on relie feedback, événements Kafka et traces.
2. **Tout est optionnel** : clés Langfuse vides → pas de traces ; classifier absent ou lent
   (> 500 ms) → pas de tags. L'app marche toujours.
3. **Prompts : un seul réglage** `PROMPT_BACKEND=file | langfuse`. Même code dans l'agent.

## Ce que l'équipe 3 voit dans Langfuse

```
trace "article-generation"      id = execution_id · session = article_id · tags [env, action]
 ├── span "extract"              un span par nœud (nom = nom du nœud)
 │    └── generation "fast"      modèle qui a répondu, tokens, coût, durée,
 │                               prompt_name + prompt_version (T2-AC4), fallback utilisé
 ├── span "research" …
 ├── span "write"
 │    └── generation "writer"    le texte complet (même en streaming)
 └── span "human_review"         « paused: waiting for human review » (pas une erreur)
```

Une réécriture (« Rewrite with AI ») = une **nouvelle** trace (nouvel `execution_id`) dans la **même**
session (même article). L'approbation ajoute le span `finalize` à la trace de l'exécution.

## Fichiers

| Fichier | Quoi | Pourquoi |
|---|---|---|
| `agent/tracing.py` | **le seul fichier qui importe langfuse** : `run()` (trace), `traced_node()` (span), `start_generation()` (appel LLM), `use_prompt()` | tout au même endroit ; sans clés, tout est « no-op » |
| `agent/graph.py` | chaque nœud est enveloppé : `tracing.traced_node(nom, fn)` | span = nom du nœud ; `functools.wraps` garde la signature (LangGraph passe `runtime`) |
| `agent/worker.py` | `with tracing.run(execution_id, article_id, action)` autour du run ; `flush()` à l'arrêt | une trace par exécution ; les dernières traces partent avant la fin du process |
| `agent/llm/litellm_provider.py` | une *generation* par appel (`generate` et `stream`), erreurs marquées `ERROR` | modèle réel, tokens, coût, durée |
| `agent/prompts_client.py` | `get()` signale le prompt à `tracing` ; nouveau `LangfusePromptClient` | version du prompt dans la trace ; registre Langfuse = un réglage |
| `scripts/push_prompts_to_langfuse.py` (`make prompts-push`) | copie `prompts/*.yaml` dans le registre Langfuse avec les labels de `labels.yaml` | remplace l'équipe 3 en dev ; relancer ne change rien |
| `api/app/services/classifier.py` | `POST /v1/classify` de l'équipe 4, 500 ms max, toute erreur → `[]` | contrat du handbook de l'équipe 4 §7 |
| `api/app/routers/feedback.py` | `GET /articles/{id}/suggested-tags` | le formulaire pré-coche les tags |
| `api/app/services/articles.py` | le feedback enregistre `auto_tags` (avant : toujours `[]`) | l'équipe 3/4 compare tags humains et tags du modèle |
| page article (web) | tags suggérés pré-cochés, avec une petite étincelle | §16.2 : « the journalist confirms or changes them » |
| `deploy/docker-compose.langfuse.yml` (`make langfuse-up`) | un **Langfuse local** (6 conteneurs) | le vrai est celui de l'équipe 3 ; il fallait un serveur pour vérifier |
| `tests/conftest.py` | les tests coupent Langfuse et le classifier | un test ne doit jamais appeler un vrai service |
| `tests/unit/test_step12_hooks.py` | 6 tests : classifier (ok, en panne, lent, rien changé), trace id, signature des nœuds | |

## Comment l'activer

```bash
make langfuse-up                # Langfuse local : http://localhost:3000 (dev@writeops.dev / langfuse-dev)
# dans .env :
LANGFUSE_HOST=http://localhost:3000
LANGFUSE_PUBLIC_KEY=pk-lf-team2-dev
LANGFUSE_SECRET_KEY=sk-lf-team2-dev
make prompts-push               # optionnel : prompts dans le registre
# PROMPT_BACKEND=langfuse       # optionnel : l'agent lit les prompts dans Langfuse
make worker                     # relancer le worker, puis générer un article
```

Avec le serveur de l'équipe 3 : seulement `LANGFUSE_HOST` et les 2 clés changent.

## Questions possibles

- **Pourquoi l'execution_id comme id de trace ?** Il est déjà dans `agent.execution.completed`
  (`langfuse_trace_id`) et dans `executions` : l'équipe 3 relie tout sans table de correspondance.
- **Et si Langfuse est en panne ?** Le SDK envoie en arrière-plan ; s'il n'y arrive pas, il jette
  les traces. L'agent ne ralentit pas et n'échoue pas.
- **Pourquoi 500 ms pour le classifier ?** Règle des deux handbooks : la journaliste ne doit pas
  attendre. Trop lent = pas de suggestion, c'est tout.
- **Pourquoi human_review n'est pas en erreur ?** LangGraph met le graphe en pause avec une
  exception (`GraphInterrupt`) ; `traced_node` la reconnaît et note « paused ».

## Vérification

- Tests : **154 verts** (dont 6 nouveaux), tracing coupé dans les tests.
- `make prompts-push` : 5 prompts créés en v1 avec les labels `production` + `staging` ; relancé → « already
  there », rien de changé.
- **Run réel (2026-12-08)**, worker avec `PROMPT_BACKEND=langfuse` (prompts lus dans Langfuse), modèles
  gratuits : article prêt en 92 s, puis la trace lue par l'API publique de Langfuse :

| Ce qu'on vérifie | Résultat |
|---|---|
| id de la trace = execution_id | `7ffe4298e56945e9aba55290596e1d57` = `current_execution_id` ✅ |
| session = article_id | `article-e8aaa3f9-…` ✅ |
| nom + tags | `article-generation`, `[dev, start]` ✅ |
| un span par nœud | extract, research, write, fact_check, editorial, write, fact_check, editorial, human_review ✅ (2 tours d'édition) |
| generations (T2-AC4) | 13 appels, chacun avec modèle, tokens, **prompt_name + prompt_version**, et **lié au prompt du registre** (`promptId`) ✅ |
| fallback visible | 2 appels répondus par `openrouter/nvidia/nemotron-3.5-lightning:free` (Groq limité) ✅ |
| human_review | `paused: waiting for human review`, pas d'erreur ✅ |

**T2-AC4 coché.**

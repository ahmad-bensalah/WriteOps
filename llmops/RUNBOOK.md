# LLMOps runbook: first full run

These are the ordered commands for the first end-to-end run of LLMOps with the AI application.
**None of the steps below has been run yet** (2026-12-19). Only the offline unit tests and the
fake-LLM smoke run have run. Tick each acceptance criterion when its check passes, and write
what you saw in [PROGRESS.md](PROGRESS.md).

Run every command from the folder named in its heading. Each `make` target prints what it does.

## 0. Before you start

| Need | Check |
|---|---|
| Docker with ~8 GB free RAM | `docker info` |
| uv | `uv --version` |
| Free-model keys (Groq, OpenRouter, NVIDIA) | in `ai-application/.env` and `llmops/.env` |
| `JWT_SECRET`, `DEMO_USER_PASSWORD` | in `ai-application/.env`; the same `JWT_SECRET` goes in `llmops/.env` |

### Ports

The AI application's dev stack and the data-platform stack bind the **same** host ports. Run
only one of them at a time.

| Port | AI application dev stack | Data-platform stack | Langfuse stack |
|---|---|---|---|
| 5432 | postgres (`writeops_app`, + `llmops`) | postgres (Iceberg catalog, Airflow) | |
| 9092 / 19092 / 8081 | redpanda | redpanda | |
| 3000 | | grafana (`make monitoring`) | langfuse-web |
| 9090 | | prometheus | langfuse-minio |
| 8000 | app API (`make api`) | | |

The LLMOps registry uses port 8010, which none of the stacks above takes.

This run uses the **AI application dev stack + Langfuse**. The data-platform stack is only
needed for LLMOPS-AC7 (step 9), and that step switches stacks.

On this machine another project's container, `solarskies-redpanda`, holds host port 19092.
Stop it first (`docker stop solarskies-redpanda`), or map Redpanda to another port and set
`KAFKA_BOOTSTRAP_SERVERS` to match.

## 1. Start the AI application (ai-application/)

```bash
make install
make dev-up          # postgres, redpanda, qdrant, redis, pgadmin
make langfuse-up     # http://localhost:3000  login dev@writeops.dev / langfuse-dev
make migrate
make seed-users      # sara (journalist), karim (editor), admin, lina (prompt_reviewer)
make topics          # app topics + Avro schemas, including feedback.received
make prompts-push    # only if PROMPT_BACKEND=langfuse
```

Then, each in its own terminal:

```bash
make api             # :8000
make worker          # the agent
make relay           # app outbox -> Kafka
```

## 2. Configure and start LLMOps (llmops/)

```bash
cp .env.example .env
```

Edit `.env`:

```
LLMOPS_DATABASE_URL=postgresql+psycopg://writeops:writeops@localhost:5432/llmops
LABEL_BACKEND=file                 # same as the app's PROMPT_BACKEND
JWT_SECRET=<same as ai-application/.env>
EVENTS_BACKEND=kafka
KAFKA_BOOTSTRAP_SERVERS=localhost:19092
SCHEMA_REGISTRY_URL=http://localhost:8081
LLM_PROVIDER=litellm
LLM_WRITER_MODELS=<same chain as the app's writer, free models only>
LLM_JUDGE_MODELS=<a free model from ANOTHER family than the writer>
LANGFUSE_HOST=http://localhost:3000
LANGFUSE_PUBLIC_KEY=pk-lf-team2-dev
LANGFUSE_SECRET_KEY=sk-lf-team2-dev
```

```bash
make install         # core + services + lakehouse extras
make verify          # expect: All checks passed, 52 passed
make db              # CREATE DATABASE llmops in team2-dev-postgres-1
make topics          # prompt.candidate.created / .evaluated / prompt.version.promoted
```

Each in its own terminal:

```bash
make registry        # http://localhost:8010/docs
make relay           # LLMOps outbox -> Kafka
make feedback        # feedback.received -> corrections + Langfuse scores
```

Get tokens for the two people the four-eyes rule needs:

```bash
export LINA=$(curl -s -X POST localhost:8000/api/v1/auth/token \
  -d username=lina@writeops.dev -d "password=$DEMO_USER_PASSWORD" | jq -r .access_token)
export ADMIN=$(curl -s -X POST localhost:8000/api/v1/auth/token \
  -d username=admin@writeops.dev -d "password=$DEMO_USER_PASSWORD" | jq -r .access_token)
```

(Both users come from `ai-application/scripts/seed_users.py`.)

## 3. LLMOPS-AC1: every generation is traced

> Every agent generation in Langfuse shows prompt name+version, tokens, cost, latency.

This is the AI application's tracing. LLMOps only checks it.

1. In the web app (`make web`, :3100 or :3000) or with the API, sign in as sara and create one
   article from a press release.
2. Open Langfuse → Traces → `article-generation`.
3. Expect: one generation per node, each with `prompt_name`, `prompt_version` and
   `prompt_label` in its metadata (the writer step shows `article-writer` v1), plus input and
   output tokens, cost (0 for free models) and latency.

- [ ] LLMOPS-AC1

## 4. LLMOPS-AC2: a rating lands on the right trace

> A journalist rating appears as a Langfuse score on the correct trace.

1. As karim (editor), review and publish the article. Then send feedback with a rating and a
   tag, from the web app or with `POST /api/v1/articles/{id}/feedback`.
2. The app's relay sends `feedback.received`. `make feedback` logs `1 new correction(s)`.
3. In Langfuse, open the same trace. Expect a score `journalist_rating` with the rating value,
   and the tags as its comment.
4. Replay check: restart `make feedback` with a new `FEEDBACK_GROUP_ID`. It reads the topic
   from the start, stores nothing new, and the score is still a single score.

- [ ] LLMOPS-AC2

## 5. LLMOPS-AC3: seeded feedback creates a recurring issue

> Seeded feedback (10 "wrong count" corrections over 4 articles, 2 reviewers) produces a
> recurring issue.

```bash
make seed-feedback TO=kafka   # 10 events on feedback.received (the consumer stores them)
make detect
```

Expected:

```
detect: N correction(s) scanned, 1 recurring issue(s)
  C-factual_error-xxxxxx label=factual_error prompt=article-writer:1 size=10 articles=4 reviewers=2 numbers_share=1.0
```

`curl localhost:8010/api/v1/issues` shows the same issue. Without Kafka, `make seed-feedback`
(TO=db) writes straight into the table.

- [ ] LLMOPS-AC3

## 6. Generate and evaluate a candidate

```bash
make generate ISSUE=C-factual_error-xxxxxx
# -> candidate cand-article-writer-YYYYMMDD-01 v2 status=VALIDATED
#    candidates/<id>.yaml, candidates/<id>.exclude
```

Build the evaluation cases. The seed set is fine for a smoke run, but G5 needs real cases:

```bash
make export-cases EXCLUDE=candidates/<id>.exclude    # app_cases.jsonl from published articles
make eval-candidate CANDIDATE=<id> \
  CASES="evaluation/datasets/seed_cases.jsonl evaluation/datasets/app_cases.jsonl" \
  EVAL_ARGS="--judge"
make gates REPORT=reports/<id>.json
```

Expected today: **G5=False** (fewer than 100 regression and 30 targeted cases) and so
`gates_passed=False`, with the candidate `REJECTED`. This is correct: the gate does its job.
To walk the rest of the flow during the demo, lower the minimums **explicitly** and say so:

```bash
make eval-candidate CANDIDATE=<id> EVAL_ARGS="--judge --min-regression 4 --min-targeted 3"
```

A full run makes 2 writer calls per case, plus 2 judge calls with `--judge`. The seed set is 9
cases, so 36 calls. Watch the free-tier rate limits.

## 7. LLMOPS-AC4: G2 rejects a one-metric win

> A candidate with better target metric but a faithfulness regression is rejected by G2.

The unit test `test_gate_g2_rejects_single_metric_gain` proves the rule. To show it live, write
a candidate that fixes numbers but invents a quote, for example by adding "Always add a short
quote from a local resident." to the system message. Then:

```bash
curl -s -X POST localhost:8010/api/v1/prompts/article-writer/candidates \
  -H "Authorization: Bearer $LINA" -H 'Content-Type: application/json' \
  -d "{\"content\": $(python -c 'import yaml,json,sys;print(json.dumps(yaml.safe_load(open(sys.argv[1]))))' cand-bad.yaml)}"
make eval-candidate CANDIDATE=<id> EVAL_ARGS="--judge --min-regression 4 --min-targeted 3"
```

Expect `G2=False` (faithfulness diff below -0.02) and `gates_passed=False`.

- [ ] LLMOPS-AC4

## 8. LLMOPS-AC5 and LLMOPS-AC6: approval, promotion, rollback

> No label moves to `production` without an approval record by a different user.
> Rollback restores the previous version for the next agent run within 60 s.

The candidate was created by `llmops-improvement-engine` (or by lina, if created over HTTP).

```bash
C=<candidate id>; P=localhost:8010/api/v1/prompts/article-writer/candidates/$C
# the creator approving their own candidate -> 403 (only when lina created it)
curl -s -X POST $P/approve -H "Authorization: Bearer $LINA" -H 'Content-Type: application/json' -d '{"decision":"approve"}'
# promotion before approval -> 409 "... (G6)"
curl -s -X POST $P/promote -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' -d '{"label":"staging"}'
# approval by another person -> APPROVED, prompts/article-writer/v2.yaml appears
curl -s -X POST $P/approve -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' -d '{"decision":"approve","comment":"ok"}'
for L in staging production-canary; do
  curl -s -X POST $P/promote -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' -d "{\"label\":\"$L\"}"; done
# production before the canary result -> 409 "... (G7)"
curl -s -X POST $P/promote -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' -d '{"label":"production"}'
curl -s -X POST $P/canary-result -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' -d '{"passed":true}'
curl -s -X POST $P/promote -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' -d '{"label":"production"}'
# -> {"label":"production","version":2,"previous_version":1}
```

Check: `ai-application/prompts/labels.yaml` shows `article-writer: production: 2`. Create an
article: its Langfuse trace shows `article-writer` v2.

Rollback, then time it:

```bash
date +%T; curl -s -X POST localhost:8010/api/v1/prompts/article-writer/rollback \
  -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' -d '{"label":"production"}'
```

Wait 60 s (the app's prompt cache) and create an article. Its trace shows v1 again. The audit
lists 3 promotions and 1 rollback: `curl localhost:8010/api/v1/prompts/article-writer/audit`.
`rpk topic consume prompt.version.promoted -n 4` shows the 4 events.

**Reset after the demo.** The promotion created `ai-application/prompts/article-writer/v2.yaml`
and changed `labels.yaml` in git. Keep them, or restore with
`git checkout -- ai-application/prompts/labels.yaml` and delete `v2.yaml`.

- [ ] LLMOPS-AC5
- [ ] LLMOPS-AC6

## 9. LLMOPS-AC7: the report names its data and its judge

> Evaluation reports reference an Iceberg snapshot ID and judge model version.

This step needs the data-platform stack and `gold.llm_eval_set`, so it switches stacks:

```bash
# ai-application/
make dev-down
# data-platform/
make up && make topics && make seed && make bronze && make silver silver-feedback gold
# llmops/  (Postgres on :5432 is now the data platform's)
make db POSTGRES=team1-data-postgres-1
make eval-candidate CANDIDATE=<id> EVAL_ARGS="--judge --eval-set --min-regression 4 --min-targeted 3"
jq '{snapshot: .dataset.snapshot_id, eval_set: .dataset.eval_set, judge: .judge}' reports/<id>.json
```

Expect a numeric `snapshot` that is the same as
`SELECT snapshot_id FROM gold.llm_eval_set.snapshots ORDER BY committed_at DESC LIMIT 1`
(`make spark-sql`), and a `judge.model` such as `groq/...`.

Note: the registry tables live in the `llmops` database of whichever Postgres is up. Switching
stacks gives you an empty registry. For one continuous demo, run step 9 first, or set
`LLMOPS_DATABASE_URL` to a SQLite file for the whole run.

- [ ] LLMOPS-AC7

## Stop everything

```bash
# llmops: Ctrl+C on registry, relay, feedback
# ai-application/
make dev-down && make langfuse-down
# data-platform/
docker compose -f deploy/compose/docker-compose.yml --env-file .env down
```

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `401 invalid token` | `JWT_SECRET` differs between the app and LLMOps |
| `PromptNotFound ... production-canary` in the worker | the app asked for a label that has no version: the app does not route canary traffic yet (PROGRESS.md) |
| `Langfuse has v3, file has v2` | the file and Langfuse versions are out of step: run `make prompts-push` in the app before the first promotion |
| `make topics`: container not found | wrong stack up; pass `REDPANDA=...` |
| consumer stores 0 rows | the consumer group already read the topic: use a new `FEEDBACK_GROUP_ID` |
| 429 from Groq | free-tier rate limit: the chain falls back to OpenRouter/NVIDIA; slow down or use fewer cases |

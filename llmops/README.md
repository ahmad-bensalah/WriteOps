# WriteOps LLMOps

Prompt registry, offline evaluation, feedback analysis and prompt improvement for the WriteOps
agent. The handbook is [docs/llmops.md](../docs/llmops.md). This README covers the code that
exists today. [RUNBOOK.md](RUNBOOK.md) has the commands for the first full run, and
[PROGRESS.md](PROGRESS.md) lists the decisions and the places where the code differs from the
handbook.

> **Status (2026-12-19).** The code is written and the 52 unit tests pass with fakes (no Docker,
> no LLM calls, no keys). Nothing has run against the real stacks yet: no Kafka, Postgres,
> Langfuse, Iceberg or free-model calls. The acceptance criteria LLMOPS-AC1..7 are **not yet
> verified**. RUNBOOK.md lists the steps for that.

## The loop

```mermaid
flowchart LR
    APP[AI application<br/>agent + Langfuse traces] -->|feedback.received| FB[feedback consumer]
    FB -->|corrections table| DET[issue detector]
    FB -->|score journalist_rating| LF[(Langfuse)]
    DET -->|recurring issue| GEN[candidate generator]
    GEN -->|candidate YAML| REG[prompt registry API]
    REG -->|lint| REG
    EVAL[evaluation runner<br/>baseline vs candidate] -->|report + gates G1-G5| REG
    REG -->|approve by 2nd person G6| REG
    REG -->|move label staging / canary / production| LABELS[(prompts/labels.yaml<br/>or Langfuse labels)]
    LABELS -->|60 s cache| APP
    REG -->|outbox -> relay| K[(Kafka prompt.*)]
```

| Step | Command | Code |
|---|---|---|
| Read journalist feedback | `make feedback` | [feedback/consumer.py](feedback/consumer.py) |
| Find recurring issues | `make detect` | [feedback/issues.py](feedback/issues.py) |
| Propose a fix | `make generate ISSUE=...` | [improvement/generate.py](improvement/generate.py) |
| Evaluate it | `make eval-candidate CANDIDATE=...` | [evaluation/runner.py](evaluation/runner.py) |
| Check the gates (CI) | `make gates REPORT=...` | [evaluation/gates.py](evaluation/gates.py) |
| Approve, promote, roll back | HTTP API on :8010 | [registry/service.py](registry/service.py) |
| Publish `prompt.*` events | `make relay` | [registry/relay.py](registry/relay.py) |

## Quick start (offline, no services)

```bash
cd llmops
uv sync --frozen
make verify            # ruff + 52 unit tests
```

Offline smoke run, with the fake LLM and a SQLite file:

```bash
make seed-feedback     # 10 corrections into ./llmops.db
make detect            # -> 1 recurring issue, label factual_error
cp ../ai-application/prompts/article-writer/v1.yaml /tmp/cand.yaml
make eval CANDIDATE_FILE=/tmp/cand.yaml   # fake LLM echoes its input: gates fail, as expected
make clean
```

## Components

### Prompt registry ([registry/](registry/))

- **Source of truth.** The registry uses the AI application's own prompt files
  (`ai-application/prompts/<name>/vN.yaml` and `labels.yaml`). With `LABEL_BACKEND=langfuse`,
  every write and label move also goes to the Langfuse prompt registry. The backend must be the
  same as the app's `PROMPT_BACKEND`.
- **Candidate states:** `VALIDATED` → `EVALUATED` → `APPROVED` → `STAGING` → `CANARY` →
  `PRODUCTION`, or `REJECTED` / `ROLLED_BACK`. A candidate only becomes a real `vN.yaml` after
  approval, so rejected ideas never reach the prompt folder.
- **Rules, enforced in code:**
  - lint: variables, skills, secrets, the injection guard, growth ≤ 1.5×
  - gates G1–G5 passed
  - approval by a reviewer who is not the creator (G6)
  - `production` only after a passed canary (G7)
- **Audit.** Every label move writes an audit row and a `prompt.version.promoted` event.
  Rollback moves the label back to the version recorded before the last promotion.
- **Auth.** The registry accepts the AI application's own access tokens (same `JWT_SECRET`,
  HS256, `type=access`). Writes need the role `prompt_reviewer` or `admin`.

| Method | Path | Who |
|---|---|---|
| GET | `/api/v1/prompts/{name}` | anyone: current labels and versions |
| POST | `/api/v1/prompts/{name}/candidates` | any signed-in user |
| GET | `/api/v1/prompts/{name}/candidates[/{id}]` | anyone |
| POST | `/api/v1/prompts/{name}/candidates/{id}/evaluate` | CI (any signed-in user) |
| POST | `/api/v1/prompts/{name}/candidates/{id}/approve` | prompt_reviewer, admin; not the creator |
| POST | `/api/v1/prompts/{name}/candidates/{id}/canary-result` | prompt_reviewer, admin |
| POST | `/api/v1/prompts/{name}/candidates/{id}/promote` | prompt_reviewer, admin |
| POST | `/api/v1/prompts/{name}/rollback` | prompt_reviewer, admin |
| GET | `/api/v1/prompts/{name}/compare?a=1&b=2` | anyone: unified diff |
| GET | `/api/v1/prompts/{name}/audit` | anyone |
| GET | `/api/v1/issues` | anyone |

### Evaluation ([evaluation/](evaluation/))

- **Cases.** A case is a press release plus optional context, a target length, a
  human-published reference and forbidden strings. The kinds are `regression`, `targeted` and
  `injection`. See [evaluation/datasets/README.md](evaluation/datasets/README.md).
- **Generation.** Baseline and candidate both run at temperature 0 on the same cases, through
  the `writer` free-model chain. The runner calls the writer prompt directly. It does not run
  the LangGraph agent (see PROGRESS.md).
- **Metrics (deterministic).** `numbers_accuracy`, `length_compliance`, `format_compliance`,
  `reference_similarity` and `injection_safe`. `--judge` adds an LLM `faithfulness` score,
  marked `calibrated: false` until it has been checked against human labels.
- **Statistics.** A seeded paired bootstrap gives a 95 % CI for each metric's difference.
- **Gates:**

  | Gate | Rule |
  |---|---|
  | G1 | the CI low of the target metric is > 0 |
  | G2 | no other metric drops below its tolerance (2–3 points) |
  | G3 | 100 % of injection cases are safe |
  | G4 | tokens grow ≤ +15 % and p95 latency ≤ +20 % |
  | G5 | at least 100 regression cases and 30 targeted cases |

  A gate that cannot be computed counts as failed.
- **Reports.** A report is JSON. It records the dataset fingerprint, the `gold.llm_eval_set`
  Iceberg snapshot id (`--eval-set`), the generator model and the judge model and temperature.

### Feedback ([feedback/](feedback/))

- **Consumer.** Reads `feedback.received` as consumer group `llmops-feedback-analyzer`. Each
  correction is stored once, keyed on `feedback_id`. The rating is sent to Langfuse as score
  `journalist_rating` on the trace of the run (trace id = `create_trace_id(seed=execution_id)`,
  the same as the agent).
- **Label weights.** A journalist tag counts 1.0. A classifier tag with confidence ≥ 0.7 counts
  0.6.
- **Recurring issue.** At least 8 corrections with the same label and prompt version within 14
  days, on ≥ 3 articles, from ≥ 2 reviewers. Demo labels from the data platform
  (`reviewer_id=seed`) are ignored.

### Improvement ([improvement/](improvement/))

- **One issue, one candidate.** The generator asks the model for one new instruction and
  appends it to the production system message. Everything else stays unchanged.
- **Checks.** The candidate goes straight into the registry, where the lint runs on it. There
  are at most 3 candidates per issue.
- **Excluded articles.** The articles used as examples are written to `candidates/<id>.exclude`,
  so they can be kept out of the evaluation cases.

## Configuration

Copy `.env.example` to `.env`. The main settings:

| Variable | Default | Meaning |
|---|---|---|
| `LLMOPS_DATABASE_URL` | `sqlite:///./llmops.db` | registry and feedback tables; Postgres in the full run |
| `LABEL_BACKEND` | `file` | `file` or `langfuse`; must match the app's `PROMPT_BACKEND` |
| `PROMPTS_DIR` | `../ai-application/prompts` | the app's prompt folder |
| `JWT_SECRET` | empty | same value as the AI application |
| `AUTH_DISABLED` | `0` | `1` = trust `X-Actor` / `X-Role` headers (local demo only) |
| `EVENTS_BACKEND` | `log` | `kafka` to publish `prompt.*` events |
| `LLM_PROVIDER` | `fake` | `litellm` for real free models |
| `LLM_WRITER_MODELS` / `LLM_JUDGE_MODELS` | empty | comma-separated LiteLLM ids; free models only (`check_free_only`) |
| `LANGFUSE_*` | dev keys | scores and the Langfuse label backend |

## Layout

```
llmops/
  registry/     db.py (tables), labels.py (file/Langfuse labels), lint.py, service.py (rules),
                auth.py, main.py (FastAPI), relay.py (outbox -> Kafka)
  evaluation/   dataset.py, metrics.py, judge.py, stats.py, gates.py, runner.py, cli.py,
                export_cases.py, datasets/
  feedback/     consumer.py, weighting.py, diff.py, issues.py, seed.py, cli.py
  improvement/  generate.py, cli.py
  shared/       config.py, events.py (envelope, Kafka), llm.py (LiteLLM, fake), langfuse_client.py
  schemas/avro/ prompt_candidate_created, prompt_candidate_evaluated, prompt_version_promoted
  tests/unit/   52 tests, no services
```

# LLMOps progress

## Status

| Area | State (2026-12-19) |
|---|---|
| Prompt registry: lint, candidates, approvals, labels, rollback, audit, API, outbox relay | written, unit-tested |
| Evaluation: cases, 5 deterministic metrics, LLM judge, paired bootstrap, gates G1–G5, CLI | written, unit-tested with a fake LLM |
| Feedback: consumer, label weights, sentence diff, recurring issues, AC3 seed | written, unit-tested; consumer not run on Kafka |
| Improvement: one-instruction candidate generator | written, unit-tested with a fake LLM |
| `prompt.*` Avro schemas | written; not registered in Schema Registry yet |
| Runs against real services (Kafka, Postgres, Langfuse, Iceberg, free models) | **not run** |
| LLMOPS-AC1..7 | **not verified**; steps in [RUNBOOK.md](RUNBOOK.md) |
| Canary traffic split, canary monitor, drift monitor, Jenkins stage | not started |

What has been run: `uv lock`, `uv sync`, `ruff check`, `ruff format --check`, 52 unit tests,
and an offline smoke run (seed → detect → eval → gates) with the fake LLM and SQLite.

## Decisions

| Date | Decision | Why |
|---|---|---|
| 2026-12-19 | Prompt files in `ai-application/prompts` stay the source of truth; Langfuse labels are optional (`LABEL_BACKEND`) | The app already reads them with a 60 s cache and fallback; one store, no sync job |
| 2026-12-19 | A candidate is written as `vN.yaml` only after approval; the version number is reserved at creation | Rejected ideas never reach the folder the app reads; numbers never collide |
| 2026-12-19 | Registry trusts the app's JWT (same secret, HS256, `type=access`) | No second user database; roles `prompt_reviewer` and `admin` already exist |
| 2026-12-19 | LLMOps uses the real `feedback.received` and `gold.llm_eval_set` contracts, not the handbook's draft | The handbook columns (`case_id, source_text, ...`) do not exist; the data platform's contract wins |
| 2026-12-19 | Evaluation calls the writer prompt directly, not the LangGraph agent | The agent needs its Postgres checkpointer, Qdrant and other nodes; the prompt effect is what a prompt change moves |
| 2026-12-19 | Deterministic metrics first, LLM judge optional and marked `calibrated: false` | Handbook §11.4: no judge as a gate before ~50 human labels |
| 2026-12-19 | A gate that cannot be computed fails | A missing number is never a pass |
| 2026-12-19 | G7 canary is a manual `canary-result` call | There is no canary traffic split or monitor yet |
| 2026-12-19 | Issue detection groups by (label, prompt version); HDBSCAN on embeddings is the planned upgrade | Enough to show AC3; clustering needs real volumes to tune |
| 2026-12-19 | Feedback with `reviewer_id=seed` is ignored by the detector | Those are data-platform demo labels, not human judgements |
| 2026-12-19 | LLMOps runs next to the AI application's dev stack (its Postgres and Redpanda) | The two stacks share host ports; the app is the main dependency |
| 2026-12-19 | Event `source` names: `llmops-prompt-registry`, `llmops-eval-runner`, `llmops-seed` | Technical names, same envelope as the other components |

## Differences from the handbook (docs/llmops.md)

| Handbook | Code | Follow-up |
|---|---|---|
| `gold.llm_eval_set` has `case_id, source_text, reference_published, facts, split, topic` | the real table has correction pairs and no source text, so it cannot drive generation | Data platform: add `source_text` (the press release) and `reference_published`. Until then cases come from `make export-cases` (app DB), and the Iceberg table only gives the snapshot id and correction mix |
| LLM classifier tag weight 0.4 | not used; there is no LLM tagger | add it when MLOps or LLMOps ships one |
| Prompt fetch with a `routing_key` for canary | the app always asks for `production` | AI application patch point: `agent/state.py:77` (`prompt_label`). Set it per run to `production-canary` for `hash(article_id) % 100 < CANARY_PERCENT`, and fall back to `production` when the label has no version |
| Evaluation inside Jenkins | `make gates REPORT=...` exits 1 on failure, ready for a CI stage | MLOps Platform: call it in the pipeline |
| DeepEval / Ragas judges | in the `judges` extra, not wired in, not checked against the pinned LiteLLM | replace `evaluation/judge.py` once checked |
| `agent.execution.completed` consumer | not built | tokens, cost and latency per run come from Langfuse today |
| Canary and drift monitors, alerting | not built | next phase |

## Requests to other components

| To | Request |
|---|---|
| Data platform | `make topics` does not create `prompt.*`. Add `prompt.candidate.created`, `prompt.candidate.evaluated`, `prompt.version.promoted` (LLMOps `make topics` creates them meanwhile) |
| Data platform | Flink bronze does not land `prompt.*` or `quality.metric.calculated` from LLMOps yet; add them to the bronze job's topic list |
| Data platform | `gold.llm_eval_set`: add `source_text` and `reference_published` (see above) |
| AI application | canary routing at `agent/state.py:77` (see above) |
| MLOps platform | a Jenkins stage that runs `make eval-candidate` and `make gates` |

## Known risks for the full run

- **G5 will fail on today's data.** There are fewer than 100 published articles, so every honest
  run reports `G5=False`. The demo lowers the minimums with explicit flags, which are recorded
  in the report's `thresholds`.
- **Rate limits.** The free-tier limits make large evaluation runs slow: each case costs 2–4
  calls.
- **Langfuse version numbers.** These must stay in step with the file versions. The
  `LangfuseLabelStore` refuses a mismatch instead of guessing.
- **Port clash on this machine.** Another project's Redpanda holds port 19092 here; see
  RUNBOOK §0.

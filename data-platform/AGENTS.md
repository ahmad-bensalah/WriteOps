# AGENTS.md — team1-data (WriteOps Data Platform)

> Operating manual for every agent working in this workspace. Read it before changing code.
>
> PLAN.md defines what we are building and in what order. PROGRESS.md records where we are.
> notes/ holds the evidence. This file defines how we work.
>
> Status: Phase 0 — VM provisioned, Docker installed, core Compose stack running (Redpanda,
> MinIO, Postgres). Iceberg REST + Flink/Spark smoke test not yet green.

---

## 1. Mission

team1-data is the data-engineering plane for WriteOps: it ingests news and press-release
events, streams them through Redpanda, lands an immutable bronze layer in MinIO + Iceberg,
and builds the silver/gold tables that feed the AI writing agent's controlled
self-improvement loop.

It exists to deliver:

- A reproducible, deduplicated corpus of ingested articles and events.
- Trustworthy gold.correction_training_set and gold.llm_eval_set with leak-proof time splits.
- Snapshot-pinned datasets so a model's training data can be reproduced exactly.

Success means a fresh checkout can run:

    make up
    make smoke

and produce a queryable Iceberg bronze row from a live RSS item with no manual step.

**Non-goals**

- Exactly-once Flink-to-Iceberg 2PC; use at-least-once + idempotent MERGE.
- Multi-broker Redpanda, per-topic DLQ fan-out, 6 partitions.
- Airflow, OpenLineage, Alertmanager, k3d/Helm for Data Platform.
- Production HA / multi-tenant isolation.

---

## 2. Active workspace

| Path | Role | Rule |
|---|---|---|
| ingest/ | GDELT RSS/DOC pollers, full-text fetch, producer | Implementation |
| schemas/avro/ | Event schemas + envelope | Contract; BACKWARD compat |
| flink/jobs/bronze_writer/ | The one streaming job | Implementation |
| spark/jobs/ | silver/gold batch | Implementation |
| quality/gx/ | Two Great Expectations suites | Implementation |
| deploy/compose/ | Docker Compose stack | Infrastructure |
| cron/ | host cron / systemd timers | Scheduling |
| PLAN.md | Scope, architecture, pins, phases, exit gates | Source of truth for what and why |
| PROGRESS.md | Current phase, decisions, debt, risks, next action | Source of truth for where |
| notes/ | Evidence log: commands, outputs, debugging | Append-only; never rewrite old notes |
| AGENTS.md | Working rules | This file |

The code repository is /home/laborant/team1-data on the iximiuz Labs VM (ubuntu-26-04,
4 vCPU / 9.8 GiB / 79 GB disk). The host workspace /home/jmal/mlops holds the handbook,
council transcript, and implementation plan; it is not a git repository, and no repository is
initialized there. team1-data is a git repository on branch main (initialized 2026-12-05);
hooks are tracked in .githooks/ and enabled per clone with `make hooks`. Data Platform runs on
Docker Compose, not k3d — k3d/Helm is deferred to MLOps Platform.

---

## 3. Source-of-truth order

1. PLAN.md — target architecture, version pins, phase order, acceptance gates.
2. PROGRESS.md — current state, decisions taken, open risks, next action.
3. notes/ — evidence for claims made in the two documents above.
4. This file — conventions and guardrails.

Rules:

- If code and PLAN.md disagree, the code is wrong until the plan is formally changed.
- If PLAN.md and PROGRESS.md disagree, stop and record the conflict in PROGRESS.md; do not guess.
- Do not duplicate large sections between documents. Link instead.
- Never claim a command passed without pasting the command and its result into a note.

---

## 6. Target architecture — principles

    GDELT RSS/DOC  ->  ingest  ->  Redpanda (Avro)  ->  Flink (bronze)  ->  MinIO + Iceberg
                                                                              |
                                                                              v
                                              Spark batch: bronze -> silver -> gold
                                                                              |
                                                                              v
                                gold.correction_training_set / gold.llm_eval_set

1. One VM / one Compose network. Every service is reachable by name.
2. One canonical store. MinIO + Iceberg; no parallel storage layout.
3. One data model. Medallion bronze/silver/gold; do not build two pipelines for the same outcome.
4. Typed contracts at every boundary. Avro envelope at ingress; YAML contracts on gold.
5. Idempotent by construction. Dedup event_id; every curated write is replay-safe (MERGE).
6. Orchestration owns scheduled work. Host cron/systemd; long-running Flink is not a DAG task.
7. Test every boundary. A phase is done when its contract test passes, not when a process starts.

---

## 7. Domain rules

- **Identity.** doc_id = sha256(normalized_url); article_id comes from AI Application; event_id is the dedup key. Never use a non-deterministic or collision-prone key.
- **Time.** UTC everywhere; event-time for streaming. gold.correction_training_set and gold.llm_eval_set use time-ordered splits: train <= T, eval > T. Never mix naive and aware timestamps.
- **Measures.** Quality scores are 0-1; never sum percentages. cost_estimate is USD.
- **Reference data.** The correction taxonomy is versioned (factual_error, missing_info, style, grammar, structure, tone, other); unknown labels map to other.
- **Missing or malformed input.** Quarantine in the single dlq and expose the count. Full-text fetch failures produce a metadata-only row with fetch_status / fetch_error; they never block the pipeline.

---

## 8. Engineering conventions

### 8.1 Language and tooling

- Runtime: Python 3.11. Managed with uv (or pip + venv until uv is installed).
- PySpark 3.5 for batch; Flink 1.20 via SQL/PyFlink for the one bronze job.
- Package layout: ingest/, spark/jobs/, flink/jobs/, shared utilities in lib/. New logic goes into the package, not into ad-hoc scripts.
- Type hints on public functions. No untyped escape hatches unless the boundary is genuinely untyped.
- Lint and format with ruff. Line length 100.

### 8.2 Tests

- Naming: tests/unit/, tests/contract/, tests/integration/.
- Unit tests are deterministic: no network, no containers, no clock dependence.
- Small committed fixtures only. Never download test data at runtime.
- Integration and contract tests must pass from a clean state, not only on a warm machine.

### 8.3 Configuration

- Configuration comes from environment variables with development-safe defaults in .env.example. Secrets never appear in committed files.
- Parse configuration once at startup and validate it; missing keys fail fast.
- No credentials in source, config files, notebooks, or tests.

---

## 9. Testing and evidence

Test-driven development is mandatory.

1. Write the failing test first.
2. Run it and record the failure.
3. Implement the smallest change that passes.
4. Refactor with the test green.
5. Record the final command and result in the phase note.

| Layer | Location | Requirements |
|---|---|---|
| Unit | tests/unit/ | No containers, no network, deterministic |
| Integration | tests/integration/ | Marked, requires the running stack |
| Contract | tests/contract/ | Asserts infrastructure, config, and asset invariants |
| End-to-end | make smoke | Exercises the documented user path |

Rules:

- Every bug fix starts with a regression test that fails for the right reason.
- No skipped tests, weakened assertions, or deleted tests to make a build pass.
- A claim of "working" requires a command and output in notes/.
- A gate passes from a clean state, not from the developer's current state.

---

## 10. Data and recovery

- Every run emits counts for read, written, rejected, and deduplicated records.
- A bad record must not disappear silently: quarantine it and expose the count.
- Replay drill: reprocess the same input twice and prove the output does not change.
- Restart drill: stop the Flink TaskManager mid-run, restart it, and prove no duplicates (T1-AC2).
- Freshness is measured and exposed, never assumed (T1-AC6: alert if no ingest for > 35 min).

---

## 11. Security

- Never commit credentials, private keys, tokens, or connection strings with passwords.
- Use .env.example with placeholders and environment interpolation in deployment files.
- Do not print secrets in logs, test output, or notes.
- Local development credentials are still credentials: use unique values per service.
- If a committed secret is found anywhere in the workspace, stop and report it. Do not copy it, and do not rewrite history to remove it without explicit approval.

---

## 12. Notes and progress protocol

After every meaningful unit of work:

1. Write notes/YYYY-MM-DD-<topic>.md with the exact commands, exit codes, key output, and links to changed files.
2. Redact secrets and irrelevant personal paths.
3. Update the index in notes/README.md.
4. Update PROGRESS.md in the same turn: phase status, decisions, risks, next action.

Debugging gets its own note when an investigation takes more than one attempt: symptom, hypotheses, checks, root cause, fix, regression test, prevention. Keep failed attempts; they are evidence.

Never rewrite or delete an old note. Supersede it and link back.

### 12.1 Phase task log

Every phase keeps a written task log, and the log outlives the phase.

- **Keep the list.** The checklist you use to track work during a phase is part of the phase record. Do not discard it when the phase closes.
- **Store it in the phase note.** The checklist lives at the top of notes/YYYY-MM-DD-<phase>-<slug>.md, one line per task with its final state.
- **Explain every task.** Each task gets its own subsection below the checklist, with exactly these three parts:

    ### <task name>

    **What it is** — the mechanism or artifact, in one or two sentences, without assuming the reader already knows why it exists.

    **Why we did it** — the problem it solves, and what we rejected instead.

    **What we implemented** — the files added or changed, the command that proves it, and the result. Link paths; do not paste whole files.

- **Explain tasks that failed or changed.** If a task was dropped, replaced, or turned out to be the wrong approach, keep it in the list and say so. The reasoning is the value.
- **Do not rewrite history.** When a later phase changes a decision recorded here, append a correction and link forward to the superseding note.
- **Keep the shape consistent.** Same headings, same order as the checklist, so a phase can be read as a sequence of decisions rather than a pile of commands.

---

## 13. Command contract

These commands are the supported interface. Keep them working and keep them documented.

| Command | Purpose |
|---|---|
| make up | Start redpanda, minio, postgres |
| make down | Stop without deleting state |
| make reset | Stop and delete local state |
| make seed | Fetch or generate sample GDELT input |
| make run | Execute the main pipeline |
| make test | Unit tests |
| make test-integration | Tests against the running stack |
| make verify | Lint, unit tests, config validation |

Direct commands invoked by the tooling and CI:

    ruff check .
    pytest tests/unit
    docker compose -f deploy/compose/docker-compose.yml config

---

## 14. Definition of done

A change is done only when all of these are true:

- [ ] The failing test was written first and now passes.
- [ ] Lint and the unit test suite pass locally.
- [ ] Infrastructure or config validation passes for the touched components.
- [ ] Integration or contract tests pass when infrastructure is involved.
- [ ] No secret, generated artifact, cache, or downloaded dataset is staged.
- [ ] PLAN.md and PROGRESS.md reflect reality.
- [ ] A note records the commands and evidence.
- [ ] No unrelated refactor was mixed into the change.

A phase is done only when its exit gate in PLAN.md passes from a clean environment.

---

## 15. Decisions and change control

- Every architectural decision gets a row in PROGRESS.md (decision log): date, decision, alternatives, reason, affected phase.
- Changing a version pin requires a decision-log entry and re-running the gate that depends on it.
- Adding a dependency requires a stated need and a check that the standard library or an existing dependency cannot do the job.
- Adding a second way to ingest, store, transform, or serve data is a scope change, not a refactor. It requires explicit approval.
- When a fix fails twice, stop and write a debug note before trying a third approach.

---

## 16. Agent behavior

- Read PLAN.md and PROGRESS.md before touching code. If either is missing, stop and ask; do not invent scope.
- Inspect the actual files before proposing changes. READMEs, diagrams, and comments may be stale.
- Plan multi-step work before editing. Mark progress in PROGRESS.md, not in chat alone.
- Make the smallest change that satisfies the phase. Do not mix cleanup, renames, and features in one step.
- Use Context7 or official documentation for library and version questions. Do not rely on memory for API details.
- Prefer deletion of dead code over keeping two paths "just in case".
- Do not create a second pipeline, storage layout, or orchestration path to avoid fixing the first.
- Do not run destructive git commands, delete volumes, or rewrite history without explicit approval.
- Do not start implementation merely because a plan exists. Wait for the user's go-ahead.
- When blocked, ask one precise question with a recommended default. Do not guess silently.
- Never fabricate test results, query outputs, or version compatibility. Verify or say it is unverified.
- Report failures plainly, including what was attempted and what remains broken.

---

## 17. Deliverable documentation

Delivered artifacts must stand on their own. In the project README, user-facing docs, code comments, commit messages, and pull-request text:

- Do not mention project status, phase progress, or roadmap state.
- Do not link or refer to PLAN.md, PROGRESS.md, or understanding/.

Those files are internal working records. Keep them updated per sections 12 and 15, but never cite them in what ships. Describe the system as it is: what it does, how to run it, and what it guarantees. Future work belongs in the internal documents, not in the deliverable.

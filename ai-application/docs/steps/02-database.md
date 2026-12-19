# Step 2 — Database (handbook §9)

> **In simple words**
> The app must remember things: users, articles, every version of the text, every AI run,
> every fact checked, every feedback, and every event to send. We store them in **PostgreSQL**,
> in **7 tables** (like 7 spreadsheets). **Alembic** is "git for the database": each change of
> the table structure is a file, so every computer gets exactly the same tables.

**The story:** Sara submits a press release → **1 row** in `articles` (status QUEUED).
The AI writes a draft → **1 row** in `article_versions` (kind *generated*) + **1 row** in `executions`
(which model, how many tokens) + **1 row per claim** in `fact_checks`. Sara edits → another row in
`article_versions` (kind *edited*). Karim publishes → a third one (kind *published*). Sara rates it →
**1 row** in `feedback`. Every one of these changes also adds **1 row** in `outbox` (the event to send).

**Remember this (for the presentation):**
1. 7 tables; the 3 text versions (generated → edited → published) show exactly what the AI got wrong.
2. Rules are inside the database too (allowed roles, statuses, rating 1–5): bad data is refused even if the code has a bug.
3. Alembic migrations = the database structure is versioned like code.

---

## Goal

Create the 7 PostgreSQL tables the app needs, and keep their history with migrations.

**Done when:** `make migrate` creates the 7 tables in the database `writeops_app`.

## Key ideas

| Word | Meaning |
|---|---|
| **PostgreSQL** | The database. One row = one thing (one user, one article, …). |
| **SQLAlchemy (ORM)** | Lets Python classes stand for tables. `Article` class = `articles` table. |
| **Async** | While one request waits for the database, the API keeps serving other requests. |
| **Session** | One unit of work. You add/change rows, then `commit` = all saved, or nothing. |
| **Alembic** | Version control for the database structure (like git, but for tables). |
| **Migration** | One file that says "create this table" / "add this column". Alembic runs them in order. |
| **CHECK constraint** | A rule inside the database, e.g. `rating BETWEEN 1 AND 5`. Bad data is refused even if the code has a bug. |

## Files

| File | What it does | Why |
|---|---|---|
| `api/app/db.py` | `engine` (pool of connections), `SessionLocal` (makes sessions), `get_db` (one session per request) | Every part of the code talks to PostgreSQL the same way |
| `api/app/models.py` | The 7 tables as Python classes, with their rules | One place that describes the data |
| `api/alembic.ini` + `api/alembic/env.py` | Alembic settings; reads the database URL from `.env` and the tables from `models.py` | So Alembic can compare "code" vs "database" |
| `api/alembic/versions/c1a3fef1dda9_initial_7_tables.py` | The first migration: creates the 7 tables | Run once; history kept in git |

## The 7 tables

| Table | One row is… | Important columns |
|---|---|---|
| `users` | a person who logs in | `email` (unique), `password_hash`, `role` |
| `articles` | one article, from press release to published | `article_id`, `owner_id`, `status`, `source_text`, `lock_version`, `idempotency_key` |
| `article_versions` | one text of an article | `kind` = `generated` / `edited` / `published`, `body`, `word_count` |
| `executions` | one run of the AI agent | `execution_id` (= Langfuse trace id), `model_name`, `prompt_versions`, `tokens`, `cost_usd`, `latency_ms` |
| `fact_checks` | one claim checked by the AI | `claim`, `verdict` = supported / unsupported / contradicted, `evidence_chunk_ids` |
| `feedback` | the journalist's opinion on a draft | `rating` 1–5, `correction_tags`, `auto_tags`, `original_text`, `edited_text` |
| `outbox` | one event waiting to go to Kafka | `event_id`, `event_type`, `envelope`, `published_at` (empty = not sent yet) |

```
users 1 ──── * articles 1 ──── * article_versions
                  │ 1
                  ├──── * executions 1 ──── * fact_checks
                  ├──── * feedback
                  └──── * outbox (by message_key = article_id)
```

### Rules written into the database

| Rule | Why |
|---|---|
| `role` must be one of journalist, editor, admin, prompt_reviewer | No unknown role can exist |
| `status` must be one of the 8 statuses | No typo like `PUBLISHD` |
| `kind` must be generated / edited / published | The handbook asks for exactly these 3 versions |
| `rating BETWEEN 1 AND 5` | Bad rating refused |
| `UNIQUE(owner_id, idempotency_key)` | A double click cannot create 2 articles (used in Step 4) |

### The 8 article statuses

```
QUEUED → GENERATING → DRAFT_READY → IN_REVIEW → APPROVED → PUBLISHED
            │                         │    ▲
            ▼                         ▼    │ (edit)
          FAILED → (retry) → QUEUED   CHANGES_REQUESTED
```

### Why 3 versions are kept

Example, one article:

| kind | body | who |
|---|---|---|
| generated | "Tunisia and Italy signed a deal. It covers **5 solar plants**." | the AI |
| edited | "Tunisia and Italy signed a **200 million euro** solar deal." | Sara |
| published | (same as edited, frozen) | Karim |

Comparing `generated` and `edited` shows what the AI got wrong. LLMOps uses this to improve the prompts.

## How it works

```
models.py (the code)  ──►  alembic revision --autogenerate  ──►  versions/c1a3..._initial_7_tables.py
                                                                         │
                                         make migrate (alembic upgrade head)
                                                                         ▼
                                                            7 tables in writeops_app
                                                            + table alembic_version = "c1a3fef1dda9"
```

Next time a column is added: change `models.py` → autogenerate a new migration → `make migrate`.
Alembic only runs the migrations the database does not have yet.

## How to check it

```bash
make migrate
docker exec team2-dev-postgres-1 psql -U writeops -d writeops_app -c '\dt'
# alembic_version, article_versions, articles, executions, fact_checks, feedback, outbox, users
uv run pytest tests/integration/test_db.py
```

Or open pgAdmin http://localhost:5050 → WriteOps (dev) → writeops_app → Schemas → public → Tables.

## Questions you may get

- **Why Alembic and not just `create_all()`?** `create_all` can only create, never change. With
  Alembic every change is a file in git, and every teammate/server gets the same structure.
- **Why rules in the database when the API checks already?** Two layers. If one day a script or a
  bug writes directly, the database still refuses bad data.
- **Why is the outbox a table?** So the event is saved in the same transaction as the change.
  Explained in [Step 5](05-outbox-and-events.md).

# Step 4 — API endpoints (handbook §8, §18)

> **In simple words**
> The API is the list of actions the website can ask the server to do: submit a press release,
> list articles, open one, save an edit, approve, publish, see versions, retry, give feedback.
> Each action checks **who** asks, **whether the move is allowed now** (you can't publish before
> approval), and **whether someone else changed the article meanwhile**. Every error has the
> same clear format.

**The story:** Sara clicks *Generate* twice by mistake → the same **Idempotency-Key** is sent twice
→ only **one** article is created. The server answers **202** at once ("accepted, the AI works on it").
Later she opens the draft (status becomes IN_REVIEW) and gets its version number (ETag `"3"`). She saves
an edit with `If-Match: "3"` → OK, the version is now 4. If she saves again with the old `"3"` → **412**
("someone changed it, reload"). Karim tries to publish before approving → **409** ("not allowed in this
status"). He approves, then publishes → done. Ali tries to open Sara's article → **404**.

**Remember this (for the presentation):**
1. Submit = **202**, because the AI takes ~1 minute; the browser follows progress live.
2. 3 protections: idempotency (double click), state machine (409), optimistic locking (412/428).
3. Every change and its event are saved in **one** transaction, so you never get one without the other.

---

## Goal

All the endpoints of the journalist's story, with the safety rules of the handbook.

**Done when:** the full story works through the API and every endpoint has a test.

## Key ideas

| Word | Meaning |
|---|---|
| **202 Accepted** | "I got your request, the work happens later." Used for submit: the AI takes ~1 minute, the API answers in milliseconds. |
| **Idempotency-Key** | A header with a random id. Same key twice = same answer, no second article (double click, network retry). |
| **State machine** | A table of allowed moves between statuses. Anything else → **409 Conflict**. |
| **Optimistic locking (ETag / If-Match)** | Each article has a `lock_version`. You must send the version you saw. If someone changed it since → **412**. No version sent → **428**. |
| **RFC 9457 (problem+json)** | One standard JSON shape for every error: `type`, `title`, `status`, `detail`. |
| **Router / service / repository** | Router = HTTP in/out. Service = business rules. Repository = SQL queries. Each layer does one job. |

## Endpoints

| Method + path | Who | What | Success |
|---|---|---|---|
| `POST /api/v1/press-releases` | journalist, editor, admin | submit a press release; starts the AI | **202** |
| `GET /api/v1/articles` | logged in | list (journalist: only own), filter by status, pages | 200 |
| `GET /api/v1/articles/{id}` | owner or editor/admin | the article + latest version + fact-checks; gives an **ETag**. Owner opening a `DRAFT_READY` → `IN_REVIEW` | 200 |
| `PATCH /api/v1/articles/{id}/draft` | owner or editor/admin | save an edited text (needs **If-Match**) → new `edited` version | 200 |
| `POST /api/v1/articles/{id}/review` | **editor, admin** | `approve` or `request_changes` | 200 |
| `POST /api/v1/articles/{id}/publish` | **editor, admin** | publish an approved article → `published` version | 200 |
| `GET /api/v1/articles/{id}/versions` | owner or editor/admin | the 3 versions | 200 |
| `POST /api/v1/articles/{id}/retry` | owner or editor/admin | a `FAILED` article goes back to `QUEUED` | **202** |
| `POST /api/v1/articles/{id}/feedback` | owner or editor/admin | rating 1–5 + tags + comment | **201** |

(`/retry` is added by us: the status diagram in §9 has `FAILED → QUEUED`, but §18 had no endpoint for it.)

## Files

| File | What it does |
|---|---|
| `api/app/routers/press_releases.py` | submit; adds header `Idempotent-Replayed: true` on a repeat |
| `api/app/routers/articles.py` | list, get, edit, review, publish, versions, retry |
| `api/app/routers/feedback.py` | feedback |
| `api/app/schemas/articles.py` | input/output shapes with limits (title 5–300 chars, body 200–50 000, language `en/fr/ar`, length 150–2000 words, 7 allowed correction tags) |
| `api/app/services/articles.py` | the business rules: state machine, ownership, If-Match, versions, edit ratio |
| `api/app/repositories/articles.py` | the SQL queries (get, list with pages, versions, fact-checks) |
| `api/app/problems.py` | turns every error into problem+json; 422 lists each bad field |
| `api/app/services/events.py` | writes the matching event into the outbox (sent in Step 5) |

## How it works — Sara's story with real calls

```
1. Sara submits                POST /press-releases  (Idempotency-Key: k1)
                               → 202 {"article_id": "article-e4fb...", "status": "QUEUED",
                                      "stream_url": ".../stream"}
                               outbox: press-release.received
   Sara double-clicks          same request, same key → 202, SAME article_id, Idempotent-Replayed: true

2. The AI writes (Steps 6-8)   status QUEUED → GENERATING → DRAFT_READY, version "generated"

3. Sara opens it               GET /articles/article-e4fb...   → status IN_REVIEW, ETag: "3"
   Ali opens it                → 404 (not his article)

4. Sara edits                  PATCH .../draft  (no If-Match)           → 428
                               PATCH .../draft  If-Match: "3"           → 200, version "edited"
                               PATCH .../draft  If-Match: "3" (again)   → 412 (it is "4" now)

5. Sara tries to approve       POST .../review                          → 403 (journalist)
   Karim publishes too early   POST .../publish                         → 409 invalid-state
   Karim approves              POST .../review {"decision":"approve"}   → APPROVED
                               outbox: article.reviewed
   Karim publishes             POST .../publish                         → PUBLISHED, version "published"
                               outbox: article.published

6. Sara gives feedback         POST .../feedback {"rating":3, "correction_tags":["factual_error"]}
                               → 201, outbox: feedback.received
```

### The state machine (in `services/articles.py`)

| Action | From | To |
|---|---|---|
| start_generation | QUEUED | GENERATING |
| draft_ready | GENERATING | DRAFT_READY |
| fail | QUEUED, GENERATING | FAILED |
| retry | FAILED | QUEUED |
| open | DRAFT_READY | IN_REVIEW |
| edit | DRAFT_READY, IN_REVIEW, CHANGES_REQUESTED | IN_REVIEW |
| approve / request_changes | IN_REVIEW | APPROVED / CHANGES_REQUESTED |
| publish | APPROVED | PUBLISHED |

Any other move → **409**. Example: publishing a `DRAFT_READY` article is refused.

### Error example (RFC 9457)

```json
{
  "type": "https://writeops.local/errors/invalid-state",
  "title": "Conflict",
  "status": 409,
  "detail": "cannot publish an article in status DRAFT_READY; allowed from: APPROVED."
}
```

### Why the event is written "in the same transaction"

In `submit`, the article row and the outbox row are saved by **one** `commit`.
Either both exist, or neither. So there is never an article without its event, or an event
without its article. Step 5 sends these rows to Kafka.

## How to check it

```bash
uv run pytest tests/unit/test_state_machine.py tests/integration/test_articles.py -v
```

`test_full_story_edit_review_publish_feedback` runs the exact story above and checks:
3 versions (`generated → edited → published`) and 4 events in order.

## Questions you may get

- **Why 202 and not 201?** The article is not ready; only the request is accepted. The browser follows
  progress on `stream_url` (Step 10).
- **Why If-Match?** Sara and Karim edit at the same time: without it, the second save silently erases the
  first. With it, the second one gets 412 and must reload.
- **Why 404 and not 403 for another journalist's article?** So nobody can guess which articles exist.

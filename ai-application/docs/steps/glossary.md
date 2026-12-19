# Glossary: every technical word, in simple words

Sorted by topic. Each word has a short meaning and an example from our project.

## General

| Word | Simple meaning | Example in WriteOps |
|---|---|---|
| **API** | A list of "doors" a program opens so other programs can ask it things | `POST /api/v1/press-releases` = "here is a press release" |
| **Endpoint** | One door of the API | `GET /api/v1/articles` = "give me my articles" |
| **Back end / server** | The program that runs on a computer and does the real work | our FastAPI app |
| **Front end** | The screens the user sees in the browser | the Next.js website (Step 11) |
| **Request / response** | A question sent to the server, and its answer | request: "log me in" → response: a token |
| **JSON** | A text format for data: `{"name": "Sara", "role": "journalist"}` | every API answer |
| **HTTP status code** | A number that says how a request went | 200 OK, 404 not found, 403 forbidden |
| **Docker** | Runs a program in a box with everything it needs, so it works the same on every computer | PostgreSQL runs in Docker |
| **Docker Compose** | Starts several Docker boxes together with one command | `make dev-up` |
| **Environment variables / `.env`** | Settings kept outside the code (passwords, addresses) | `GROQ_API_KEY=...` |
| **Dependency** | A library our code uses | FastAPI, LiteLLM |
| **uv** | The tool that installs Python libraries | `uv sync` |
| **Makefile** | A list of short commands | `make test` runs all tests |

## HTTP status codes we use

| Code | Meaning | When in WriteOps |
|---|---|---|
| **200** OK | Done | article returned |
| **201** Created | New thing created | feedback saved |
| **202** Accepted | Got it, the work happens later | press release submitted (the AI needs ~1 min) |
| **204** No Content | Done, nothing to return | logout |
| **401** Unauthorized | I don't know who you are | no token, or the token expired |
| **403** Forbidden | I know you, but you may not do this | Sara (journalist) tries to approve |
| **404** Not Found | Doesn't exist (or you may not see it) | Ali asks for Sara's article |
| **409** Conflict | Not allowed in the current state | publishing before approval |
| **412** Precondition Failed | Someone changed it since you loaded it | two people edit at the same time |
| **422** Unprocessable | Your data is invalid | press release body too short |
| **428** Precondition Required | You forgot to say which version you edit | edit without `If-Match` |
| **429** Too Many Requests | Slow down, limit reached | free AI tier limit |

## Database (Step 2)

| Word | Simple meaning | Example |
|---|---|---|
| **Database** | Organized storage that keeps data safe | PostgreSQL |
| **Table** | Like a spreadsheet: columns and rows | `articles` |
| **Row** | One item in a table | one article |
| **Primary key** | The unique id of a row | `article_id` |
| **Foreign key** | A column pointing to a row in another table | `articles.owner_id` → `users.id` |
| **Transaction / commit** | A group of changes saved all together, or not at all | article + its event saved together |
| **ORM (SQLAlchemy)** | Write Python classes instead of SQL | `class Article` = table `articles` |
| **Migration (Alembic)** | A file that changes the database structure; like git for tables | "create the 7 tables" |
| **CHECK constraint** | A rule the database itself enforces | rating must be 1–5 |
| **Async** | While waiting for the database, the server serves other people | all our endpoints |

## Security (Step 3)

| Word | Simple meaning | Example |
|---|---|---|
| **Authentication** | Proving who you are | email + password |
| **Authorization** | What you are allowed to do | only editors approve |
| **Hash** | A one-way fingerprint of a password; the password itself can't be recovered from it | stored instead of the password |
| **Argon2** | A modern, slow-on-purpose hash, so guessing passwords is expensive | our password hash |
| **JWT (token)** | A signed pass: "user Sara, role journalist, valid until 10:15". Changing it breaks the signature. | sent with every request |
| **Access / refresh token** | Short pass (15 min) for requests / long pass (7 days) to get a new short one | login gives both |
| **Cookie (httpOnly)** | Data the browser keeps and sends back; httpOnly = JavaScript can't read it | tokens in cookies |
| **Role / RBAC** | Permissions given by role | journalist, editor, admin, prompt_reviewer |
| **CORS** | Browser rule: which websites may call our API | only our web app |

## API rules (Step 4)

| Word | Simple meaning | Example |
|---|---|---|
| **Idempotency key** | A random id sent with a request so sending it twice does it only once | double click → one article |
| **State machine** | The list of allowed status moves | DRAFT_READY → IN_REVIEW is allowed; DRAFT_READY → PUBLISHED is not |
| **Optimistic locking** | Each article has a version number; you must send the one you saw | prevents two people overwriting each other |
| **ETag / If-Match** | The server gives the version (ETag); you send it back when editing (If-Match) | `ETag: "3"` |
| **RFC 9457 (problem+json)** | One standard shape for every error message | `{"status": 409, "detail": "..."}` |
| **Router / service / repository** | HTTP layer / business rules / database queries | 3 folders in `api/app/` |
| **Pydantic** | Checks data has the right fields and types | title must be 5–300 characters |

## Events (Step 5)

| Word | Simple meaning | Example |
|---|---|---|
| **Event** | A short message: "this happened" | `article.published` |
| **Kafka / Redpanda** | The shared message system between teams; Redpanda is a Kafka-compatible version | runs on port 19092 |
| **Topic** | A named channel in Kafka | `feedback.received` |
| **Partition / key** | A topic is split in parts; same key → same part → kept in order | key = `article_id` |
| **Producer / consumer** | Who writes / who reads events | API relay writes; Data Platform reads |
| **Avro** | A compact data format with a strict schema | all our events |
| **Schema / Schema Registry** | The list of fields of an event / the server that stores and checks schemas | refuses breaking changes |
| **Backward compatible** | A new version can still read old data | we only add optional fields |
| **Envelope / payload** | The common header of every event / the event-specific content | `event_id, event_type, ...` / `title, body, ...` |
| **Outbox** | A table where events wait before being sent | `outbox` |
| **Relay** | The program that sends outbox rows to Kafka every 500 ms | `make relay` |
| **DLQ (dead letter queue)** | A side channel for events that can't be sent | `feedback.received.dlq` |
| **At least once** | An event may arrive twice but never zero times | duplicates removed by `event_id` |
| **SKIP LOCKED** | "Skip the rows another relay is working on" | two relays never send the same row |

## AI (Step 6 and later)

| Word | Simple meaning | Example |
|---|---|---|
| **LLM** | Large Language Model: an AI that reads and writes text | gpt-oss-120b |
| **Provider** | A company that runs LLMs behind an API | Groq, OpenRouter, NVIDIA NIM |
| **Free tier** | Free use, with limits per minute/day | all our models |
| **LiteLLM** | A library that talks to all providers with the same code | `groq/...`, `openrouter/...` |
| **Prompt** | The instructions + text sent to the LLM | "Write a 400-word news article from this press release" |
| **Token** | A piece of a word; LLMs count text in tokens | "Tunisia" ≈ 2 tokens |
| **Role (writer / fast)** | Which kind of model we need: big for writing, small for quick checks | writer = gpt-oss-120b |
| **Fallback chain** | Backup models: if the 1st fails, try the 2nd, then the 3rd | Groq → OpenRouter → NIM |
| **Retry with backoff** | Try again, waiting longer each time | 1 s, 2 s, 4 s, 8 s |
| **Tool calling** | The LLM asks our code to run a function, e.g. search news | `search_news(query="solar deal")` |
| **Structured output** | The LLM must answer JSON in a fixed shape | `{"who": [...], "amount_eur": 200000000}` |
| **Degraded** | The AI's answer was unusable even after one correction attempt | marked, the run continues |
| **Streaming** | Receiving the answer word by word instead of all at the end | live draft on screen |
| **Cost cap** | Maximum money one AI run may spend | $0.50 (free models cost $0) |
| **Fake LLM** | A pretend AI for tests | no key, no internet |
| **Agent (LangGraph)** | A program that runs several AI steps in order, with decisions | extract → research → write → check (Step 7) |
| **RAG** | Retrieval-Augmented Generation: search real documents first, then write using them | search recent news before writing (Step 9) |
| **Vector / embedding** | Text turned into numbers so "similar meaning" can be searched | Qdrant (Step 9) |
| **Hallucination** | The AI invents something false | "5 solar plants" |
| **Langfuse** | LLMOps's tool that records every AI step (trace) | Step 12 |

# AI Application & Agent Engineering Handbook

> Part of the [WriteOps Engineering Handbook](handbook.md). Other parts: [Data Platform](data-platform.md) · [LLMOps](llmops.md) · [MLOps Platform](mlops-platform.md)

**Status:** the repository contains no application code yet. Every endpoint, table and service below is `[PLANNED]`. Code blocks are reference implementations.

---

## Table of contents

1. [Introduction and mission](#1-introduction-and-mission)
2. [How AI Application contributes](#2-how-team-2-contributes)
3. [Global architecture context](#3-global-architecture-context)
4. [Component architecture](#4-component-architecture)
5. [Responsibility boundaries](#5-responsibility-boundaries)
6. [Technology stack](#6-technology-stack)
7. [Prerequisites](#7-prerequisites)
8. [Backend: FastAPI](#8-backend-fastapi)
9. [Data model: PostgreSQL](#9-data-model-postgresql)
10. [Authentication and authorization](#10-authentication-and-authorization)
11. [LangGraph internals](#11-langgraph-internals)
12. [The writing agent workflow](#12-the-writing-agent-workflow)
13. [Structured outputs, tools, retries, fallbacks](#13-structured-outputs-tools-retries-fallbacks)
14. [RAG with Qdrant](#14-rag-with-qdrant)
15. [Server-Sent Events](#15-server-sent-events)
16. [Frontend: Next.js](#16-frontend-nextjs)
17. [Integration with other teams](#17-integration-with-other-teams)
18. [API contracts](#18-api-contracts)
19. [Directory structure](#19-directory-structure)
20. [Configuration and installation](#20-configuration-and-installation)
21. [Implementation roadmap](#21-implementation-roadmap)
22. [Testing strategy](#22-testing-strategy)
23. [Error handling and recovery](#23-error-handling-and-recovery)
24. [Observability](#24-observability)
25. [Security](#25-security)
26. [Performance](#26-performance)
27. [Troubleshooting](#27-troubleshooting)
28. [Common mistakes](#28-common-mistakes)
29. [Definition of Done and acceptance criteria](#29-definition-of-done-and-acceptance-criteria)
30. [Final demonstration scenario](#30-final-demonstration-scenario)
31. [Further learning](#31-further-learning)
32. [Glossary](#32-glossary)
33. [Interview and defense questions](#33-interview-and-defense-questions)

---

## 1. Introduction and mission

**Mission:** build the actual WriteOps application — the API, the AI writing agent, the knowledge retrieval layer and the journalist workspace.

AI Application is where users meet the platform. A journalist uploads a press release, watches a draft appear in real time, reads fact-check warnings, edits the text and approves it. Every step produces data that Data Platform stores, LLMOps analyses and MLOps Platform monitors.

Your engineering focus: **reliable asynchronous AI**. LLM calls are slow (seconds), can fail, can return malformed output and cost money. The application must stay responsive and correct anyway.

---

## 2. How AI Application contributes

```mermaid
flowchart LR
    subgraph IN[Inputs]
        A[Journalist actions]
        B[news.article.ingested - Data Platform]
        C[Prompt versions - LLMOps]
        D[Classifier API - MLOps Platform]
    end
    subgraph T2[AI Application]
        API[writeops-api]
        AG[agent-worker LangGraph]
        IDX[rag-indexer]
        WEB[writeops-web]
    end
    subgraph OUT[Outputs]
        E[Articles + review UI]
        F[article.* / feedback.received /<br/>agent.execution.completed events]
        G[Langfuse traces]
    end
    A --> WEB --> API --> AG
    B --> IDX
    C --> AG
    D --> API
    API --> E
    API --> F
    AG --> G
```

---

## 3. Global architecture context

```mermaid
flowchart TB
    subgraph APP[AI Application]
        WEB[Next.js] --> API[FastAPI]
        API --> AG[LangGraph agent worker]
        AG --> QD[(Qdrant)]
        API --> PG[(PostgreSQL writeops_app)]
    end
    K[(Kafka - Data Platform)] -->|news.article.ingested| IDX[rag-indexer] --> QD
    API -->|article.*, feedback.received| K
    AG -->|agent.execution.completed| K
    AG -->|traces| LF[Langfuse - LLMOps]
    AG -->|get prompt| PR[Prompt registry - LLMOps]
    API -->|classify correction| CLS[Classifier API - MLOps Platform]
    K -->|prompt.version.promoted| AG
```

---

## 4. Component architecture

```mermaid
flowchart TB
    subgraph CLIENT[Browser]
        UI[Journalist workspace<br/>Next.js App Router]
    end
    subgraph APIPOD[writeops-api pods]
        R[Routers: auth, press-releases,<br/>articles, feedback, stream]
        SVC[Services layer]
        REPO[Repositories - SQLAlchemy async]
        OUTBOX[Outbox relay]
    end
    subgraph WORKER[agent-worker pods]
        CONS[Kafka consumer<br/>group agent-workers]
        GRAPH[LangGraph StateGraph]
        CKPT[Postgres checkpointer]
    end
    subgraph STORES[Stores]
        PG[(PostgreSQL)]
        QD[(Qdrant)]
        RD[(Redis pub/sub<br/>token stream)]
    end
    UI -->|REST + JWT| R
    UI <-->|SSE| R
    R --> SVC --> REPO --> PG
    SVC --> OUTBOX --> K[(Kafka)]
    K --> CONS --> GRAPH
    GRAPH --> CKPT --> PG
    GRAPH --> QD
    GRAPH -->|tokens| RD --> R
```

Why a separate worker? An agent run takes 20–90 s. Running it inside the HTTP request would tie up API workers and lose the run if the client disconnects. Instead, the API records the request, emits `press-release.received`, and a worker consumes it. Tokens flow back via Redis pub/sub to whichever API pod holds the SSE connection.

---

## 5. Responsibility boundaries

| AI Application owns | AI Application uses (owned elsewhere) |
|---|---|
| `writeops-api`, `agent-worker`, `rag-indexer`, `writeops-web` | Kafka cluster and Schema Registry (Data Platform) |
| PostgreSQL schema `writeops_app` | PostgreSQL server operation and backups (MLOps Platform) |
| Payload schemas of `press-release.received`, `article.*`, `feedback.received`, `agent.execution.completed` | Prompt registry API and prompt contents (LLMOps) |
| Qdrant collections `news_chunks`, `editorial_guidelines` | Langfuse server (LLMOps) |
| LangGraph graph structure and node code | Correction classifier API (MLOps Platform) |
| Emitting Langfuse traces with correct metadata | Evaluation and promotion decisions (LLMOps) |

**Key rule:** AI Application never hardcodes production prompts. Prompts are fetched from LLMOps's registry by name and label.

---

## 6. Technology stack

| Technology | Why | Problem solved | Mandatory | Postpone? |
|---|---|---|---|---|
| Python 3.11 + FastAPI | Async, typed, auto OpenAPI | HTTP API | Yes | No |
| Pydantic v2 | Validation and serialization | Bad input, structured LLM output | Yes | No |
| SQLAlchemy 2 (async) + Alembic | ORM + migrations | Schema changes over time | Yes | No |
| PostgreSQL 16 | ACID, JSONB | Operational state | Yes | No |
| LangGraph | Explicit graph of agent steps with state and checkpoints | Controllable multi-step agent, human-in-the-loop | Yes | No |
| Qdrant | Vector search with payload filtering | RAG retrieval | Yes | No |
| Redis | Pub/sub for token streaming | Multi-pod SSE fan-out | Recommended | Yes (single pod first) |
| Next.js 15 + TypeScript | React framework with SSR | Journalist UI | Yes | No |
| Langfuse Python SDK | Tracing | LLM observability | Yes | No |
| confluent-kafka | Kafka client | Events | Yes | No |

LLM provider: an external API (e.g. Claude Sonnet 5.5 for writing, Claude Haiku 5.5 for cheap checks). The provider is wrapped behind one interface, so it can change.

---

## 7. Prerequisites

1. Python async (`async`/`await`, event loop) — required for FastAPI.
2. HTTP fundamentals: methods, status codes, headers, CORS.
3. SQL + transactions.
4. Basic React and TypeScript.
5. LLM basics: tokens, context window, temperature, embeddings.

---

## 8. Backend: FastAPI

### 8.1 What happens inside a request

```mermaid
sequenceDiagram
    participant C as Client
    participant U as Uvicorn ASGI server
    participant M as Middleware - CORS, request id, OTel
    participant R as Router
    participant DEP as Dependencies - auth and db session
    participant P as Pydantic
    participant S as Service
    C->>U: HTTP request
    U->>M: ASGI scope
    M->>R: match path
    R->>DEP: resolve Depends - get_current_user, get_db
    R->>P: validate body -> PressReleaseIn
    P-->>R: 422 if invalid
    R->>S: await service call
    S-->>R: domain object
    R->>P: serialize response_model
    R-->>C: JSON response
```

- **ASGI** lets one process handle thousands of concurrent requests while waiting on I/O.
- Never call blocking code (e.g. `requests.get`, synchronous DB drivers) inside `async def` — it freezes the event loop for everyone.

### 8.2 Reference endpoint

```python
# api/app/routers/press_releases.py  [PLANNED]
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from uuid import uuid4

router = APIRouter(prefix="/api/v1/press-releases", tags=["press-releases"])

class PressReleaseIn(BaseModel):
    title: str = Field(min_length=5, max_length=300)
    body: str = Field(min_length=200, max_length=50_000)
    language: str = Field(default="en", pattern="^(en|fr|ar)$")
    target_length_words: int = Field(default=600, ge=150, le=2000)
    section: str | None = None

class GenerationAccepted(BaseModel):
    article_id: str
    execution_id: str
    status: str
    stream_url: str

@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=GenerationAccepted)
async def submit(pr: PressReleaseIn, user=Depends(get_current_user), db=Depends(get_db),
                 idem_key: str | None = Header(default=None, alias="Idempotency-Key")):
    existing = await find_by_idempotency_key(db, user.id, idem_key)
    if existing:
        return existing
    article_id, execution_id = f"article-{uuid4()}", f"execution-{uuid4()}"
    async with db.begin():
        await insert_article(db, article_id, user.id, pr, status="QUEUED", idem_key=idem_key)
        await insert_outbox(db, event_type="press-release.received", article_id=article_id,
                            execution_id=execution_id, payload=pr.model_dump())
    return GenerationAccepted(article_id=article_id, execution_id=execution_id, status="QUEUED",
                              stream_url=f"/api/v1/articles/{article_id}/stream")
```

`202 Accepted` tells the client "work started, not finished". The `Idempotency-Key` header prevents a double click from starting two generations.

### 8.3 Transactional outbox

Writing to PostgreSQL and then producing to Kafka are two systems. If the API crashes between them, they disagree. The **outbox pattern** writes the event into an `outbox` table in the **same transaction** as the business change; a relay process publishes it afterwards.

```mermaid
sequenceDiagram
    participant API as writeops-api
    participant PG as PostgreSQL
    participant RL as Outbox relay
    participant K as Kafka
    API->>PG: BEGIN, INSERT article, INSERT outbox, COMMIT
    loop every 500 ms
        RL->>PG: SELECT ... FROM outbox WHERE published_at IS NULL FOR UPDATE SKIP LOCKED
        RL->>K: produce (idempotent producer, key=article_id)
        K-->>RL: ack
        RL->>PG: UPDATE outbox SET published_at = now()
    end
```

If the relay crashes after produce but before update, the event is sent twice — consumers dedup by `event_id` (at-least-once, see [Data Platform §10.5](data-platform.md#105-offsets-and-delivery-semantics)).

---

## 9. Data model: PostgreSQL

```mermaid
erDiagram
    USERS ||--o{ ARTICLES : owns
    ARTICLES ||--o{ ARTICLE_VERSIONS : has
    ARTICLES ||--o{ EXECUTIONS : generated_by
    ARTICLES ||--o{ FEEDBACK : receives
    EXECUTIONS ||--o{ FACT_CHECKS : produces
    USERS {
        uuid id PK
        string email
        string role "journalist|editor|admin|prompt_reviewer"
    }
    ARTICLES {
        string article_id PK
        uuid owner_id FK
        string status
        string source_type "press_release|gdelt"
        text source_text
        string idempotency_key
        timestamptz created_at
    }
    ARTICLE_VERSIONS {
        uuid version_id PK
        string article_id FK
        string kind "generated|edited|published"
        text body
        int word_count
        timestamptz created_at
    }
    EXECUTIONS {
        string execution_id PK
        string article_id FK
        string prompt_version
        string model_name
        string status
        int input_tokens
        int output_tokens
        numeric cost_usd
        int latency_ms
    }
    FACT_CHECKS {
        uuid id PK
        string execution_id FK
        text claim
        string verdict "supported|unsupported|contradicted"
        jsonb evidence_chunk_ids
    }
    FEEDBACK {
        uuid feedback_id PK
        string article_id FK
        uuid reviewer_id FK
        int rating
        text comment
        jsonb correction_tags
    }
    OUTBOX {
        uuid event_id PK
        string event_type
        jsonb envelope
        timestamptz published_at
    }
```

Keeping **three versions** (generated, edited, published) is essential: LLMOps's feedback analysis compares them.

### Article lifecycle

```mermaid
stateDiagram-v2
    [*] --> QUEUED: press-release.received
    QUEUED --> GENERATING: worker picks up
    GENERATING --> DRAFT_READY: article.generated
    GENERATING --> FAILED: unrecoverable error
    FAILED --> QUEUED: user retries
    DRAFT_READY --> IN_REVIEW: journalist opens
    IN_REVIEW --> IN_REVIEW: edits saved
    IN_REVIEW --> CHANGES_REQUESTED: editor rejects - article.reviewed
    CHANGES_REQUESTED --> IN_REVIEW
    IN_REVIEW --> APPROVED: editor approves - article.reviewed
    APPROVED --> PUBLISHED: article.published
    PUBLISHED --> [*]
```

---

## 10. Authentication and authorization

- **Authentication:** OAuth2 password flow issuing short-lived JWT access tokens (15 min) and refresh tokens (httpOnly cookie). In production, an identity provider (Keycloak) would replace local passwords — `[FUTURE IMPROVEMENT]`.
- **Authorization:** role-based (RBAC).

| Action | journalist | editor | prompt_reviewer | admin |
|---|---|---|---|---|
| Submit press release | ✅ | ✅ | ❌ | ✅ |
| Edit own article | ✅ | ✅ | ❌ | ✅ |
| Approve / publish | ❌ | ✅ | ❌ | ✅ |
| View prompt candidates (LLMOps UI) | ❌ | ❌ | ✅ | ✅ |

```python
def require_role(*roles):
    async def dep(user=Depends(get_current_user)):
        if user.role not in roles:
            raise HTTPException(403, "forbidden")
        return user
    return dep
```

Also check **ownership**: a journalist can edit only their articles (`article.owner_id == user.id`).

---

## 11. LangGraph internals

### 11.1 What is LangGraph?

LangGraph models an agent as a **state machine graph**: nodes are functions, edges decide which node runs next, and a shared **state** object flows through. Unlike a free-form "agent loop", you control exactly which steps can happen.

### 11.2 How state moves

```mermaid
flowchart LR
    S0[State v0<br/>source_text] --> N1[node: extract]
    N1 -->|returns partial update<br/>facts, entities| RED1[reducers merge<br/>into state]
    RED1 --> S1[State v1]
    S1 --> N2[node: research]
    N2 -->|retrieved_chunks| RED2[merge]
    RED2 --> S2[State v2]
    S2 --> CK[(checkpoint saved<br/>after each super-step)]
```

- Each node receives the **current state** and returns a **partial update** (a dict).
- **Reducers** define how updates merge. Default = overwrite. `Annotated[list, operator.add]` = append.
- Execution happens in **super-steps** (inspired by Google's Pregel): all nodes scheduled in a step run (possibly in parallel), their updates are applied, then edges select the next nodes.
- After every super-step the **checkpointer** saves state keyed by `thread_id`. This enables resume after crash and human-in-the-loop pauses.

### 11.3 State definition

```python
# agent/state.py  [PLANNED]
from typing import Annotated, TypedDict, Literal
import operator

class Claim(TypedDict):
    text: str
    verdict: Literal["supported", "unsupported", "contradicted"]
    evidence_ids: list[str]

class ArticleState(TypedDict):
    article_id: str
    execution_id: str
    source_text: str
    target_length_words: int
    facts: list[str]
    entities: list[dict]
    retrieved_chunks: list[dict]
    draft: str
    claims: list[Claim]
    editorial_issues: list[str]
    revision_count: int
    prompt_versions: Annotated[dict, lambda a, b: {**a, **b}]
    errors: Annotated[list[str], operator.add]
    human_decision: str | None
```

---

## 12. The writing agent workflow

```mermaid
stateDiagram-v2
    [*] --> extract
    extract --> research
    research --> write
    write --> fact_check
    fact_check --> editorial
    editorial --> write: issues and revision_count < 2
    editorial --> human_review: ok or max revisions
    human_review --> finalize: approved
    human_review --> write: journalist asks for regeneration
    finalize --> [*]
```

| Node | Purpose | Model | Output |
|---|---|---|---|
| `extract` | Pull facts, quotes, entities, dates from the source | Haiku-class (cheap) | `facts`, `entities` |
| `research` | Retrieve related news + editorial guidelines from Qdrant | — (embeddings) | `retrieved_chunks` |
| `write` | Generate the draft using prompt `article-writer` | Sonnet-class | `draft` |
| `fact_check` | Split draft into claims, verify each against source + chunks | Haiku-class | `claims` |
| `editorial` | Check style guide, length, tone, structure | Haiku-class | `editorial_issues` |
| `human_review` | **Interrupt**: wait for journalist | — | `human_decision` |
| `finalize` | Persist, emit events | — | — |

### 12.1 Graph code

```python
# agent/graph.py  [PLANNED]
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import interrupt

def route_after_editorial(state: ArticleState) -> str:
    if state["editorial_issues"] and state["revision_count"] < 2:
        return "write"
    return "human_review"

async def human_review(state: ArticleState):
    decision = interrupt({"draft": state["draft"], "claims": state["claims"]})  # pauses graph
    return {"human_decision": decision["action"]}

def route_after_review(state: ArticleState) -> str:
    return "finalize" if state["human_decision"] == "approve" else "write"

builder = StateGraph(ArticleState)
for name, fn in [("extract", extract), ("research", research), ("write", write),
                 ("fact_check", fact_check), ("editorial", editorial),
                 ("human_review", human_review), ("finalize", finalize)]:
    builder.add_node(name, fn)
builder.add_edge(START, "extract")
builder.add_edge("extract", "research")
builder.add_edge("research", "write")
builder.add_edge("write", "fact_check")
builder.add_edge("fact_check", "editorial")
builder.add_conditional_edges("editorial", route_after_editorial, ["write", "human_review"])
builder.add_conditional_edges("human_review", route_after_review, ["finalize", "write"])
builder.add_edge("finalize", END)

async def build_graph(pg_url: str):
    saver = AsyncPostgresSaver.from_conn_string(pg_url)
    await saver.setup()
    return builder.compile(checkpointer=saver)
```

### 12.2 Human-in-the-loop sequence

```mermaid
sequenceDiagram
    participant W as agent-worker
    participant G as LangGraph
    participant CK as Postgres checkpointer
    participant API as writeops-api
    participant J as Journalist
    W->>G: ainvoke(state, thread_id=article_id)
    G->>G: extract -> research -> write -> fact_check -> editorial
    G->>CK: save checkpoint after each step
    G->>G: human_review calls interrupt()
    G->>CK: save paused state
    G-->>W: returns __interrupt__
    W->>API: status DRAFT_READY (article.generated)
    Note over J: minutes or days later
    J->>API: POST /articles/{id}/approve
    API->>W: resume command (Kafka or internal queue)
    W->>G: ainvoke(Command(resume={"action":"approve"}), thread_id)
    G->>CK: load checkpoint
    G->>G: finalize
```

The graph does **not** hold a process waiting for days. State is persisted; any worker can resume it.

### 12.3 The write node

```python
# agent/nodes/write.py  [PLANNED]
from langfuse import observe, get_client

@observe(as_type="generation", name="write")
async def write(state: ArticleState):
    prompt = prompt_client.get("article-writer", label="production")  # LLMOps registry, cached 60 s
    messages = prompt.compile(
        facts="\n".join(state["facts"]),
        context=format_chunks(state["retrieved_chunks"]),
        target_length=state["target_length_words"],
        editorial_issues="\n".join(state.get("editorial_issues", [])),
    )
    resp = await llm.generate(messages, model=prompt.config["model"],
                              temperature=prompt.config.get("temperature", 0.4),
                              stream_to=f"tokens:{state['article_id']}")
    get_client().update_current_generation(prompt=prompt, usage_details=resp.usage,
                                           metadata={"article_id": state["article_id"]})
    return {"draft": resp.text, "revision_count": state.get("revision_count", 0) + 1,
            "prompt_versions": {"article-writer": prompt.version}}
```

Linking `prompt=prompt` makes Langfuse record which prompt version produced this generation — LLMOps depends on this to compare versions.

---

## 13. Structured outputs, tools, retries, fallbacks

### 13.1 Structured outputs

LLMs return text. We need JSON we can trust. Use the provider's tool/JSON-schema mode and validate with Pydantic.

```python
class ClaimCheck(BaseModel):
    claim: str
    verdict: Literal["supported", "unsupported", "contradicted"]
    evidence_ids: list[str] = []

class FactCheckResult(BaseModel):
    claims: list[ClaimCheck]
```

If validation fails: retry once with the validation error appended to the prompt; if it fails again, mark `fact_check` as `degraded` and show a warning to the journalist. Never silently skip.

### 13.2 Tool calling

The `research` node can expose tools to the model, e.g. `search_news(query, since)` and `get_guideline(topic)`. The model asks to call a tool; **our code** executes it and returns results. The model never accesses Qdrant directly.

```mermaid
sequenceDiagram
    participant N as research node
    participant L as LLM
    participant T as Tool executor
    participant Q as Qdrant
    N->>L: messages + tool definitions
    L-->>N: tool_use search_news(query="energy deal Tunisia")
    N->>T: validate args (Pydantic)
    T->>Q: vector search + filter
    Q-->>T: chunks
    T-->>N: tool_result
    N->>L: messages + tool_result
    L-->>N: final answer / more tool calls (max 4)
```

### 13.3 Retry and fallback

| Failure | Strategy |
|---|---|
| 429 / 529 overloaded | Exponential backoff with jitter, max 4 attempts |
| Timeout (> 60 s) | Retry once, then fallback model |
| Invalid structured output | Repair retry with error message |
| Qdrant unavailable | Continue without retrieval, flag `rag_unavailable`, fact-check reports "unverified" |
| Prompt registry unavailable | Use last cached production prompt (never a hardcoded one) |
| Classifier API down | Store feedback without auto-tags; LLMOps reprocesses later |

```python
from tenacity import retry, retry_if_exception_type, wait_random_exponential, stop_after_attempt
@retry(retry=retry_if_exception_type(RateLimitError), wait=wait_random_exponential(1, 30),
       stop=stop_after_attempt(4))
async def call_llm(...): ...
```

---

## 14. RAG with Qdrant

### 14.1 Why RAG

LLMs do not know today's news and may invent facts. **Retrieval-Augmented Generation** fetches relevant documents and puts them into the prompt so the model writes from evidence.

### 14.2 End-to-end flow

```mermaid
flowchart LR
    subgraph INDEX[Indexing - rag-indexer, continuous]
        K[news.article.ingested] --> CL[clean + language filter]
        CL --> CH[chunk: ~400 tokens,<br/>60 overlap, by paragraph]
        CH --> EM[embed chunks]
        EM --> UP[upsert to Qdrant<br/>id = hash doc_id+chunk_no]
    end
    subgraph QUERY[Query - research node]
        Q[facts + entities] --> QE[embed query]
        QE --> VS[vector search top 30<br/>filter: language, date >= now-30d]
        VS --> RR[rerank top 30 -> top 6]
        RR --> CTX[build context with<br/>citations and source URLs]
        CTX --> GEN[write node]
    end
    UP --> VS
```

### 14.3 How vector search works inside Qdrant

- An **embedding** maps text to a vector (e.g. 1024 floats) so similar meaning = nearby vectors.
- Qdrant indexes vectors with **HNSW** (Hierarchical Navigable Small World): a multi-layer graph where search starts at a sparse top layer and greedily descends to dense layers. Search is approximate but fast (sub-linear).
- **Payload filters** (language, date, source) are applied during graph traversal, using payload indexes — not after — so filtering does not destroy recall.

```python
# rag/indexer.py  [PLANNED]
from qdrant_client import AsyncQdrantClient, models
client = AsyncQdrantClient(url="http://qdrant.writeops-app:6333")

await client.create_collection("news_chunks",
    vectors_config=models.VectorParams(size=1024, distance=models.Distance.COSINE))
await client.create_payload_index("news_chunks", "published_at", models.PayloadSchemaType.DATETIME)
await client.create_payload_index("news_chunks", "language", models.PayloadSchemaType.KEYWORD)

async def search(query_vec, language: str, since: str, k=30):
    return await client.query_points("news_chunks", query=query_vec, limit=k,
        query_filter=models.Filter(must=[
            models.FieldCondition(key="language", match=models.MatchValue(value=language)),
            models.FieldCondition(key="published_at", range=models.DatetimeRange(gte=since))]),
        with_payload=True)
```

Point IDs are deterministic (`uuid5(doc_id + chunk_no)`), so re-processing the same Kafka event overwrites rather than duplicates — an idempotent consumer.

### 14.4 Chunking choices

| Strategy | Pros | Cons |
|---|---|---|
| Fixed tokens | Simple | Cuts sentences |
| Paragraph-aware with max size (chosen) | Keeps meaning | Variable sizes |
| Semantic chunking | Best coherence | Slower, more cost |

### 14.5 Reranking

Vector search optimises for similarity, not usefulness. A **cross-encoder reranker** scores (query, chunk) pairs jointly and reorders the top 30. Cost: one extra model call; benefit: better precision of the final 6 chunks. Status: `[PLANNED]` with a CPU-friendly small reranker, `[OPTIONAL]` if resources are tight.

### 14.6 Retrieval evaluation

AI Application provides a retrieval endpoint; LLMOps runs Ragas metrics (context precision, context recall). AI Application also tracks simple metrics: hit rate @k and MRR on a small labelled set of (query, relevant doc_id).

---

## 15. Server-Sent Events

### 15.1 What is SSE?

SSE is a one-way stream from server to browser over a normal HTTP response with `Content-Type: text/event-stream`. The connection stays open and the server writes `event:` / `data:` lines. The browser's `EventSource` reconnects automatically and sends `Last-Event-ID`.

**Why not WebSockets?** We only need server → client streaming. SSE works over plain HTTP, through proxies and with standard auth, and is simpler.

### 15.2 Flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant API as writeops-api pod
    participant RD as Redis pub/sub
    participant W as agent-worker
    B->>API: GET /api/v1/articles/{id}/stream (Accept: text/event-stream)
    API->>RD: SUBSCRIBE tokens:{id}
    W->>RD: PUBLISH node_started extract
    RD-->>API: message
    API-->>B: event: node\ndata: {"node":"extract"}
    W->>RD: PUBLISH token "The"
    API-->>B: event: token\ndata: {"t":"The"}
    W->>RD: PUBLISH done
    API-->>B: event: done\ndata: {"status":"DRAFT_READY"}
    API->>API: close stream
```

```python
# api/app/routers/stream.py  [PLANNED]
from sse_starlette.sse import EventSourceResponse

@router.get("/api/v1/articles/{article_id}/stream")
async def stream(article_id: str, request: Request, user=Depends(get_current_user)):
    await assert_can_read(user, article_id)
    async def gen():
        async with redis.pubsub() as ps:
            await ps.subscribe(f"tokens:{article_id}")
            async for msg in ps.listen():
                if await request.is_disconnected():
                    break
                if msg["type"] != "message":
                    continue
                ev = json.loads(msg["data"])
                yield {"event": ev["type"], "id": ev["seq"], "data": json.dumps(ev["data"])}
                if ev["type"] in ("done", "error"):
                    break
    return EventSourceResponse(gen(), ping=15)
```

Pitfalls: proxies buffering responses (set `X-Accel-Buffering: no`), `EventSource` cannot set headers (use a cookie or a short-lived stream token), and pub/sub loses messages sent before subscription — on reconnect, send the current draft from PostgreSQL first.

---

## 16. Frontend: Next.js

### 16.1 Screens

```mermaid
flowchart LR
    LOGIN[Login] --> DASH[Dashboard: my articles]
    DASH --> NEW[New article:<br/>upload press release]
    NEW --> GEN[Generation view:<br/>live SSE draft + node progress]
    GEN --> ED[Editor: draft, fact-check panel,<br/>related news, diff view]
    ED --> REV[Review: approve / request changes / rate]
    DASH --> HIST[Article history + versions]
```

```text
web/app/                       # [PLANNED] Next.js App Router
├── (auth)/login/page.tsx
├── dashboard/page.tsx
├── articles/new/page.tsx
├── articles/[id]/page.tsx       # editor + stream
├── articles/[id]/history/page.tsx
└── lib/api.ts, lib/useArticleStream.ts
```

```tsx
// web/app/lib/useArticleStream.ts  [PLANNED]
export function useArticleStream(articleId: string) {
  const [draft, setDraft] = useState("");
  const [node, setNode] = useState<string | null>(null);
  useEffect(() => {
    const es = new EventSource(`/api/v1/articles/${articleId}/stream`, { withCredentials: true });
    es.addEventListener("token", e => setDraft(d => d + JSON.parse(e.data).t));
    es.addEventListener("node", e => setNode(JSON.parse(e.data).node));
    es.addEventListener("done", () => es.close());
    es.addEventListener("error", () => { /* EventSource retries automatically */ });
    return () => es.close();
  }, [articleId]);
  return { draft, node };
}
```

### 16.2 Feedback capture in the editor

The editor must capture **structured feedback**, not only free text: a 1–5 rating, optional correction tags (taxonomy shared with LLMOps/MLOps Platform: `factual_error, style, grammar, structure, tone, missing_info, other`) and the final edited text. Auto-suggested tags come from MLOps Platform's classifier; the journalist confirms or changes them.

---

## 17. Integration with other teams

### 17.1 Events AI Application produces

| Event | When | Key payload fields |
|---|---|---|
| `press-release.received` | Journalist submits | `title`, `body`, `language`, `target_length_words` |
| `article.generated` | Graph reaches interrupt | `version_id`, `word_count`, `prompt_versions`, `model_name`, `fact_check_summary` |
| `article.reviewed` | Editor approves/rejects | `decision`, `reviewer_id`, `edit_ratio` |
| `article.published` | Publish | `version_id`, `title`, `published_by`, `word_count`, `prompt_version` |
| `feedback.received` | Journalist submits feedback | `feedback_id`, `original_text`, `edited_text`, `rating`, `correction_tags`, `prompt_version` |
| `agent.execution.completed` | Graph run ends (any status) | `status`, `nodes`, `input_tokens`, `output_tokens`, `cost_usd`, `latency_ms`, `langfuse_trace_id` |

```json
{
  "event_id": "c9bf9e57-1685-4c89-bafb-ff5af830be8a",
  "event_type": "feedback.received",
  "timestamp": "2026-11-26T12:00:00Z",
  "source": "writeops-api",
  "article_id": "article-001",
  "execution_id": "execution-001",
  "schema_version": "1.0",
  "payload": {
    "feedback_id": "fb-77",
    "original_text": "The deal was signed by five countries...",
    "edited_text": "The deal was signed by four countries...",
    "rating": 3,
    "correction_tags": ["factual_error"],
    "auto_tags": [{"label": "factual_error", "confidence": 0.81, "model_version": "3"}],
    "prompt_version": "article-writer:12",
    "reviewer_id": "u-9f2"
  }
}
```

`execution_id` equals the Langfuse trace ID, which lets LLMOps join feedback with traces.

### 17.2 Events AI Application consumes

| Event | Consumer group | Action |
|---|---|---|
| `press-release.received` | `agent-workers` | Start graph run |
| `news.article.ingested` | `rag-indexer` | Chunk + embed + upsert |
| `prompt.version.promoted` | `agent-prompt-cache` | Invalidate prompt cache |
| `model.version.promoted` | `api-model-cache` | Log the new classifier version |

---

### Shared event catalogue (identical in all handbooks)

| Event / topic | Producer | Status |
|---|---|---|
| `news.article.ingested` | Data Platform ingestors (documented addition) | `[PLANNED]` |
| `press-release.received` | AI Application API | `[PLANNED]` |
| `article.generated` | AI Application API | `[PLANNED]` |
| `article.reviewed` | AI Application API | `[PLANNED]` |
| `article.published` | AI Application API | `[PLANNED]` |
| `feedback.received` | AI Application API | `[PLANNED]` |
| `agent.execution.completed` | AI Application agent worker | `[PLANNED]` |
| `quality.metric.calculated` | Data Platform Flink (online) and LLMOps eval runner (offline) | `[PLANNED]` |
| `prompt.candidate.created` | LLMOps improvement engine | `[PLANNED]` |
| `prompt.candidate.evaluated` | LLMOps eval runner | `[PLANNED]` |
| `prompt.version.promoted` | LLMOps prompt registry | `[PLANNED]` |
| `model.version.promoted` | MLOps Platform model release pipeline | `[PLANNED]` |

Every topic `X` has a dead-letter topic `X.dlq` owned by its producer. Envelope: see [README §6](README.md#6-shared-event-architecture).

---

## 18. API contracts

| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/api/v1/auth/token` | public | Login |
| POST | `/api/v1/press-releases` | journalist | Submit, returns 202 |
| GET | `/api/v1/articles?status=&page=` | journalist | List own articles |
| GET | `/api/v1/articles/{id}` | owner/editor | Article + latest version + fact checks |
| GET | `/api/v1/articles/{id}/stream` | owner/editor | SSE |
| PATCH | `/api/v1/articles/{id}/draft` | owner | Save edits (optimistic locking via `If-Match` version) |
| POST | `/api/v1/articles/{id}/review` | editor | `{decision: approve|request_changes, comment}` |
| POST | `/api/v1/articles/{id}/publish` | editor | Publish approved article |
| POST | `/api/v1/articles/{id}/feedback` | owner/editor | Rating + tags |
| GET | `/api/v1/articles/{id}/versions` | owner/editor | Version history |
| GET | `/healthz`, `/readyz` | infra | Liveness / readiness |

Error format (RFC 9457 problem details):

```json
{"type": "https://writeops.local/errors/invalid-state", "title": "Invalid state transition",
 "status": 409, "detail": "Article article-001 is DRAFT_READY; cannot publish before approval.",
 "instance": "/api/v1/articles/article-001/publish"}
```

---

## 19. Directory structure

```text
app/                                 # [PLANNED]
├── api/
│   ├── app/{main.py, config.py, deps.py}
│   ├── app/routers/  (auth, press_releases, articles, feedback, stream, health)
│   ├── app/services/ (articles.py, feedback.py, outbox_relay.py)
│   ├── app/repositories/
│   ├── app/schemas/  (Pydantic models)
│   ├── alembic/
│   └── Dockerfile
├── agent/
│   ├── graph.py, state.py, worker.py
│   ├── nodes/ (extract, research, write, fact_check, editorial, finalize)
│   ├── llm/   (provider wrapper, retries)
│   └── prompts_client.py
├── rag/  (indexer.py, chunking.py, retriever.py, rerank.py)
├── web/  (Next.js)
└── tests/ (unit, integration, e2e, agent_eval_smoke)
```

---

## 20. Configuration and installation

```bash
# app/.env.example  [PLANNED]
DATABASE_URL=postgresql+asyncpg://writeops:<secret>@postgres.writeops-app:5432/writeops_app
KAFKA_BOOTSTRAP=redpanda.writeops-data:9092
SCHEMA_REGISTRY_URL=http://redpanda.writeops-data:8081
QDRANT_URL=http://qdrant.writeops-app:6333
REDIS_URL=redis://redis.writeops-app:6379/0
LLM_API_KEY=<secret>
LANGFUSE_HOST=http://langfuse-web.writeops-llmops:3000
LANGFUSE_PUBLIC_KEY=<secret>
LANGFUSE_SECRET_KEY=<secret>
CLASSIFIER_URL=http://correction-classifier.writeops-mlops:8080
JWT_SECRET=<secret>
```

```bash
cd app/api && uv sync && alembic upgrade head && uvicorn app.main:app --reload
cd app/agent && python worker.py
cd app/web && npm install && npm run dev
```

---

## 21. Implementation roadmap

```mermaid
gantt
    title AI Application roadmap
    dateFormat YYYY-MM-DD
    axisFormat %d %b
    Phase 1 Foundations                :a1, 2026-12-01, 4d
    Phase 2 API skeleton + DB          :a2, after a1, 4d
    Phase 3 Single-node LLM draft      :a3, after a2, 4d
    Phase 4 Full graph + RAG + SSE     :a4, after a3, 12d
    Phase 5 Kafka + LLMOps/MLOps Platform hooks     :a5, after a4, 7d
    Phase 6 Tests                      :a6, after a5, 5d
    Phase 7 Observability + resilience :a7, after a6, 5d
    Phase 8 Demo                       :milestone, after a7, 1d
```

| Phase | Objective | Learn first | Files | Acceptance | Common mistakes | Dependencies |
|---|---|---|---|---|---|---|
| 1 | FastAPI, async, LangGraph basics | §8, §11 | tutorials | Toy graph runs | Skipping async basics | — |
| 2 | API + Postgres + auth | §9, §10 | `api/*`, migrations | CRUD tests pass | Blocking DB driver | MLOps Platform Postgres |
| 3 | One-node graph writes a draft synchronously | §12 | `agent/graph.py` | Draft from sample press release | Hardcoding prompt forever | LLMOps registry stub |
| 4 | Full graph, RAG, interrupt, SSE | §12–§15 | nodes, rag, stream | Draft streams; resume after restart works | Pub/sub before subscribe | Data Platform news events |
| 5 | Outbox, events, Langfuse, classifier | §17 | outbox relay | Events visible in Kafka + Langfuse | No `execution_id` link | Teams 1, 3, 4 |
| 6 | Tests | §22 | tests | CI green | No LLM mocks | MLOps Platform CI |
| 7 | Metrics, retries, fallbacks | §23–§24 | — | Kill Qdrant → degraded but works | Silent failures | MLOps Platform monitoring |
| 8 | Demo | §30 | — | Rehearsed | — | All |

---

## 22. Testing strategy

```mermaid
flowchart TB
    U[Unit: services, routers, reducers,<br/>routing functions] --> G[Graph tests with fake LLM]
    G --> I[Integration: Testcontainers Postgres, Redpanda, Qdrant]
    I --> E[E2E: Playwright UI flow]
    E --> Q[Quality smoke: 10 golden press releases<br/>evaluated by LLMOps suite]
```

```python
# tests/unit/test_routing.py  [PLANNED]
def test_editorial_loops_at_most_twice():
    s = {"editorial_issues": ["too long"], "revision_count": 2}
    assert route_after_editorial(s) == "human_review"

# tests/integration/test_graph_fake_llm.py
async def test_graph_pauses_for_human(fake_llm, graph):
    out = await graph.ainvoke(initial_state(), {"configurable": {"thread_id": "t1"}})
    assert "__interrupt__" in out
```

Never call the real LLM in unit tests: it is slow, costs money and is non-deterministic. Use a `FakeLLM` returning fixtures.

---

## 23. Error handling and recovery

```mermaid
flowchart TD
    A[Worker consumes press-release.received] --> B{Article already GENERATING<br/>or done?}
    B -->|yes| SKIP[skip - idempotent]
    B -->|no| C[Run graph with thread_id=article_id]
    C -->|worker crash| D[Kafka redelivers]
    D --> E[Graph resumes from last checkpoint]
    C -->|node fails after retries| F[status FAILED, error event,<br/>agent.execution.completed status=failed]
    F --> G[User can retry from UI]
```

- Do not commit the Kafka offset until the graph reaches interrupt or terminal state.
- Cap total cost per execution (e.g. $0.50); abort with `budget_exceeded` if exceeded.
- Timeouts on every external call.

---

## 24. Observability

| Signal | Tool | Example |
|---|---|---|
| HTTP metrics | Prometheus (`prometheus-fastapi-instrumentator`) | p95 latency, 5xx rate |
| Agent metrics | Prometheus | `agent_runs_total{status}`, `agent_node_duration_seconds{node}` |
| LLM traces | Langfuse (LLMOps) | prompt, tokens, cost per node |
| Distributed traces | OpenTelemetry → MLOps Platform collector | API → Kafka → worker spans |
| Logs | JSON to stdout | include `article_id`, `execution_id`, `trace_id` |

```mermaid
flowchart LR
    API --> OTEL[OTel SDK] --> COL[OTel Collector - MLOps Platform]
    AG[agent-worker] --> OTEL
    AG --> LF[Langfuse - LLMOps]
    COL -.->|span attribute langfuse.trace_id| LF
```

---

## 25. Security

- **Prompt injection:** press releases and retrieved web text are untrusted. Put them in clearly delimited sections, instruct the model to treat them as data, never give the model tools that write data or send messages, and validate outputs.
- **Output safety:** a human must approve before publication — no auto-publish.
- Input limits (size, rate limiting per user).
- Secrets via environment from Kubernetes Secrets.
- CORS restricted to the web origin; httpOnly, Secure, SameSite cookies.
- SQL injection prevented by parameterised queries (SQLAlchemy).
- Audit log of approvals and publications.

---

## 26. Performance

| Item | Target (dev) |
|---|---|
| API p95 (non-LLM endpoints) | < 200 ms |
| Time to first token on stream | < 5 s |
| Full draft | < 90 s |
| Concurrent generations | 4 (limited by worker concurrency and LLM rate limits) |

Tips: cache prompts (60 s), reuse HTTP clients, use connection pools, run cheap models for extraction/checks, limit context to top-6 chunks.

---

## 27. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| SSE shows everything at the end | Proxy buffering | `X-Accel-Buffering: no`, disable compression on stream |
| API freezes under load | Blocking call in async route | Use async clients / `run_in_threadpool` |
| Graph restarts from beginning | No checkpointer or changing `thread_id` | Use Postgres saver, `thread_id = article_id` |
| Duplicate articles | Offset committed late + no idempotency check | Check status before starting |
| Fact-check always "supported" | Model sees only draft | Pass source + chunks as evidence |
| Langfuse missing prompt version | `prompt` not linked to generation | Pass prompt object |

---

## 28. Common mistakes

1. Running the agent inside the HTTP request.
2. Hardcoding prompts in code.
3. Trusting LLM JSON without validation.
4. Writing to DB and Kafka without an outbox.
5. Losing the original draft when the journalist edits.
6. Unbounded revision loops.
7. Not propagating `execution_id`.
8. Auto-publishing AI output.

---

## 29. Definition of Done and acceptance criteria

- [ ] OpenAPI documented; Pydantic models for all inputs/outputs.
- [ ] Tests green in Jenkins; no real LLM calls in unit tests.
- [ ] Events registered in Schema Registry.
- [ ] Langfuse traces with prompt version and `article_id`.
- [ ] Prometheus metrics and health probes.

| ID | Criterion |
|---|---|
| APP-AC1 | Submitting a press release returns 202 and a draft streams token by token within 5 s. |
| APP-AC2 | Killing the worker mid-run, the run resumes from the last checkpoint without restarting completed nodes. |
| APP-AC3 | Publishing produces `article.published` exactly once per article in silver (dedup verified). |
| APP-AC4 | Each generation appears in Langfuse with prompt name + version. |
| APP-AC5 | With Qdrant stopped, generation completes with an "unverified" warning. |
| APP-AC6 | A journalist cannot approve; an editor can (403 vs 200). |

---

## 30. Final demonstration scenario

1. Journalist logs in, uploads a press release.
2. Live stream shows node progress and draft tokens.
3. Fact-check panel highlights one unsupported claim.
4. Journalist edits, rates 3/5, tags `factual_error` (suggested by the classifier).
5. Editor approves and publishes.
6. Show the events in Kafka, the trace in Langfuse, and the version history.
7. Restart the worker during a second generation to show checkpoint recovery.

---

## 31. Further learning

- FastAPI documentation (async, dependencies).
- LangGraph documentation: persistence, human-in-the-loop, low-level concepts.
- Qdrant documentation: HNSW, filtering.
- *Building LLM Powered Applications* and Anthropic's guides on tool use and prompt engineering.
- MDN: Server-sent events.
- Microservices patterns: transactional outbox (Chris Richardson).

---

## 32. Glossary

| Term | Meaning |
|---|---|
| ASGI | Async server gateway interface for Python web apps |
| Checkpointer | LangGraph component that saves state after each step |
| Embedding | Vector representation of text meaning |
| HNSW | Graph-based approximate nearest neighbour index |
| Interrupt | LangGraph pause waiting for external input |
| Outbox | Table storing events to publish, written in the business transaction |
| Reducer | Function merging node updates into state |
| Reranker | Model reordering retrieved chunks by relevance |
| SSE | Server-Sent Events |
| Super-step | One round of node execution in LangGraph |

---

## 33. Interview and defense questions

**Q1. Why LangGraph instead of a simple loop of LLM calls?**
LangGraph makes the control flow explicit (nodes, conditional edges), persists state after every step and supports interrupts. That gives resumability after crashes, human-in-the-loop pauses lasting days, bounded loops and per-node observability. A free loop is harder to test and to audit.

**Q2. How does state flow between nodes?**
Each node gets the current state and returns a partial update; reducers merge it (overwrite or append). After each super-step the checkpointer stores the full state under the thread ID. Conditional edges read the state to choose the next node.

**Q3. How do you guarantee an event is published when an article is saved?**
Transactional outbox: the event row is written in the same DB transaction; a relay publishes it with an idempotent producer and marks it sent. Delivery is at-least-once, and consumers dedup by `event_id`.

**Q4. Why SSE and not WebSockets?**
Communication is one-way, SSE runs over standard HTTP, reconnects automatically with `Last-Event-ID` and needs no extra protocol. WebSockets would be justified for collaborative bi-directional editing.

**Q5. How does RAG reduce hallucinations, and what are its limits?**
It grounds generation in retrieved evidence and enables citation-based fact-checking. Limits: retrieval can miss relevant documents or retrieve wrong ones, the model can still ignore context, and the corpus may be outdated. That is why we fact-check, evaluate retrieval (LLMOps) and keep a human reviewer.

**Q6. How do you handle prompt injection in a press release?**
Treat it as untrusted data: delimit it, instruct the model accordingly, give the agent no dangerous tools, validate structured output, and require human approval before anything is published.

**Q7. Why keep generated, edited and published versions?**
They are the raw material for feedback analysis (diffs), classifier training (MLOps Platform), evaluation sets (LLMOps) and auditability.

**Q8. What happens if the prompt registry is down?**
The agent uses the last cached production prompt. It never falls back to an unversioned hardcoded prompt, because traces would then show an unknown version and break LLMOps's comparisons.

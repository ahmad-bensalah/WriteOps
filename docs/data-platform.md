# Data Engineering & Streaming Handbook

> Part of the [WriteOps Engineering Handbook](handbook.md). Other parts: [AI Application](ai-application.md) · [LLMOps](llmops.md) · [MLOps Platform](mlops-platform.md)

**Status:** the repository contains no code yet. Everything in this handbook is `[PLANNED]` unless marked otherwise. Code blocks are reference implementations, not existing files.

---

## Table of contents

1. [Introduction and mission](#1-introduction-and-mission)
2. [How Data Platform contributes to WriteOps](#2-how-team-1-contributes-to-writeops)
3. [Global architecture context](#3-global-architecture-context)
4. [Component architecture](#4-component-architecture)
5. [Responsibility boundaries](#5-responsibility-boundaries)
6. [Technology stack](#6-technology-stack)
7. [Prerequisites](#7-prerequisites)
8. [Data sources](#8-data-sources)
9. [Ingestion services](#9-ingestion-services)
10. [Kafka internals](#10-kafka-internals)
11. [Schema Registry and Avro](#11-schema-registry-and-avro)
12. [Apache Flink](#12-apache-flink)
13. [Object storage and Apache Iceberg](#13-object-storage-and-apache-iceberg)
14. [Apache Spark batch processing](#14-apache-spark-batch-processing)
15. [Airflow orchestration](#15-airflow-orchestration)
16. [Data quality and governance](#16-data-quality-and-governance)
17. [Streaming versus batch](#17-streaming-versus-batch)
18. [Directory structure](#18-directory-structure)
19. [Environment configuration and installation](#19-environment-configuration-and-installation)
20. [Implementation roadmap](#20-implementation-roadmap)
21. [Testing strategy](#21-testing-strategy)
22. [Integration contracts](#22-integration-contracts)
23. [Error handling and failure recovery](#23-error-handling-and-failure-recovery)
24. [Observability](#24-observability)
25. [Security](#25-security)
26. [Performance and resources](#26-performance-and-resources)
27. [Troubleshooting](#27-troubleshooting)
28. [Common mistakes](#28-common-mistakes)
29. [Definition of Done and acceptance criteria](#29-definition-of-done-and-acceptance-criteria)
30. [Final demonstration scenario](#30-final-demonstration-scenario)
31. [Further learning](#31-further-learning)
32. [Glossary](#32-glossary)
33. [Interview and defense questions](#33-interview-and-defense-questions)

---

## 1. Introduction and mission

**Mission:** build the data ingestion, event streaming, real-time processing, batch processing and lakehouse infrastructure of WriteOps.

Data Platform is the "circulatory system" of the platform. Every other team depends on data that you move:

- AI Application needs fresh news to give the agent context.
- LLMOps needs historical article and feedback data to evaluate prompts.
- MLOps Platform needs clean, versioned training datasets for the correction classifier.

If your pipelines lose data, duplicate data or silently change a schema, every downstream team gets wrong results. That is why this handbook focuses on **correctness guarantees**: delivery semantics, idempotency, schemas, watermarks and snapshots.

---

## 2. How Data Platform contributes to WriteOps

```mermaid
flowchart LR
    subgraph IN[What Data Platform receives]
        A[GDELT RSS + DOC API]
        B[Hugging Face / Common Crawl]
        C[Business events from AI Application]
        D[Evaluation events from LLMOps]
    end
    subgraph T1[Data Platform platform]
        E[Ingestors]
        F[(Kafka)]
        G[Flink]
        H[(Iceberg lakehouse)]
        I[Spark + Airflow]
    end
    subgraph OUT[What Data Platform delivers]
        J[news.article.ingested events]
        K[Real-time quality metrics]
        L[gold.correction_training_set]
        M[gold.llm_eval_set]
        N[Analytics tables]
    end
    A --> E --> F
    B --> I
    C --> F
    D --> F
    F --> G --> H
    H --> I --> H
    F --> J
    G --> K
    H --> L
    H --> M
    H --> N
```

---

## 3. Global architecture context

You do not need to understand AI Application–4 internals, but you must understand **where your data goes**.

```mermaid
flowchart TB
    subgraph DATA[Data Platform]
        ING[Ingestors] --> K[(Kafka + Schema Registry)]
        K --> FL[Flink]
        FL --> LH[(MinIO + Iceberg)]
        LH <--> SP[Spark / Airflow]
    end
    K -->|news.article.ingested| T2[AI Application RAG indexer]
    T2API[AI Application writeops-api] -->|article.*, feedback.received| K
    T3[LLMOps evaluator] -->|quality.metric.calculated,<br/>prompt.*| K
    LH -->|gold.llm_eval_set| T3
    LH -->|gold.correction_training_set| T4[MLOps Platform training]
    T4P[MLOps Platform] -.->|K8s, Helm, monitoring| DATA
```

---

## 4. Component architecture

```mermaid
flowchart LR
    subgraph SOURCES[Sources]
        RSS[GDELT RSS feeds]
        DOC[GDELT DOC 2.0 API]
        HF[Hugging Face datasets]
        CC[Common Crawl sample]
    end
    subgraph INGEST[Ingestion - Python services]
        R1[ingestor-gdelt-rss]
        R2[ingestor-gdelt-api]
        R3[historical-loader]
        EX[extractor + normalizer]
    end
    subgraph STREAM[Streaming backbone]
        K[(Kafka / Redpanda)]
        SR[(Schema Registry)]
        DLQ[(*.dlq topics)]
    end
    subgraph PROC[Processing]
        F1[Flink: lakehouse-writer]
        F2[Flink: news-trends]
        F3[Flink: article-quality]
        SP[Spark jobs]
        AF[Airflow]
    end
    subgraph LAKE[Lakehouse on MinIO]
        BR[(bronze)]
        SI[(silver)]
        GO[(gold)]
        CAT[Iceberg REST catalog<br/>backed by PostgreSQL]
    end
    RSS --> R1 --> EX
    DOC --> R2 --> EX
    EX --> K
    HF --> R3
    CC --> R3
    R3 --> BR
    K --> F1 --> BR
    F1 --> SI
    K --> F2 --> GO
    K --> F3 --> K
    SR -.-> EX
    SR -.-> F1
    EX -.->|invalid| DLQ
    AF --> SP
    BR --> SP --> SI --> SP --> GO
    CAT -.-> BR
    CAT -.-> SI
    CAT -.-> GO
```

---

## 5. Responsibility boundaries

| Data Platform owns | Data Platform does NOT own |
|---|---|
| Kafka cluster, topic creation, ACLs, Schema Registry | The content of `article.*` payloads (AI Application defines them, Data Platform registers and enforces compatibility) |
| Ingestors for GDELT and historical data | Press release upload endpoint (AI Application) |
| Flink jobs and their checkpoints | Qdrant indexing (AI Application consumes `news.article.ingested`) |
| MinIO buckets `writeops-landing`, `writeops-lakehouse` | Bucket `writeops-mlflow`, `writeops-dvc` (MLOps Platform) |
| Iceberg catalog and all tables | Model training on gold tables (MLOps Platform) |
| Spark jobs, Airflow DAGs | LLM evaluation logic (LLMOps) |
| Great Expectations suites, OpenLineage emission | Kubernetes cluster itself, Prometheus server (MLOps Platform) |

**Rule:** a producer team defines its payload; Data Platform is the guardian of the **schema compatibility rules** and the topic configuration.

---

## 6. Technology stack

| Technology | Why selected | Problem solved | Mandatory | Overlaps | Postpone? |
|---|---|---|---|---|---|
| Redpanda (dev) / Apache Kafka (advanced) | Industry-standard log; Redpanda speaks the Kafka API in a single C++ binary | Decouples producers from consumers; replay | Yes | — | No |
| Schema Registry (Redpanda built-in or Confluent) | Central schema versions | Breaking changes between teams | Yes | — | No |
| Avro | Compact binary, strong schema evolution rules | Payload validation | Yes | Protobuf (equivalent) | No |
| Apache Flink 1.20 | True event-time streaming with exactly-once state | Windows, late data, stateful metrics | Yes | Spark Structured Streaming (we keep Spark for batch only) | After first consumer |
| MinIO | S3-compatible object storage on-prem | Cheap, scalable file storage | Yes | — | No |
| Apache Iceberg | Open table format with ACID, snapshots, schema evolution | Turns files into reliable tables | Yes | Delta Lake (sketch) — replaced | No |
| Apache Spark 3.5 (PySpark) | Mature distributed batch engine with Iceberg support | Historical processing | Yes | — | Until lakehouse exists |
| Apache Airflow | DAG scheduling with retries and backfills | Scheduled batch jobs | Recommended | cron | Yes |
| Great Expectations | Declarative data tests | Silent bad data | Recommended | Custom checks | Yes |
| OpenLineage | Standard lineage events | "Where did this table come from?" | `[OPTIONAL]` | — | Yes |

### Kafka versus Redpanda

| Criterion | Apache Kafka (KRaft) | Redpanda |
|---|---|---|
| Runtime | JVM (Java) | C++ (Seastar), no JVM |
| Minimum dev memory | ~1.5–2 GB per broker | ~1 GB per broker |
| Schema Registry | Separate service | Built in |
| API | Reference implementation | Kafka-protocol compatible |
| Learning value | Exposes all internals (KRaft controllers, configs) | Same client concepts, fewer moving parts |

**Decision:** use Redpanda in the development profile to save memory. All client code uses standard Kafka clients (`confluent-kafka`), so switching to Apache Kafka in the advanced profile needs only a bootstrap address change. Everything this handbook says about partitions, offsets and consumer groups applies to both.

---

## 7. Prerequisites

Learn in this order:

1. **Python** — async basics, typing, `requests`/`httpx`, virtual environments.
2. **Docker** — run a container, volumes, networks (MLOps Platform provides compose files).
3. **SQL** — `GROUP BY`, window functions, `MERGE`.
4. **Distributed systems basics** — what a partition is, what replication means, at-least-once vs exactly-once.
5. **Java/JVM awareness** — Flink and Spark run on the JVM; you will read JVM stack traces even when writing Python (PyFlink, PySpark).

Tools: `docker`, `kubectl`, `helm`, `python 3.11`, `rpk` (Redpanda CLI), `mc` (MinIO client), Java 17.

---

## 8. Data sources

### 8.1 What each source really is

| Source | Type | Access | Update frequency | Licence / attribution | Status |
|---|---|---|---|---|---|
| GDELT 2.0 event/GKG files | Bulk CSV files listed in `lastupdate.txt` | HTTP download | Every 15 minutes | GDELT data is free and open; cite the GDELT Project | `[PLANNED]` |
| GDELT RSS feeds | RSS/XML feeds of recently discovered article URLs | HTTP poll | Updated with each 15-minute cycle | Same as above; the **linked articles** belong to their publishers | `[PLANNED]` |
| GDELT DOC 2.0 API | JSON search API over recent coverage (rolling window, roughly the last 3 months) | HTTP poll with query | Near real time, query-based | Respect rate limits (keep to ~1 request / 5 s; back off on HTTP 429) | `[PLANNED]` |
| Hugging Face datasets (e.g. `cc_news`, `multi_news`, `cnn_dailymail`) | Static historical datasets | `datasets` library / Parquet download | Fixed versions | Each dataset has its own licence — check the dataset card before use | `[PLANNED]` |
| Common Crawl | Monthly web crawls in WARC/WAT/WET files | S3 / HTTPS | Monthly | Common Crawl terms of use; page content keeps original copyright | `[OPTIONAL]` (small sample only) |
| Internal app data | Articles, edits, feedback, agent runs | Kafka events from AI Application | Continuous | Our own data | `[PLANNED]` |

**Important honesty rules:**

- GDELT gives **metadata and URLs**, not full article text. Full text requires fetching the publisher page, which may be blocked, paywalled or copyrighted. We store extracted text only for internal research and keep the source URL for attribution.
- Hugging Face and Common Crawl are **historical**. They are loaded in batch, never presented as live streams.
- No public source provides journalist corrections. Corrections come **only** from our own application (`feedback.received`).

### 8.2 Polling versus push

```mermaid
sequenceDiagram
    participant G as GDELT server
    participant P as ingestor-gdelt-rss (poller)
    participant K as Kafka
    participant C as Flink consumer
    Note over G,P: PULL / polling - we ask on a schedule
    loop every 15 minutes
        P->>G: GET feed (If-None-Match: etag)
        alt changed
            G-->>P: 200 + new items
            P->>K: produce news.article.ingested
        else unchanged
            G-->>P: 304 Not Modified
        end
    end
    Note over K,C: PUSH-like from here - consumers receive events continuously
    K-->>C: poll() returns new records within milliseconds
```

- **Polling (pull):** the client asks repeatedly. Latency is bounded by the polling interval. Simple, but wastes requests and can miss data if the window is too long.
- **Push:** the source sends events when they happen (webhooks, WebSockets). GDELT does not offer push.
- Note that Kafka consumers technically also *poll* the broker, but with long-poll and tiny intervals; from the application point of view it behaves like a continuous stream.

---

## 9. Ingestion services

### 9.1 What and why

An ingestor is a small, long-running Python service that fetches data from a source, converts it to our event envelope and produces it to Kafka. We need dedicated services (not a notebook, not n8n) because ingestion must be **idempotent, observable and retry-safe**.

### 9.2 Ingestion pipeline internals

```mermaid
flowchart TD
    A[Scheduler tick] --> B[Fetch feed / API page]
    B -->|HTTP error| R[Retry with exponential backoff + jitter]
    R -->|max retries| M[Increment ingest_fetch_failures_total<br/>skip cycle]
    R --> B
    B --> C[Parse items]
    C --> D[Normalize URL<br/>lowercase host, strip utm_*, fragment]
    D --> E[Compute dedup key<br/>sha256 of normalized URL]
    E --> F{Seen in Redis/Postgres<br/>dedup store within 7 days?}
    F -->|yes| X[Drop - count duplicate]
    F -->|no| G[Extract article text<br/>trafilatura]
    G --> H[Validate against Avro schema]
    H -->|invalid| DLQ[Produce to news.article.ingested.dlq]
    H -->|valid| I[Produce to news.article.ingested<br/>key = dedup key]
    I --> J[Mark key as seen after ack]
```

### 9.3 Event produced

```json
{
  "event_id": "3b241101-e2bb-4255-8caf-4136c566a962",
  "event_type": "news.article.ingested",
  "timestamp": "2026-11-26T11:45:00Z",
  "source": "ingestor-gdelt-rss",
  "article_id": null,
  "execution_id": null,
  "schema_version": "1.0",
  "payload": {
    "doc_id": "b1946ac92492d2347c6235b4d2611184",
    "url": "https://example-news.com/2026/11/26/energy-deal",
    "title": "Countries sign regional energy deal",
    "language": "en",
    "source_domain": "example-news.com",
    "published_at": "2026-11-26T11:30:00Z",
    "gdelt_themes": ["ENV_ENERGY", "TAX_FNCACT"],
    "locations": ["Tunisia", "Italy"],
    "body_text": "…extracted text…",
    "extraction_status": "OK"
  }
}
```

`article_id` is `null` because this is source news, not a WriteOps article. The Kafka message key is `doc_id`.

### 9.4 Reference implementation — RSS poller

```python
# ingestion/gdelt_rss/poller.py  [PLANNED - reference implementation]
import hashlib, time, uuid, logging
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import feedparser, httpx, trafilatura
from tenacity import retry, stop_after_attempt, wait_exponential_jitter
from confluent_kafka import SerializingProducer
from confluent_kafka.schema_registry import SchemaRegistryClient
from confluent_kafka.schema_registry.avro import AvroSerializer

log = logging.getLogger("ingestor-gdelt-rss")
TOPIC = "news.article.ingested"

def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"),
                       urlencode(query), ""))

def doc_id(url: str) -> str:
    return hashlib.sha256(normalize_url(url).encode()).hexdigest()[:32]

@retry(stop=stop_after_attempt(5), wait=wait_exponential_jitter(initial=2, max=60))
def fetch(url: str, etag: str | None) -> httpx.Response:
    headers = {"User-Agent": "writeops-ingestor/0.1"}
    if etag:
        headers["If-None-Match"] = etag
    r = httpx.get(url, headers=headers, timeout=20)
    if r.status_code in (429, 500, 502, 503, 504):
        r.raise_for_status()          # triggers retry
    return r

def build_producer(cfg) -> SerializingProducer:
    sr = SchemaRegistryClient({"url": cfg.schema_registry_url})
    value_ser = AvroSerializer(sr, open("schemas/news_article_ingested.avsc").read())
    return SerializingProducer({
        "bootstrap.servers": cfg.bootstrap,
        "enable.idempotence": True,     # no duplicates from producer retries
        "acks": "all",
        "compression.type": "zstd",
        "linger.ms": 50,
        "key.serializer": lambda k, ctx: k.encode(),
        "value.serializer": value_ser,
    })

def run_cycle(cfg, producer, dedup):
    resp = fetch(cfg.feed_url, dedup.get_etag(cfg.feed_url))
    if resp.status_code == 304:
        return
    for entry in feedparser.parse(resp.text).entries:
        key = doc_id(entry.link)
        if dedup.seen(key):
            continue
        html = httpx.get(entry.link, timeout=20, follow_redirects=True).text
        text = trafilatura.extract(html) or ""
        event = {
            "event_id": str(uuid.uuid4()),
            "event_type": TOPIC,
            "timestamp": entry.get("published") and datetime(*entry.published_parsed[:6],
                          tzinfo=timezone.utc).isoformat() or datetime.now(timezone.utc).isoformat(),
            "source": "ingestor-gdelt-rss",
            "article_id": None, "execution_id": None, "schema_version": "1.0",
            "payload": {"doc_id": key, "url": entry.link, "title": entry.title,
                        "body_text": text, "extraction_status": "OK" if text else "EMPTY"},
        }
        producer.produce(TOPIC, key=key, value=event,
                         on_delivery=lambda err, msg, k=key: dedup.mark(k) if err is None else log.error(err))
    producer.flush()
    dedup.set_etag(cfg.feed_url, resp.headers.get("ETag"))
```

Key details:

- `enable.idempotence=True` + `acks=all`: the broker discards duplicate retries from the same producer session.
- The dedup key is marked **after** the broker acknowledges, so a crash before ack causes a re-send, not a loss (at-least-once). Downstream consumers deduplicate on `doc_id` / `event_id`.

### 9.5 Historical loader

Historical data goes **directly to the landing bucket and bronze Iceberg tables**, not through Kafka. Pushing millions of old rows through Kafka would only add cost and would wrongly suggest they are live events.

```python
# ingestion/historical/load_hf.py  [PLANNED]
from datasets import load_dataset
ds = load_dataset("vblagoje/cc_news", split="train")          # check licence on the dataset card
ds.to_parquet("s3://writeops-landing/hf/cc_news/v1/part-0.parquet",
              storage_options={"endpoint_url": "http://minio.writeops-data:9000"})
```

A Spark job then registers the Parquet into `writeops.bronze.news_articles_raw` with `source = 'hf:cc_news'`.

### 9.6 What can go wrong

| Problem | Effect | Mitigation |
|---|---|---|
| GDELT returns 429 | Missing cycle | Backoff, alert if 3 cycles fail |
| Publisher page blocks scraping | Empty body | `extraction_status=BLOCKED`, keep metadata only |
| Clock skew on `published_at` | Wrong windows | Use GDELT timestamp, validate it is not in the future |
| Dedup store lost | Duplicates | Downstream dedup in Flink and Iceberg `MERGE` |

---

## 10. Kafka internals

### 10.1 What is Kafka?

Kafka is a **distributed, append-only, partitioned log**. Producers append records; consumers read them by position (offset). Records are not deleted when read — they stay until the retention period expires. This is what allows replay.

### 10.2 Topic, partition, offset

```mermaid
flowchart LR
    subgraph TOPIC[Topic: article.published - 3 partitions]
        P0[Partition 0<br/>offset 0,1,2,3,4 ...]
        P1[Partition 1<br/>offset 0,1,2 ...]
        P2[Partition 2<br/>offset 0,1,2,3 ...]
    end
    PR[Producer] -->|hash key article-001 mod 3 = 1| P1
    PR -->|hash key article-007 mod 3 = 0| P0
```

- A **partition** is an ordered log file on disk (segment files + indexes).
- An **offset** is the position of a record within one partition.
- Ordering is guaranteed **only within a partition**. We key business events by `article_id`, so all events of one article are ordered.

### 10.3 What happens when an event is produced

```mermaid
sequenceDiagram
    autonumber
    participant App as Producer (writeops-api)
    participant SR as Schema Registry
    participant L as Partition leader (broker 1)
    participant F1 as Follower (broker 2)
    participant F2 as Follower (broker 3)
    App->>SR: get/register schema (cached after first call)
    SR-->>App: schema id 42
    App->>App: serialize: magic byte + schema id + Avro bytes
    App->>App: partitioner: murmur2(key) % partitions
    App->>App: batch records (linger.ms, batch.size), compress
    App->>L: ProduceRequest (producer id, sequence number)
    L->>L: append to segment file (page cache)
    F1->>L: Fetch (replication)
    F2->>L: Fetch (replication)
    L->>L: advance high watermark when ISR has the record
    L-->>App: ack (acks=all)
```

- **ISR (in-sync replicas):** followers that are caught up. With `acks=all` and `min.insync.replicas=2`, a write succeeds only when at least 2 replicas have it.
- **High watermark:** consumers can only read records up to this offset, so they never see data that could be lost in a leader failure.
- In the dev profile (single Redpanda broker) replication factor is 1: replication is explained but not demonstrated. The advanced profile uses 3 brokers.

### 10.4 Consumer groups

```mermaid
flowchart LR
    subgraph T[Topic feedback.received - 4 partitions]
        P0[P0]
        P1[P1]
        P2[P2]
        P3[P3]
    end
    subgraph G1[Group flink-lakehouse-writer]
        C1[instance A]
        C2[instance B]
    end
    subgraph G2[Group llmops-feedback-analyzer]
        C3[instance A]
    end
    P0 --> C1
    P1 --> C1
    P2 --> C2
    P3 --> C2
    P0 --> C3
    P1 --> C3
    P2 --> C3
    P3 --> C3
```

- Each group gets **all** records. Within a group, each partition is assigned to **one** consumer.
- More consumers than partitions = idle consumers. So the partition count is the maximum parallelism.
- When an instance joins or leaves, the group **rebalances**. Use the cooperative-sticky assignor to avoid stop-the-world rebalances.

### 10.5 Offsets and delivery semantics

```mermaid
stateDiagram-v2
    [*] --> Polled: poll() returns record at offset N
    Polled --> Processed: business logic
    Processed --> Committed: commit offset N+1
    Committed --> [*]
    Polled --> Crash1: crash before processing
    Processed --> Crash2: crash before commit
    Crash1 --> Polled: restart from last commit - reprocess N
    Crash2 --> Polled: restart - reprocess N (duplicate side effect)
```

| Semantics | How | Risk |
|---|---|---|
| At-most-once | Commit **before** processing | Data loss on crash |
| At-least-once | Commit **after** processing | Duplicates on crash → consumers must be idempotent |
| Exactly-once (Kafka → Kafka) | Transactions: `transactional.id`, read_committed consumers | Only covers Kafka writes; external side effects still need idempotency |

**WriteOps rule:** all services use at-least-once + idempotent consumers (dedup on `event_id`). Flink jobs use checkpoint-based exactly-once into Iceberg and Kafka.

### 10.6 Topic architecture

| Topic | Partitions (dev) | Key | Retention | Cleanup |
|---|---|---|---|---|
| `news.article.ingested` | 6 | `doc_id` | 7 days | delete |
| `press-release.received` | 3 | `article_id` | 30 days | delete |
| `article.generated` | 3 | `article_id` | 30 days | delete |
| `article.reviewed` | 3 | `article_id` | 30 days | delete |
| `article.published` | 3 | `article_id` | 30 days | delete |
| `feedback.received` | 3 | `article_id` | 30 days | delete |
| `agent.execution.completed` | 3 | `article_id` | 14 days | delete |
| `quality.metric.calculated` | 3 | metric name | 7 days | delete |
| `prompt.candidate.created` | 1 | `candidate_id` | 90 days | delete |
| `prompt.candidate.evaluated` | 1 | `candidate_id` | 90 days | delete |
| `prompt.version.promoted` | 1 | prompt name | compact | compact |
| `model.version.promoted` | 1 | model name | compact | compact |
| `<topic>.dlq` | 1 | same | 30 days | delete |

The lakehouse keeps the long-term history; Kafka retention is only a replay buffer. Compacted topics keep the **latest** value per key — useful for "current production prompt version".

```bash
# infra/kafka/create-topics.sh  [PLANNED]
rpk topic create news.article.ingested -p 6 -r 1 -c retention.ms=604800000
rpk topic create article.published -p 3 -r 1 -c retention.ms=2592000000
rpk topic create prompt.version.promoted -p 1 -r 1 -c cleanup.policy=compact
for t in news.article.ingested press-release.received article.generated article.reviewed \
         article.published feedback.received agent.execution.completed; do
  rpk topic create "$t.dlq" -p 1 -r 1 -c retention.ms=2592000000
done
```

### 10.7 Idempotent consumer pattern

```python
# shared consumer helper  [PLANNED]
def handle(record, db):
    event = record.value()
    with db.transaction():
        inserted = db.execute(
            "INSERT INTO processed_events(event_id, consumer) VALUES (%s, %s) "
            "ON CONFLICT DO NOTHING RETURNING 1", (event["event_id"], "llmops-feedback-analyzer"))
        if not inserted:
            return                     # already processed: skip
        apply_business_logic(event, db)  # same transaction as the dedup insert
```

---

## 11. Schema Registry and Avro

### 11.1 Why

Without schemas, AI Application can rename `article_id` to `articleId` and every consumer breaks silently. A **Schema Registry** stores versioned schemas and rejects incompatible changes **at produce time**.

### 11.2 How it works

```mermaid
sequenceDiagram
    participant Dev as AI Application CI
    participant SR as Schema Registry
    participant P as Producer
    participant C as Consumer
    Dev->>SR: POST compatibility check (subject article.published-value)
    SR-->>Dev: compatible = true
    P->>SR: register schema (first produce)
    SR-->>P: id = 17
    P->>C: [0x00][id=17][avro bytes] via Kafka
    C->>SR: GET schema 17 (cached)
    C->>C: deserialize with writer schema 17 and reader schema
```

Each message carries only a 5-byte header (magic byte + 4-byte schema ID), not the full schema.

### 11.3 Envelope schema (Avro)

```json
{
  "type": "record",
  "name": "ArticlePublished",
  "namespace": "io.writeops.events",
  "fields": [
    {"name": "event_id", "type": "string"},
    {"name": "event_type", "type": "string"},
    {"name": "timestamp", "type": {"type": "long", "logicalType": "timestamp-millis"}},
    {"name": "source", "type": "string"},
    {"name": "article_id", "type": ["null", "string"], "default": null},
    {"name": "execution_id", "type": ["null", "string"], "default": null},
    {"name": "schema_version", "type": "string"},
    {"name": "payload", "type": {
      "type": "record", "name": "ArticlePublishedPayload",
      "fields": [
        {"name": "version_id", "type": "string"},
        {"name": "title", "type": "string"},
        {"name": "published_by", "type": "string"},
        {"name": "word_count", "type": "int"},
        {"name": "prompt_version", "type": "string"},
        {"name": "section", "type": ["null", "string"], "default": null}
      ]}}
  ]
}
```

On the wire, `timestamp` is a long (milliseconds). In JSON examples and logs it is shown as ISO-8601. Both represent the same envelope field.

### 11.4 Compatibility rules

| Mode | Allowed change | WriteOps use |
|---|---|---|
| BACKWARD (default) | New consumers can read old data: add fields **with defaults**, delete fields | All topics |
| FORWARD | Old consumers can read new data | — |
| FULL | Both | `prompt.version.promoted`, `model.version.promoted` |

A breaking change (rename, type change) requires a **new major version** and a migration plan: produce to both versions during transition, or create `topic.v2`.

---

## 12. Apache Flink

### 12.1 What is Flink?

Flink is a distributed engine for **stateful computations over unbounded streams**. It processes each event as it arrives, keeps state (counters, windows) in a fault-tolerant way, and reasons about **event time**.

### 12.2 Execution architecture

```mermaid
flowchart TB
    CL[Client: flink run / SQL gateway] -->|JobGraph| JM
    subgraph JM[JobManager]
        DISP[Dispatcher]
        RM[ResourceManager]
        JMA[JobMaster<br/>schedules tasks,<br/>triggers checkpoints]
    end
    subgraph TM1[TaskManager 1]
        S1[Slot 1: Source -> Map]
        S2[Slot 2: Window -> Sink]
    end
    subgraph TM2[TaskManager 2 - advanced profile]
        S3[Slot 1]
        S4[Slot 2]
    end
    JMA --> S1
    JMA --> S2
    JMA --> S3
    JMA --> S4
    S1 -->|network buffers| S2
    TM1 -->|state snapshots| CK[(Checkpoints in<br/>s3://writeops-lakehouse/flink/checkpoints)]
```

- **JobManager** coordinates; **TaskManagers** run work in **slots**.
- Your program becomes a **JobGraph** of operators. Operators with the same parallelism and no shuffle are **chained** into one task to avoid serialization.
- **Parallelism** = how many parallel instances an operator has. For a Kafka source, parallelism should not exceed partition count.

### 12.3 Event time versus processing time

| | Event time | Processing time |
|---|---|---|
| Definition | When the event happened (`timestamp` in envelope) | When Flink sees it |
| Deterministic on replay | Yes | No |
| Handles out-of-order data | Yes (watermarks) | No |
| WriteOps use | All analytics | Only operational timeouts |

Example: an article published at 11:58 but delayed in the network and received at 12:03 belongs to the 11:00–12:00 hourly window under event time.

### 12.4 Watermarks

A **watermark** with value *T* is Flink's statement: "I believe no more events with timestamp ≤ *T* will arrive." When the watermark passes the end of a window, the window fires.

```mermaid
flowchart LR
    E1["event t=12:00:05"] --> E2["event t=12:00:02<br/>(out of order)"] --> E3["event t=12:00:09"] --> W["watermark = max_seen - 5s<br/>= 12:00:04"] --> E4["event t=12:00:11"]
```

```mermaid
stateDiagram-v2
    [*] --> Open: first event for window 12:00-12:05
    Open --> Open: events arrive (t within window)
    Open --> Fired: watermark >= 12:05
    Fired --> LateUpdate: late event within allowedLateness (1 min)
    LateUpdate --> Fired: emit updated result
    Fired --> Purged: watermark >= 12:06 (end + lateness)
    Purged --> [*]
    Purged --> SideOutput: later events -> late-events side output
```

- **Bounded out-of-orderness** (5 s for business events, 2 min for GDELT) sets how long we wait.
- **Allowed lateness** re-fires a window with corrected results.
- **Side output** captures events that are too late; we write them to `bronze.events_raw` anyway so no data is lost.
- **Idle sources**: if a partition receives nothing, its watermark does not advance and blocks all windows. Use `withIdleness(Duration.ofMinutes(1))`.

### 12.5 Windows

```mermaid
flowchart TB
    subgraph Tumbling[Tumbling 5 min - no overlap]
        T1[12:00-12:05] --- T2[12:05-12:10] --- T3[12:10-12:15]
    end
    subgraph Sliding[Sliding 10 min every 5 min - overlap]
        S1[12:00-12:10] --- S2[12:05-12:15] --- S3[12:10-12:20]
    end
    subgraph Session[Session gap 30 min - per key, activity based]
        X1[edits 12:00, 12:04, 12:20] --- GAP[gap > 30 min] --- X2[edits 13:10, 13:12]
    end
```

| Window | WriteOps job | Question answered |
|---|---|---|
| Tumbling 1 h | `news-trends` | Articles per GDELT theme per hour |
| Sliding 1 h / 5 min | `article-quality` | Rolling approval rate, rolling edit ratio |
| Session (gap 30 min, key `article_id`) | `review-sessions` | How long journalists actively edit one article |

### 12.6 State and checkpointing

State (window contents, counters) lives in a **state backend**. We use **RocksDB** (on local disk, spills beyond memory) with incremental checkpoints to MinIO.

```mermaid
sequenceDiagram
    participant JM as JobMaster
    participant SRC as Kafka source
    participant OP as Window operator
    participant SNK as Iceberg sink
    participant S3 as MinIO
    JM->>SRC: trigger checkpoint 42
    SRC->>SRC: snapshot Kafka offsets
    SRC->>OP: barrier 42 (in-band with records)
    OP->>OP: align barriers from all inputs
    OP->>S3: async snapshot of RocksDB state
    OP->>SNK: barrier 42
    SNK->>S3: flush data files (not yet committed)
    SNK-->>JM: ack 42
    JM->>JM: checkpoint 42 complete
    JM->>SNK: notifyCheckpointComplete(42)
    SNK->>SNK: Iceberg commit (new snapshot)
```

This is the **Chandy–Lamport-style barrier snapshot**. On failure Flink restores state and Kafka offsets from the last completed checkpoint and replays. Because the Iceberg sink only commits on checkpoint completion (two-phase commit), the lakehouse sees each event **exactly once**.

Exactly-once caveats:

- Only true end-to-end if the sink is transactional (Iceberg, Kafka transactions). HTTP calls from Flink are at-least-once.
- Consumers of Flink's Kafka output must use `isolation.level=read_committed`.
- Kafka transactions time out (`transaction.timeout.ms`), so checkpoint interval must be smaller than that.

### 12.7 Reference Flink SQL job — lakehouse writer

```sql
-- flink/sql/lakehouse_writer.sql  [PLANNED]
CREATE CATALOG lake WITH (
  'type' = 'iceberg',
  'catalog-type' = 'rest',
  'uri' = 'http://iceberg-rest.writeops-data:8181',
  'warehouse' = 's3://writeops-lakehouse/',
  'io-impl' = 'org.apache.iceberg.aws.s3.S3FileIO',
  's3.endpoint' = 'http://minio.writeops-data:9000',
  's3.path-style-access' = 'true'
);

CREATE TABLE article_published_src (
  event_id STRING, event_type STRING, `timestamp` TIMESTAMP_LTZ(3),
  source STRING, article_id STRING, execution_id STRING, schema_version STRING,
  payload ROW<version_id STRING, title STRING, published_by STRING,
              word_count INT, prompt_version STRING, section STRING>,
  WATERMARK FOR `timestamp` AS `timestamp` - INTERVAL '5' SECOND
) WITH (
  'connector' = 'kafka',
  'topic' = 'article.published',
  'properties.bootstrap.servers' = 'redpanda.writeops-data:9092',
  'properties.group.id' = 'flink-lakehouse-writer',
  'scan.startup.mode' = 'group-offsets',
  'properties.auto.offset.reset' = 'earliest',
  'value.format' = 'avro-confluent',
  'value.avro-confluent.url' = 'http://redpanda.writeops-data:8081'
);

SET 'execution.checkpointing.interval' = '60 s';
SET 'execution.checkpointing.mode' = 'EXACTLY_ONCE';

INSERT INTO lake.bronze.events_raw
SELECT event_id, event_type, `timestamp`, source, article_id, execution_id,
       schema_version, CAST(payload AS STRING) AS payload_json, CURRENT_TIMESTAMP AS ingested_at
FROM article_published_src;
```

### 12.8 Reference Flink SQL job — rolling quality metrics

```sql
-- flink/sql/article_quality.sql  [PLANNED]
INSERT INTO quality_metric_sink          -- Kafka sink -> quality.metric.calculated
SELECT
  'approval_rate_1h' AS metric_name,
  window_end,
  CAST(SUM(CASE WHEN payload.decision = 'approved' THEN 1 ELSE 0 END) AS DOUBLE)
     / COUNT(*) AS metric_value,
  COUNT(*) AS sample_size
FROM TABLE(
  HOP(TABLE article_reviewed_src, DESCRIPTOR(`timestamp`), INTERVAL '5' MINUTES, INTERVAL '1' HOUR))
GROUP BY window_start, window_end;
```

`sample_size` is included so LLMOps can ignore metrics computed on too few events.

### 12.9 Backpressure

When a sink is slow (e.g. MinIO busy), upstream buffers fill and Flink slows the source automatically — this is **backpressure**. It is healthy short-term; long-term it means you need more parallelism or faster sinks. Watch `busyTimeMsPerSecond` and `backPressuredTimeMsPerSecond` in the Flink UI.

---

## 13. Object storage and Apache Iceberg

### 13.1 Why object storage

MinIO stores **objects** (immutable files addressed by key) through the S3 API. It is cheap and scales, but it is **not** a database: no transactions, no "rename" atomicity, no schema. Listing millions of files is slow.

### 13.2 Why a table format

If Flink writes Parquet files directly into a folder, Spark reading at the same moment can see half-written data, and there is no history. **Iceberg** adds a metadata layer that gives:

- ACID commits (readers see a full snapshot or nothing).
- Schema evolution by column ID (rename safely).
- Hidden partitioning.
- Snapshots and time travel.

### 13.3 Iceberg architecture

```mermaid
flowchart TD
    CAT[Iceberg REST catalog<br/>table -> current metadata pointer<br/>stored in Postgres iceberg_catalog] --> MJ[metadata/v3.metadata.json<br/>schema, partition spec, snapshots list]
    MJ --> SNAP[Snapshot 7781<br/>= manifest list]
    SNAP --> ML[snap-7781.avro<br/>manifest list]
    ML --> M1[manifest A.avro<br/>file paths + column stats]
    ML --> M2[manifest B.avro]
    M1 --> D1[data/day=2026-11-26/00001.parquet]
    M1 --> D2[data/day=2026-11-26/00002.parquet]
    M2 --> D3[data/day=2026-11-25/00001.parquet]
```

A commit is: write new data files → write new manifests → write new metadata JSON → **atomically swap the catalog pointer** (compare-and-swap). If two writers race, one retries. That swap is the only "transaction" — and it is enough.

### 13.4 Medallion layers

```mermaid
flowchart LR
    subgraph BRONZE[Bronze - raw, append-only]
        B1[news_articles_raw]
        B2[events_raw]
    end
    subgraph SILVER[Silver - cleaned, deduplicated, typed]
        S1[news_articles]
        S2[articles]
        S3[feedback]
        S4[agent_executions]
    end
    subgraph GOLD[Gold - business-ready aggregates and datasets]
        G1[article_quality_daily]
        G2[correction_training_set]
        G3[llm_eval_set]
        G4[topic_trends_hourly]
    end
    B1 -->|dedup by doc_id, language detect| S1
    B2 -->|route by event_type, dedup event_id| S2
    B2 --> S3
    B2 --> S4
    S2 --> G1
    S3 --> G1
    S3 -->|join articles + diffs| G2
    S2 -->|sampled + human-labelled| G3
    S1 --> G4
```

| Layer | Contains | Written by | Read by |
|---|---|---|---|
| Bronze | Exactly what arrived (+ `ingested_at`) | Flink, historical loader | Spark only |
| Silver | Typed, deduplicated, one row per entity version | Spark (and Flink for simple cases) | Spark, LLMOps analysis |
| Gold | Datasets with a contract | Spark | LLMOps, MLOps Platform, Grafana |

### 13.5 Table definitions

```sql
-- spark/sql/ddl.sql  [PLANNED]
CREATE TABLE writeops.silver.feedback (
  feedback_id      STRING,
  article_id       STRING,
  execution_id     STRING,
  prompt_version   STRING,
  original_text    STRING,
  edited_text      STRING,
  rating           INT,
  correction_tags  ARRAY<STRING>,
  reviewer_id      STRING,
  event_time       TIMESTAMP,
  ingested_at      TIMESTAMP
) USING iceberg
PARTITIONED BY (days(event_time))
TBLPROPERTIES ('format-version'='2', 'write.parquet.compression-codec'='zstd');
```

`days(event_time)` is **hidden partitioning**: queries filter on `event_time`, and Iceberg prunes partitions automatically. Users never write `WHERE day = …`.

### 13.6 Snapshots, time travel and maintenance

```sql
-- Which snapshots exist?
SELECT snapshot_id, committed_at, operation FROM writeops.gold.correction_training_set.snapshots;

-- Reproduce the exact training data used by MLflow run X
SELECT * FROM writeops.gold.correction_training_set VERSION AS OF 4920394859203;

-- Schema evolution (safe: metadata-only)
ALTER TABLE writeops.silver.feedback ADD COLUMN edit_ratio DOUBLE;

-- Maintenance
CALL writeops.system.rewrite_data_files(table => 'bronze.events_raw',
     options => map('target-file-size-bytes','134217728'));       -- compaction
CALL writeops.system.expire_snapshots(table => 'bronze.events_raw',
     older_than => TIMESTAMP '2026-11-19 00:00:00', retain_last => 10);
CALL writeops.system.remove_orphan_files(table => 'bronze.events_raw');
```

- **Compaction:** Flink commits every 60 s, creating many small files. Small files slow reads. Compaction rewrites them into ~128 MB files.
- **Snapshot expiry:** every commit creates a snapshot; without expiry, metadata grows forever.
- **MLOps Platform contract:** every MLflow run records the Iceberg `snapshot_id` of the training table, so the dataset is reproducible (see [MLOps Platform](mlops-platform.md#9-data-and-model-versioning)).

---

## 14. Apache Spark batch processing

### 14.1 What and why

Spark processes large, **bounded** datasets in parallel. We use it for historical cleaning, silver/gold builds, and training/evaluation datasets.

### 14.2 Execution model

```mermaid
flowchart TD
    APP[PySpark script] --> DR[Driver: builds logical plan]
    DR --> CAT[Catalyst optimizer<br/>logical -> optimized -> physical plan]
    CAT --> DAG[DAG scheduler<br/>splits into stages at shuffles]
    DAG --> ST1[Stage 1: read + filter + map<br/>one task per input split]
    DAG --> ST2[Stage 2: after shuffle<br/>groupBy / join]
    ST1 -->|shuffle files| ST2
    ST1 --> EX1[Executor 1 tasks]
    ST1 --> EX2[Executor 2 tasks]
    ST2 --> EX1
    ST2 --> EX2
```

- **Lazy evaluation:** transformations build a plan; nothing runs until an **action** (`write`, `count`).
- **Narrow vs wide:** `filter` is narrow (no data movement); `groupBy`/`join` are wide and cause a **shuffle** — the most expensive operation.
- **Partitions** in Spark = chunks of data processed by one task (not the same as Kafka partitions).

### 14.3 Reference job — build silver feedback

```python
# spark/jobs/build_silver_feedback.py  [PLANNED]
from pyspark.sql import SparkSession, functions as F, Window

spark = (SparkSession.builder.appName("build_silver_feedback")
         .config("spark.sql.extensions",
                 "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions")
         .config("spark.sql.catalog.writeops", "org.apache.iceberg.spark.SparkCatalog")
         .config("spark.sql.catalog.writeops.type", "rest")
         .config("spark.sql.catalog.writeops.uri", "http://iceberg-rest.writeops-data:8181")
         .getOrCreate())

raw = spark.table("writeops.bronze.events_raw").where(F.col("event_type") == "feedback.received")

schema = "feedback_id STRING, original_text STRING, edited_text STRING, rating INT, " \
         "correction_tags ARRAY<STRING>, reviewer_id STRING, prompt_version STRING"
parsed = (raw.withColumn("p", F.from_json("payload_json", schema))
             .select("event_id", "article_id", "execution_id", F.col("timestamp").alias("event_time"),
                     "ingested_at", "p.*"))

# Deduplicate: keep first occurrence of each event_id
w = Window.partitionBy("event_id").orderBy("ingested_at")
dedup = parsed.withColumn("rn", F.row_number().over(w)).where("rn = 1").drop("rn", "event_id")

dedup.createOrReplaceTempView("incoming")
spark.sql("""
  MERGE INTO writeops.silver.feedback t
  USING incoming s ON t.feedback_id = s.feedback_id
  WHEN NOT MATCHED THEN INSERT *
""")
```

`MERGE` makes the job **idempotent**: running it twice does not duplicate rows.

### 14.4 Gold correction training set (contract with MLOps Platform)

```sql
-- spark/sql/gold_correction_training_set.sql  [PLANNED]
INSERT OVERWRITE writeops.gold.correction_training_set
SELECT f.feedback_id, f.article_id, f.original_text, f.edited_text,
       element_at(f.correction_tags, 1)  AS label,       -- primary label chosen by reviewer
       f.prompt_version, f.event_time,
       CASE WHEN abs(hash(f.article_id)) % 10 < 8 THEN 'train'
            WHEN abs(hash(f.article_id)) % 10 = 8 THEN 'val' ELSE 'test' END AS split
FROM writeops.silver.feedback f
WHERE size(f.correction_tags) > 0 AND f.original_text <> f.edited_text;
```

Split by `article_id` hash so the same article never appears in both train and test (prevents leakage).

### 14.5 Spark resources (dev)

```bash
spark-submit --master k8s://https://kubernetes.default.svc \
  --conf spark.executor.instances=2 --conf spark.executor.cores=1 \
  --conf spark.executor.memory=2g --conf spark.driver.memory=1g \
  --conf spark.sql.shuffle.partitions=16 \
  spark/jobs/build_silver_feedback.py
```

Default `spark.sql.shuffle.partitions=200` creates 200 tiny tasks on our small data; 16 is enough.

---

## 15. Airflow orchestration

Airflow runs **batch DAGs** on schedules with retries and backfills. It does not process data itself; it triggers Spark jobs.

```mermaid
flowchart LR
    S[sensor: wait for<br/>bronze snapshot of today] --> A[spark: build_silver_news]
    S --> B[spark: build_silver_feedback]
    B --> C[GE: validate silver.feedback]
    A --> D[GE: validate silver.news_articles]
    C --> E[spark: build gold tables]
    D --> E
    E --> F[iceberg maintenance:<br/>compaction + expire snapshots]
    E --> G[emit OpenLineage + notify<br/>MLOps Platform dataset ready]
```

```python
# airflow/dags/nightly_lakehouse.py  [PLANNED]
from airflow import DAG
from airflow.providers.cncf.kubernetes.operators.spark_kubernetes import SparkKubernetesOperator
from datetime import datetime, timedelta

with DAG("nightly_lakehouse", start_date=datetime(2026, 12, 1), schedule="0 2 * * *",
         catchup=False, default_args={"retries": 2, "retry_delay": timedelta(minutes=10)}) as dag:
    silver_feedback = SparkKubernetesOperator(task_id="build_silver_feedback",
        namespace="writeops-data", application_file="spark/build_silver_feedback.yaml")
    gold = SparkKubernetesOperator(task_id="build_gold",
        namespace="writeops-data", application_file="spark/build_gold.yaml")
    silver_feedback >> gold
```

Before Airflow is ready, a Kubernetes `CronJob` running `spark-submit` is an acceptable first step.

---

## 16. Data quality and governance

### 16.1 Data contracts

A **data contract** is a written agreement on schema, semantics, freshness and quality for a dataset.

```yaml
# contracts/gold.correction_training_set.yaml  [PLANNED]
dataset: writeops.gold.correction_training_set
owner: team-1-data
consumers: [team-4-mlops]
schema:
  - {name: feedback_id, type: string, required: true, unique: true}
  - {name: original_text, type: string, required: true}
  - {name: edited_text, type: string, required: true}
  - {name: label, type: string, allowed: [factual_error, style, grammar, structure, tone, missing_info, other]}
  - {name: split, type: string, allowed: [train, val, test]}
freshness: {max_age_hours: 26}
quality:
  - "no article_id appears in more than one split"
  - "each label has >= 20 rows in train before training is allowed"
versioning: "breaking change => new table name *_v2, 2-week overlap"
```

The label list is shared with LLMOps (feedback taxonomy) and MLOps Platform (classifier classes).

### 16.2 Great Expectations

```python
# quality/suites/silver_feedback.py  [PLANNED]
import great_expectations as gx
ctx = gx.get_context()
batch = ctx.data_sources.add_spark("lake").add_dataframe_asset("feedback") \
          .add_batch_definition_whole_dataframe("all").get_batch(
              batch_parameters={"dataframe": spark.table("writeops.silver.feedback")})
suite = gx.ExpectationSuite("silver_feedback")
suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="article_id"))
suite.add_expectation(gx.expectations.ExpectColumnValuesToBeUnique(column="feedback_id"))
suite.add_expectation(gx.expectations.ExpectColumnValuesToBeBetween(column="rating", min_value=1, max_value=5))
result = batch.validate(suite)
assert result.success, result
```

### 16.3 Lineage with OpenLineage

```mermaid
flowchart LR
    J1[Job: flink lakehouse-writer] --> D1[(bronze.events_raw)]
    D1 --> J2[Job: spark build_silver_feedback]
    J2 --> D2[(silver.feedback)]
    D2 --> J3[Job: spark build_gold]
    J3 --> D3[(gold.correction_training_set)]
    D3 --> J4[MLflow run - MLOps Platform]
```

Spark and Airflow have OpenLineage integrations that emit `START`/`COMPLETE` run events with input and output datasets to a backend such as Marquez. Status: `[OPTIONAL]`.

### 16.4 Freshness and duplicates

| Check | Where | Threshold |
|---|---|---|
| Latest `news.article.ingested` < 30 min old | Prometheus alert on ingestor metric | Warning at 30 min, critical at 60 min |
| Bronze → silver lag | Airflow sensor | < 26 h |
| Duplicate `event_id` in silver | GE expectation | 0 |
| Duplicate `doc_id` in silver.news_articles | GE expectation | 0 |

---

## 17. Streaming versus batch

| Aspect | Streaming (Flink) | Batch (Spark) |
|---|---|---|
| Data | Unbounded | Bounded |
| Latency | Seconds | Minutes–hours |
| Time model | Event time, watermarks | Whole dataset known |
| State | Long-lived, checkpointed | Per job |
| Typical failure | Lag, backpressure | Job fails, rerun |
| Correctness tool | Checkpoints + 2PC | Idempotent overwrite / MERGE |
| WriteOps use | Live metrics, bronze writes | Silver/gold, training data |

```mermaid
flowchart TB
    K[(Kafka)] --> F[Flink - freshness]
    F --> BR[(Iceberg bronze)]
    F --> RT[live metrics]
    BR --> SP[Spark - completeness]
    HIST[historical datasets] --> BR
    SP --> GO[(gold)]
    GO --> REPRO[reproducible training<br/>and evaluation]
```

This is a **Kappa-leaning hybrid**: one event log feeds both paths, and the lakehouse is the single source of truth. Batch can recompute anything the stream produced (late data, bug fixes).

---

## 18. Directory structure

```text
data-platform/                         # [PLANNED]
├── ingestion/
│   ├── common/        (envelope.py, dedup.py, metrics.py)
│   ├── gdelt_rss/     (poller.py, Dockerfile)
│   ├── gdelt_api/     (client.py, Dockerfile)
│   └── historical/    (load_hf.py, load_commoncrawl.py)
├── schemas/                           # Avro schemas, one per event type
│   ├── envelope.avsc
│   ├── news_article_ingested.avsc
│   └── article_published.avsc ...
├── infra/kafka/       (create-topics.sh, acl.yaml)
├── flink/
│   ├── sql/           (lakehouse_writer.sql, article_quality.sql, news_trends.sql)
│   └── deploy/        (FlinkDeployment yaml for the Flink Kubernetes Operator)
├── spark/
│   ├── jobs/          (build_silver_*.py, build_gold.py)
│   └── sql/ddl.sql
├── airflow/dags/
├── quality/suites/
├── contracts/
├── tests/             (unit/, integration/, contract/)
└── docker-compose.data.yml
```

---

## 19. Environment configuration and installation

```bash
# .env.example  [PLANNED] - never commit real values
KAFKA_BOOTSTRAP=redpanda.writeops-data:9092
SCHEMA_REGISTRY_URL=http://redpanda.writeops-data:8081
MINIO_ENDPOINT=http://minio.writeops-data:9000
MINIO_ACCESS_KEY=<from-secret>
MINIO_SECRET_KEY=<from-secret>
ICEBERG_REST_URI=http://iceberg-rest.writeops-data:8181
GDELT_RSS_URL=<gdelt feed url>
GDELT_POLL_INTERVAL_SECONDS=900
```

Local quick start (Docker Compose provided by MLOps Platform, data section shown):

```yaml
# docker-compose.data.yml  [PLANNED]
services:
  redpanda:
    image: redpandadata/redpanda:v24.2.7
    command: [redpanda, start, --mode, dev-container, --smp, "1", --memory, 1G,
              --kafka-addr, "PLAINTEXT://0.0.0.0:9092", --advertise-kafka-addr, "PLAINTEXT://redpanda:9092"]
    ports: ["9092:9092", "8081:8081"]
  minio:
    image: minio/minio:RELEASE.2024-10-13T13-34-11Z
    command: server /data --console-address ":9001"
    environment: {MINIO_ROOT_USER: minioadmin, MINIO_ROOT_PASSWORD: minioadmin}   # dev only
    volumes: ["minio-data:/data"]
  iceberg-rest:
    image: tabulario/iceberg-rest:1.6.0
    environment:
      CATALOG_WAREHOUSE: s3://writeops-lakehouse/
      CATALOG_IO__IMPL: org.apache.iceberg.aws.s3.S3FileIO
      CATALOG_S3_ENDPOINT: http://minio:9000
volumes: {minio-data: {}}
```

```bash
docker compose -f docker-compose.data.yml up -d
mc alias set local http://localhost:9000 minioadmin minioadmin
mc mb local/writeops-landing local/writeops-lakehouse
bash infra/kafka/create-topics.sh
```

---

## 20. Implementation roadmap

```mermaid
gantt
    title Data Platform roadmap
    dateFormat YYYY-MM-DD
    axisFormat %d %b
    section Foundation
    Phase 1 - Learn Kafka, Iceberg basics     :p1, 2026-12-01, 4d
    Phase 2 - Compose stack up                :p2, after p1, 3d
    section Build
    Phase 3 - RSS ingestor to Kafka           :p3, after p2, 5d
    Phase 4 - Flink to Iceberg, Spark silver  :p4, after p3, 12d
    section Integrate
    Phase 5 - AI Application/LLMOps/MLOps Platform contracts            :p5, after p4, 7d
    Phase 6 - Tests and GE                    :p6, after p5, 5d
    Phase 7 - Metrics, alerts, recovery       :p7, after p6, 5d
    Phase 8 - Demo                            :milestone, after p7, 1d
```

| Phase | Objectives | Learn first | Files | Expected output | Acceptance criteria | Common mistakes | Depends on |
|---|---|---|---|---|---|---|---|
| 1. Foundation | Understand log, partitions, table formats | §10, §13 | notes | Team quiz passed | Can explain ISR and Iceberg commit | Skipping theory | — |
| 2. Environment | Local Redpanda, MinIO, Iceberg REST | Docker | `docker-compose.data.yml` | `rpk cluster info` OK, buckets exist | All containers healthy | Wrong advertised address | MLOps Platform compose base |
| 3. First component | RSS poller produces valid events | §9, §11 | `ingestion/gdelt_rss/*`, `schemas/*` | Events visible with `rpk topic consume` | 100 events, 0 duplicates after 2 cycles | Marking dedup before ack | — |
| 4. Core | Flink bronze writer; Spark silver/gold | §12, §14 | `flink/sql/*`, `spark/jobs/*` | Rows queryable in Spark | Kill TaskManager → no loss, no dupes | No watermark idleness | — |
| 5. Integration | Register AI Application/LLMOps schemas; deliver gold to LLMOps/MLOps Platform | §22 | `schemas/article_*.avsc`, contracts | MLOps Platform trains on gold | Contract tests green in CI | Changing schema without registry check | AI Application payloads, MLOps Platform CI |
| 6. Testing | Unit, integration, GE suites | §21 | `tests/*`, `quality/*` | CI job green | Coverage ≥ 70 % ingestion | Testing only happy path | MLOps Platform Jenkins |
| 7. Reliability | Metrics, lag alerts, DLQ replay | §23, §24 | ServiceMonitors, runbooks | Grafana dashboard | Alert fires when ingestor stopped | No alert on DLQ growth | MLOps Platform Prometheus |
| 8. Demo | Scripted scenario | §30 | `demo/` | Rehearsed demo | Runs in < 10 min | Untested live demo | All teams |

---

## 21. Testing strategy

```mermaid
flowchart TB
    U[Unit tests<br/>normalize_url, envelope builder, parsers] --> C[Contract tests<br/>schemas compatible in registry]
    C --> I[Integration tests<br/>Testcontainers: Redpanda + MinIO]
    I --> E[End-to-end<br/>RSS fixture -> Kafka -> Flink -> Iceberg query]
    E --> D[Data tests<br/>Great Expectations on silver/gold]
```

```python
# tests/unit/test_normalize.py  [PLANNED]
from ingestion.gdelt_rss.poller import normalize_url, doc_id
def test_utm_removed_and_lowercased():
    assert normalize_url("HTTPS://Ex.com/a/?utm_source=x&id=3#top") == "https://ex.com/a?id=3"
def test_same_article_same_id():
    assert doc_id("https://ex.com/a?utm_x=1") == doc_id("https://EX.com/a/")
```

```bash
# Contract test in CI: fail build if schema is incompatible
curl -s -X POST -H "Content-Type: application/vnd.schemaregistry.v1+json" \
  --data "{\"schema\": $(jq -Rs . < schemas/article_published.avsc)}" \
  $SCHEMA_REGISTRY_URL/compatibility/subjects/article.published-value/versions/latest \
  | jq -e '.is_compatible == true'
```

Fault-injection test: while Flink runs, `kubectl delete pod` the TaskManager, then verify `SELECT count(*), count(DISTINCT event_id)` are equal in bronze.

---

## 22. Integration contracts

| Contract | Direction | Format | Owner of schema | Owner of transport |
|---|---|---|---|---|
| `news.article.ingested` | Data Platform → AI Application | Avro / Kafka | Data Platform | Data Platform |
| `press-release.received`, `article.*`, `feedback.received`, `agent.execution.completed` | AI Application → Data Platform | Avro / Kafka | AI Application | Data Platform |
| `quality.metric.calculated` | Data Platform (Flink) and LLMOps → LLMOps / Grafana | Avro / Kafka | LLMOps defines payload; Flink uses it | Data Platform |
| `prompt.candidate.*`, `prompt.version.promoted` | LLMOps → Data Platform, AI Application | Avro / Kafka | LLMOps | Data Platform |
| `model.version.promoted` | MLOps Platform → Data Platform, AI Application | Avro / Kafka | MLOps Platform | Data Platform |
| `gold.correction_training_set` | Data Platform → MLOps Platform | Iceberg | Data Platform | Data Platform |
| `gold.llm_eval_set` | Data Platform → LLMOps | Iceberg | Data Platform (LLMOps defines required columns) | Data Platform |

Envelope (shared by all handbooks):

```json
{"event_id":"uuid","event_type":"article.published","timestamp":"2026-11-26T12:00:00Z",
 "source":"writeops-api","article_id":"article-001","execution_id":"execution-001",
 "schema_version":"1.0","payload":{}}
```

---

## 23. Error handling and failure recovery

```mermaid
flowchart TD
    A[Consumer receives record] --> B{Deserialize OK?}
    B -->|no| DLQ[Send raw bytes + error headers to topic.dlq]
    B -->|yes| C{Business validation OK?}
    C -->|no - permanent| DLQ
    C -->|yes| D[Process]
    D -->|transient error| R[Retry 3x with backoff]
    R -->|still failing| DLQ
    D -->|ok| E[Commit offset]
    DLQ --> M[Alert if dlq rate > 0 for 10 min]
    M --> H[Human inspects, fixes, replays with dlq-replayer]
```

| Failure | Detection | Recovery |
|---|---|---|
| Ingestor crash | Pod restart count, freshness alert | Kubernetes restarts; dedup prevents duplicates |
| Broker down (advanced profile) | Under-replicated partitions | Leader election from ISR |
| Flink job fails | Job status metric | Restart strategy: fixed-delay 3 attempts, then restore from last checkpoint |
| Poison message | DLQ rate | Fix producer, replay DLQ |
| Bad Spark output | GE failure | Iceberg `rollback_to_snapshot` |
| MinIO data loss | — | MLOps Platform backup (bucket replication / `mc mirror`) |

```sql
CALL writeops.system.rollback_to_snapshot('silver.feedback', 4920394859203);
```

---

## 24. Observability

| Metric | Source | Alert |
|---|---|---|
| `ingest_items_total{source,status}` | Ingestor (prometheus_client) | — |
| `ingest_last_success_timestamp` | Ingestor | No success for 30 min |
| `kafka_consumergroup_lag` | Redpanda/Kafka exporter | Lag > 10 000 for 10 min |
| `dlq_messages_total` | DLQ topics | Any growth for 10 min |
| `flink_jobmanager_job_lastCheckpointDuration` | Flink Prometheus reporter | > 30 s |
| `flink_..._numRecordsInPerSecond` | Flink | Drop to 0 |
| Iceberg file count per table | Spark maintenance job | > 5 000 small files |

```mermaid
flowchart LR
    ING[Ingestors /metrics] --> PROM[Prometheus - MLOps Platform]
    RP[Redpanda /public_metrics] --> PROM
    FL[Flink PrometheusReporter] --> PROM
    PROM --> GRAF[Grafana: Data Platform dashboard]
    PROM --> AM[Alertmanager]
```

Structured logs (JSON) must include `event_id`, `topic`, `partition`, `offset` for every error.

---

## 25. Security

- Kafka: SASL/SCRAM users per service and ACLs (`writeops-api` may write `article.*` only). In dev, PLAINTEXT is accepted and documented as a gap.
- MinIO: one access key per service with bucket policies; AI Application has no access to the lakehouse.
- Secrets in Kubernetes Secrets (MLOps Platform), never in Git or images.
- PII: reviewer IDs are pseudonymous; journalist names are not written into gold tables.
- Licensing: keep `source_domain` and `url` for attribution; do not redistribute full publisher text outside the project.

---

## 26. Performance and resources

| Component | Dev allocation | Tuning knob |
|---|---|---|
| Redpanda | 1 CPU, 2 GB | `--smp 1 --memory 1G` |
| Flink | JM 0.5 CPU/1 GB, TM 1 CPU/2 GB, 2 slots | parallelism = 2, checkpoint 60 s |
| Spark (on demand) | driver 1 GB, 2 × executor 1 core/2 GB | `shuffle.partitions=16` |
| MinIO | 0.25 CPU, 0.5 GB, 50 GB disk | — |
| Iceberg REST | 0.25 CPU, 0.5 GB | — |

Tips: compress with zstd; batch producer writes (`linger.ms=50`); keep Flink parallelism ≤ partitions; run Spark only when Flink load is low.

---

## 27. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Client connects then times out | Wrong `advertised` listener | Advertise the in-cluster DNS name |
| Flink windows never fire | Idle partition blocks watermark | `withIdleness`, or fewer partitions |
| `SerializationException: unknown magic byte` | Consumer reads non-Avro data | Check producer serializer |
| Iceberg `CommitFailedException` | Concurrent writers | Retries are automatic; reduce commit frequency |
| Spark job OOM | Skewed join key | Salt key or increase executor memory |
| Slow Iceberg queries | Too many small files | Run compaction |
| Consumer group stuck rebalancing | Processing longer than `max.poll.interval.ms` | Process faster or increase interval |

---

## 28. Common mistakes

1. Treating historical datasets as live streams.
2. Using processing time for business analytics.
3. Committing offsets before processing.
4. Forgetting a message key → no per-article ordering.
5. Creating 50 partitions "for scale" on a single dev broker.
6. Writing Parquet directly to MinIO without Iceberg.
7. Never compacting or expiring snapshots.
8. Changing a schema without a compatibility check.
9. Splitting train/test by row instead of by article.

---

## 29. Definition of Done and acceptance criteria

A Data Platform component is **done** when:

- [ ] Code reviewed and merged; Jenkins pipeline green.
- [ ] Schemas registered with compatibility mode set.
- [ ] Unit + integration tests pass; GE suite passes on sample data.
- [ ] Prometheus metrics exposed and visible in Grafana.
- [ ] Failure scenario tested (restart, poison message).
- [ ] Runbook entry written.

Testable acceptance criteria:

| ID | Criterion |
|---|---|
| DATA-AC1 | RSS ingestor produces ≥ 1 valid event per cycle when the feed has new items; 0 duplicates across 3 cycles. |
| DATA-AC2 | Killing the Flink TaskManager during load yields `count(*) == count(DISTINCT event_id)` in bronze. |
| DATA-AC3 | An event 30 s late is included in its window; an event 10 min late appears in the late side output and bronze. |
| DATA-AC4 | `VERSION AS OF` on `gold.correction_training_set` returns the dataset used in a recorded MLflow run. |
| DATA-AC5 | An incompatible schema change fails the CI contract test. |
| DATA-AC6 | Stopping the ingestor triggers the freshness alert within 35 minutes. |

---

## 30. Final demonstration scenario

1. Show the architecture diagram (§4).
2. Start the RSS poller; show events with `rpk topic consume news.article.ingested -n 3`.
3. Open the Flink UI: running jobs, checkpoints, watermarks.
4. Journalist (AI Application) publishes an article → show `article.published` in Kafka and, within one checkpoint, in `bronze.events_raw`.
5. Kill the TaskManager; show recovery and no duplicates.
6. Send a malformed event; show it in the DLQ and the Grafana alert.
7. Run the Spark gold job; show time travel to the previous snapshot.
8. Show the MLOps Platform MLflow run referencing the Iceberg snapshot ID.

---

## 31. Further learning

- *Designing Data-Intensive Applications* — Martin Kleppmann (chapters on logs, streams, batch).
- *Kafka: The Definitive Guide* — Shapira et al.
- Apache Flink documentation: "Timely Stream Processing", "Stateful Stream Processing", "Checkpointing".
- *Streaming Systems* — Akidau, Chernyak, Lax (watermarks, windows).
- Apache Iceberg specification (table spec v2).
- *Learning Spark, 2nd ed.* — Damji et al.
- GDELT Project documentation (DOC 2.0 API, GKG codebook).

---

## 32. Glossary

| Term | Meaning |
|---|---|
| Backpressure | Slowing producers when consumers cannot keep up |
| Bronze/Silver/Gold | Raw / cleaned / business-ready lakehouse layers |
| Checkpoint | Consistent snapshot of Flink state + source offsets |
| Compaction | Rewriting small files into larger ones |
| Consumer group | Set of consumers sharing a topic's partitions |
| DLQ | Dead-letter queue: topic for messages that cannot be processed |
| Event time | When an event happened in the real world |
| High watermark (Kafka) | Last offset replicated to all ISR; readable limit |
| Idempotent | Applying an operation twice has the same effect as once |
| ISR | In-sync replicas |
| Manifest | Iceberg file listing data files and statistics |
| Offset | Position of a record in a partition |
| Snapshot | Iceberg table state at one commit |
| Watermark (Flink) | Assertion that no older events are expected |

---

## 33. Interview and defense questions

**Q1. Why is ordering guaranteed only within a partition, and how does WriteOps rely on that?**
A partition is a single append-only log written by one leader, so its offsets define a total order. Different partitions live on different brokers and are written independently, so there is no global order. WriteOps keys all business events by `article_id`; the partitioner sends all events of one article to the same partition, so `article.generated` is always read before `article.published` for the same article.

**Q2. Is GDELT ingestion streaming?**
Not at the source. GDELT publishes updates every 15 minutes and we poll them. The latency floor is therefore the polling interval. Once in Kafka, the data is processed as a stream. Calling GDELT "push streaming" would be inaccurate.

**Q3. Explain how Flink achieves exactly-once into Iceberg.**
Flink injects checkpoint barriers into the stream. Each operator snapshots its state when the barrier passes. The Iceberg sink writes data files but only commits them (atomic metadata pointer swap) when the JobManager reports the checkpoint as complete. On failure, Flink restores state and Kafka offsets from the last completed checkpoint; uncommitted files are never visible, and replayed records produce the same commit once. External side effects outside a transactional sink are not covered.

**Q4. What is a watermark and what trade-off does its delay represent?**
A watermark *T* says no events older than *T* are expected. A larger delay waits longer for out-of-order events (more complete results) but increases result latency and state size. A smaller delay is fast but sends more events to the late path. We chose 5 s for internal events and 2 min for GDELT, plus allowed lateness and a side output so no data is lost.

**Q5. Why Iceberg instead of plain Parquet on MinIO?**
Object storage has no transactions. Iceberg adds atomic commits via a catalog pointer swap, snapshot isolation for concurrent Flink writes and Spark reads, safe schema evolution by column ID, hidden partitioning and time travel for reproducible training.

**Q6. How do you make a consumer idempotent?**
Store processed `event_id`s in the same transaction as the side effect (`INSERT … ON CONFLICT DO NOTHING`), or use naturally idempotent writes such as `MERGE` on a business key. Then at-least-once delivery cannot cause duplicate effects.

**Q7. How many partitions should a topic have?**
Enough to cover the maximum desired consumer parallelism and throughput, but not more: each partition costs file handles, memory and rebalance time. On one dev broker with tiny throughput, 3–6 is plenty. Increasing partitions later changes key-to-partition mapping, which breaks ordering for existing keys — so plan ahead.

**Q8. Why does the train/test split use a hash of `article_id`?**
Several feedback rows can come from one article. A random row split would put similar text in train and test, inflating scores (leakage). Hashing the article ID is deterministic and keeps each article in exactly one split.

**Q9. Kafka or Redpanda?**
Both implement the Kafka protocol. Redpanda uses less memory and includes a Schema Registry, which fits 32 GB. Apache Kafka is the reference and exposes KRaft internals. We code against the Kafka API, so the decision is reversible.

**Q10. What happens if a producer team makes a breaking schema change?**
The Schema Registry rejects the registration under BACKWARD compatibility, so the producer fails fast in CI (contract test) instead of breaking consumers in production. A true breaking change requires a new major version and a migration plan.

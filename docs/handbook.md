# WriteOps — Engineering Handbook

**WriteOps — A Production-Oriented Data Platform for Intelligent News Processing and Self-Improving AI Writing Agents.**

This folder is the main technical reference for the WriteOps academic project. It contains one global overview (this file) and four team handbooks. Each handbook is a standalone learning document, but all five files describe **one shared architecture**.

---

## Table of contents

1. [Repository status (read this first)](#1-repository-status-read-this-first)
2. [What WriteOps does](#2-what-writeops-does)
3. [The four components](#3-the-four-components)
4. [Global architecture](#4-global-architecture)
5. [Streaming and batch: two complementary pipelines](#5-streaming-and-batch-two-complementary-pipelines)
6. [Shared event architecture](#6-shared-event-architecture)
7. [Shared storage and naming conventions](#7-shared-storage-and-naming-conventions)
8. [Ownership matrix](#8-ownership-matrix)
9. [Technology stack and justification](#9-technology-stack-and-justification)
10. [Resource budget (16 vCPU / 32 GB)](#10-resource-budget-16-vcpu--32-gb)
11. [Global roadmap](#11-global-roadmap)
12. [Prototype versus production](#12-prototype-versus-production)
13. [Status labels](#13-status-labels)
14. [Documentation audit summary](#14-documentation-audit-summary)

### Component handbooks

| Component | Handbook | Mission in one sentence |
|---|---|---|
| Data Platform | [Data Engineering & Streaming](data-platform.md) | Move news data reliably from sources to Kafka, Flink and the Iceberg lakehouse. |
| AI Application | [AI Application & Agent Engineering](ai-application.md) | Build the FastAPI/Next.js application and the LangGraph writing agent with RAG. |
| LLMOps | [LLMOps & Self-Improvement](llmops.md) | Trace, evaluate and safely improve prompts, skills and knowledge from feedback. |
| MLOps Platform | [MLOps, DevOps & Platform](mlops-platform.md) | Train and serve the correction classifier, and run the whole platform on Kubernetes. |

---

## 1. Repository status (read this first)

The repository was inspected before writing this documentation. At the time of writing it contains:

```text
LLMOps/
├── sample.png      # Architecture sketch v1 (MLOps + LLMOps view)
├── sample2.png     # Architecture sketch v2 (stream + batch view)
└── docs/           # This handbook (generated)
```

There is **no source code, no configuration, no Dockerfile, no Kubernetes manifest and no CI pipeline** yet. Therefore:

- Every service, endpoint, topic and pipeline in these documents is labelled **`[PLANNED]`** unless stated otherwise.
- All code snippets are **reference implementations** to guide the teams. They are not copies of existing code.
- No benchmark results, dataset statistics or deployment states are reported, because none exist yet.

### Differences between the sketches and this handbook

The two architecture sketches are the only existing design artefacts. This handbook follows them, with three deliberate changes:

| Sketch element | Handbook decision | Reason |
|---|---|---|
| **Delta Lake** (sample2.png) | **Apache Iceberg** on MinIO | The reference stack requires Iceberg. Iceberg has first-class Flink and Spark support and an engine-neutral REST catalog. |
| **n8n workflows** (both sketches) | `[OPTIONAL]` — not in the core path | Ingestion needs retries, idempotency, metrics and schema validation. Plain Python services and Airflow cover this with less hidden behaviour. n8n can be added later for low-risk notifications. |
| "Press Release" as the only input | Press releases **and** GDELT-discovered news | Journalists submit press releases through the app. GDELT supplies the news context and analytics stream. |

---

## 2. What WriteOps does

WriteOps helps journalists turn source material (a press release, or a news event discovered through GDELT) into a draft article. An AI agent writes the draft, checks facts against retrieved knowledge, and a human journalist edits and approves it. The edits are then analysed to improve the system over time — **but only through evaluation and human approval**.

### Core business workflow

```mermaid
flowchart LR
    A[1. Ingest news<br/>GDELT RSS / API] --> B[2. Validate,<br/>normalize, enrich]
    B --> C[3. Publish events<br/>to Kafka]
    C --> D[4. Real-time<br/>processing - Flink]
    D --> E[5. Store in<br/>Iceberg lakehouse]
    E --> F[6. Historical analytics,<br/>training, evaluation]
    C --> G[7. Agent generates<br/>article draft]
    G --> H[8. Journalist edits<br/>and approves]
    H --> I[9. Feedback and<br/>corrections collected]
    I --> J[10. Recurring errors<br/>analysed]
    J --> K[11. Improvement<br/>candidates proposed]
    K --> L[12. Offline evaluation<br/>+ human approval]
    L -->|promoted| G
    M[13. Monitoring of the<br/>whole platform] -.-> D
    M -.-> G
    M -.-> L
```

The loop from step 12 back to step 7 is the "self-improving" part. It is a **controlled** loop: nothing reaches production without passing evaluation gates and a human approval step.

### Main actors

```mermaid
journey
    title A journalist's day with WriteOps
    section Prepare
      Log in to the workspace: 4: Journalist
      Submit a press release: 4: Journalist
      See related GDELT news: 3: Journalist
    section Generate
      Watch draft stream in (SSE): 5: Journalist, Agent
      Read fact-check warnings: 3: Journalist, Agent
    section Review
      Edit the draft: 3: Journalist
      Approve and publish: 5: Journalist
    section Improve
      Corrections analysed overnight: 4: LLMOps team
      Prompt candidate approved: 4: Reviewer
```

---

## 3. The four components

Each team owns a clear part of the platform. Teams communicate through **contracts**: Kafka event schemas, REST APIs, Iceberg tables and Helm charts.

```mermaid
flowchart TB
    subgraph T1[Data Engineering and Streaming]
        T1a[Ingestion services]
        T1b[Kafka + Schema Registry]
        T1c[Flink jobs]
        T1d[Spark + Iceberg lakehouse]
    end
    subgraph T2[AI Application]
        T2a[FastAPI backend]
        T2b[LangGraph agent]
        T2c[Qdrant RAG]
        T2d[Next.js frontend]
    end
    subgraph T3[LLMOps]
        T3a[Langfuse]
        T3b[Prompt registry]
        T3c[Evaluation - DeepEval / Ragas]
        T3d[Self-improvement loop]
    end
    subgraph T4[MLOps and Platform]
        T4a[Correction classifier + MLflow]
        T4b[Docker / Kubernetes / Helm]
        T4c[Jenkins CI/CD]
        T4d[Prometheus / Grafana / OTel]
    end
    T1b -->|news + press-release events| T2a
    T2a -->|article + execution events| T1b
    T2b -->|traces, feedback| T3a
    T3b -->|prompt versions| T2b
    T3d -->|evaluation events| T1b
    T1d -->|historical datasets| T4a
    T4a -->|inference API| T2a
    T4b -.->|runs everything| T1
    T4b -.-> T2
    T4b -.-> T3
```

### Integration boundaries

| Producer | Consumer | Integration |
|---|---|---|
| Data Platform | AI Application | Ingestion APIs and Kafka events (`press-release.received`, `news.article.ingested`) |
| AI Application | Data Platform | Article and execution events (`article.*`, `agent.execution.completed`, `feedback.received`) |
| AI Application | LLMOps | Article metadata, Langfuse traces and feedback |
| LLMOps | Data Platform | Evaluation and improvement events (`quality.metric.calculated`, `prompt.*`) |
| LLMOps | AI Application | Prompt registry API and evaluation interfaces |
| Data Platform | MLOps Platform | Historical datasets (Iceberg Gold tables) and data contracts |
| MLOps Platform | AI Application | ML inference API (correction classifier) |
| MLOps Platform | Everyone | Deployment, CI/CD and monitoring infrastructure |

---

## 4. Global architecture

The platform has six layers. They match `sample2.png`, with Iceberg replacing Delta Lake.

```mermaid
flowchart TB
    subgraph USERS[Users]
        J[Journalist]
        O[Operations]
        R[Prompt reviewer]
    end
    subgraph APP[Application layer - AI Application]
        WEB[Next.js workspace]
        API[FastAPI writeops-api]
        AG[LangGraph agent worker]
    end
    subgraph DATA[Data layer - Data Platform]
        ING[Ingestors<br/>RSS / GDELT API / historical]
        K[(Kafka / Redpanda<br/>+ Schema Registry)]
        FL[Flink jobs]
        SP[Spark batch jobs]
        LH[(MinIO + Iceberg<br/>bronze / silver / gold)]
    end
    subgraph KNOW[Knowledge and state]
        PG[(PostgreSQL)]
        QD[(Qdrant)]
    end
    subgraph LLMOPS[LLMOps - LLMOps]
        LF[Langfuse]
        PR[Prompt registry service]
        EV[Evaluation runner]
        SI[Improvement engine]
    end
    subgraph MLOPS[MLOps - MLOps Platform]
        MLF[MLflow]
        CLS[Correction classifier API]
        EVI[Evidently]
    end
    subgraph PLAT[Platform - MLOps Platform]
        K8S[Kubernetes + Helm]
        JEN[Jenkins]
        OBS[Prometheus / Grafana /<br/>Alertmanager / OTel]
    end
    J --> WEB --> API
    R --> PR
    O --> OBS
    API --> AG
    AG --> QD
    AG --> PR
    AG --> LF
    API --> PG
    API --> CLS
    ING --> K --> FL --> LH
    API <--> K
    FL --> K
    LH --> SP --> LH
    LH --> MLF
    LH --> EV
    EV --> SI --> PR
    SI --> K
    MLF --> CLS
    EVI -.-> CLS
    K8S -.-> APP
    K8S -.-> DATA
    OBS -.-> APP
    OBS -.-> DATA
```

### How one article travels through WriteOps

```mermaid
sequenceDiagram
    autonumber
    participant J as Journalist (Next.js)
    participant API as writeops-api
    participant K as Kafka
    participant AG as Agent worker
    participant PR as Prompt registry
    participant QD as Qdrant
    participant LF as Langfuse
    participant FL as Flink
    participant LH as Iceberg
    J->>API: POST /api/v1/press-releases
    API->>K: press-release.received
    K->>AG: consume (group agent-workers)
    AG->>PR: GET prompt "article-writer" label=production
    AG->>QD: retrieve related chunks
    AG->>LF: trace + generations
    AG->>API: draft + fact-check report
    API->>K: article.generated / agent.execution.completed
    API-->>J: SSE stream of draft tokens
    J->>API: PATCH edits, POST /approve
    API->>K: article.reviewed / article.published / feedback.received
    K->>FL: consume all business events
    FL->>LH: write bronze/silver tables
    FL->>K: quality.metric.calculated
```

---

## 5. Streaming and batch: two complementary pipelines

WriteOps uses **both** streaming and batch processing. They answer different questions.

| Question | Pipeline | Latency |
|---|---|---|
| "How many articles about topic X arrived in the last 10 minutes?" | Streaming (Flink) | Seconds |
| "What is the average edit distance of drafts this week?" | Streaming windows + Gold tables | Minutes |
| "Train a correction classifier on 6 months of feedback" | Batch (Spark) | Hours |
| "Run the regression evaluation set on a new prompt" | Batch (Spark / Python) | Minutes to hours |

### Streaming path

```mermaid
flowchart LR
    S1[GDELT RSS<br/>polled every 15 min] --> I[Ingestion services]
    S2[GDELT DOC API<br/>polled] --> I
    S3[writeops-api<br/>business events] --> K
    I --> K[(Kafka)]
    K --> F[Flink jobs]
    F --> RT[Real-time metrics<br/>Prometheus / Grafana]
    F --> LH[(Iceberg bronze/silver)]
    F --> DS[Downstream events<br/>quality.metric.calculated]
```

> **Important:** GDELT does not push events to us. Our ingestors **poll** GDELT on a schedule. The "stream" begins at Kafka: once data is in Kafka, every downstream consumer receives it as a continuous event stream. We never describe polling as native push streaming.

### Batch path

```mermaid
flowchart LR
    H1[Hugging Face datasets] --> M[(MinIO landing zone)]
    H2[Common Crawl WARC/WET<br/>sample] --> M
    M --> IB[(Iceberg bronze)]
    IB --> SP[Spark jobs<br/>scheduled by Airflow]
    SP --> SV[(Iceberg silver)]
    SV --> GD[(Iceberg gold)]
    GD --> DVC[DVC dataset snapshots]
    GD --> MLF[MLflow training runs]
    GD --> EVAL[Offline LLM evaluation sets]
```

Streaming gives **freshness**. Batch gives **completeness and reproducibility**. The lakehouse is the meeting point: Flink writes recent data into Iceberg, and Spark reads the same tables for historical work.

---

## 6. Shared event architecture

All teams use the **same event names and the same envelope**. The event type is also the Kafka topic name. Each handbook repeats this contract and explains it from its own point of view.

### Event catalogue

| Event type / topic | Primary producer | Main consumers | Status |
|---|---|---|---|
| `news.article.ingested` | Data Platform ingestors | Data Platform Flink, AI Application RAG indexer | `[PLANNED]` (Data Platform internal addition) |
| `press-release.received` | AI Application API (journalist upload) | AI Application agent worker, Data Platform Flink | `[PLANNED]` |
| `article.generated` | AI Application API | Data Platform Flink, LLMOps | `[PLANNED]` |
| `article.reviewed` | AI Application API | Data Platform Flink, LLMOps | `[PLANNED]` |
| `article.published` | AI Application API | Data Platform Flink, LLMOps | `[PLANNED]` |
| `feedback.received` | AI Application API | LLMOps, Data Platform Flink, MLOps Platform (classifier dataset) | `[PLANNED]` |
| `agent.execution.completed` | AI Application agent worker | Data Platform Flink, LLMOps | `[PLANNED]` |
| `quality.metric.calculated` | Data Platform Flink, LLMOps evaluator | LLMOps, Grafana | `[PLANNED]` |
| `prompt.candidate.created` | LLMOps improvement engine | LLMOps evaluator, Data Platform (lake) | `[PLANNED]` |
| `prompt.candidate.evaluated` | LLMOps evaluator | LLMOps reviewers, Data Platform (lake) | `[PLANNED]` |
| `prompt.version.promoted` | LLMOps prompt registry | AI Application agent (cache refresh), Data Platform | `[PLANNED]` |
| `model.version.promoted` | MLOps Platform model pipeline | AI Application API, Data Platform (lake) | `[PLANNED]` |

Every topic `X` has a dead-letter topic `X.dlq`, owned by the producer team.

### Common event envelope

```json
{
  "event_id": "8f14e45f-ceea-4e7a-9a3c-2b1f6e0d9a11",
  "event_type": "article.published",
  "timestamp": "2026-11-26T12:00:00Z",
  "source": "writeops-api",
  "article_id": "article-001",
  "execution_id": "execution-001",
  "schema_version": "1.0",
  "payload": {}
}
```

| Field | Meaning | Rule |
|---|---|---|
| `event_id` | Unique ID (UUID v4) | Used for idempotent consumption and deduplication |
| `event_type` | One of the catalogue names | Must equal the topic name |
| `timestamp` | Event time, UTC, ISO-8601 | Time the fact **happened**, not when it was sent; Flink uses it for event-time |
| `source` | Producing service name | e.g. `writeops-api`, `ingestor-gdelt-rss` |
| `article_id` | Business key | `null` when not applicable (e.g. ingestion events); used as Kafka message key when present |
| `execution_id` | Agent run ID | Links to the Langfuse trace ID; `null` when not applicable |
| `schema_version` | Payload schema version | `MAJOR.MINOR`; minor = backward compatible |
| `payload` | Event-specific body | Defined per event in Schema Registry (Avro) |

```mermaid
flowchart LR
    P[Producer service] -->|serialize Avro<br/>schema id from registry| T[(Kafka topic<br/>= event_type)]
    SR[(Schema Registry)] -.->|validate compatibility| P
    T --> G1[Consumer group A<br/>e.g. flink-lakehouse-writer]
    T --> G2[Consumer group B<br/>e.g. llmops-feedback-analyzer]
    G1 --> LH[(Iceberg)]
    G2 --> APP[Service logic]
    T -.->|poison message| DLQ[(topic.dlq)]
```

Each consumer group receives **every** event on a topic independently. Inside one group, partitions are split between instances, so each event is processed by **one** instance of that group.

---

## 7. Shared storage and naming conventions

| Resource | Name | Owner |
|---|---|---|
| Kubernetes namespaces | `writeops-data`, `writeops-app`, `writeops-llmops`, `writeops-mlops`, `writeops-observability` | MLOps Platform |
| MinIO bucket (lakehouse) | `s3://writeops-lakehouse/` | Data Platform |
| MinIO bucket (raw landing) | `s3://writeops-landing/` | Data Platform |
| MinIO bucket (ML artefacts) | `s3://writeops-mlflow/` | MLOps Platform |
| MinIO bucket (DVC remote) | `s3://writeops-dvc/` | MLOps Platform |
| Iceberg catalog | `writeops` (REST catalog), namespaces `bronze`, `silver`, `gold` | Data Platform |
| PostgreSQL databases | `writeops_app` (AI Application), `langfuse` (LLMOps), `mlflow` (MLOps Platform), `iceberg_catalog` (Data Platform), `airflow` (Data Platform) | MLOps Platform operates the server |
| Qdrant collections | `news_chunks`, `editorial_guidelines` | AI Application |
| Langfuse project | `writeops` | LLMOps |
| MLflow registered model | `correction-classifier` | MLOps Platform |

### Iceberg tables (shared contract)

```text
writeops.bronze.news_articles_raw        # raw ingestion events
writeops.bronze.events_raw               # every business event, as received
writeops.silver.news_articles            # cleaned, deduplicated news
writeops.silver.articles                 # article lifecycle (generated → published)
writeops.silver.feedback                 # journalist edits and ratings
writeops.silver.agent_executions         # agent run metadata
writeops.gold.article_quality_daily      # daily quality aggregates
writeops.gold.correction_training_set    # labelled correction pairs for MLOps Platform
writeops.gold.llm_eval_set               # curated evaluation set for LLMOps
writeops.gold.topic_trends_hourly        # news trend analytics
```

---

## 8. Ownership matrix

Every shared component has **one primary owner**. Other teams may contribute, but the owner decides and is on call.

| Component | Primary owner | Main users |
|---|---|---|
| Ingestion services (RSS, GDELT API, historical loaders) | Data Platform | — |
| Kafka cluster, topics, Schema Registry | Data Platform | All |
| Flink jobs | Data Platform | LLMOps (metrics) |
| Spark jobs, Airflow DAGs | Data Platform | LLMOps, MLOps Platform |
| MinIO buckets `landing` + `lakehouse`, Iceberg catalog | Data Platform | LLMOps, MLOps Platform |
| Great Expectations suites, OpenLineage | Data Platform | All |
| FastAPI `writeops-api`, PostgreSQL schema `writeops_app` | AI Application | All |
| LangGraph agent worker | AI Application | LLMOps |
| Qdrant collections, RAG indexer | AI Application | LLMOps (RAG evaluation) |
| Next.js frontend | AI Application | Journalists |
| Langfuse deployment and project config | LLMOps | AI Application |
| Prompt registry service | LLMOps | AI Application |
| DeepEval / Ragas evaluation runner, regression sets | LLMOps | MLOps Platform (CI gates) |
| Feedback analysis and improvement engine | LLMOps | AI Application |
| Correction classifier (training + serving) | MLOps Platform | AI Application, LLMOps |
| MLflow, DVC remote, Evidently | MLOps Platform | LLMOps |
| Docker base images, Kubernetes, Helm charts | MLOps Platform | All |
| Jenkins pipelines | MLOps Platform | All |
| Prometheus, Grafana, Alertmanager, OTel Collector | MLOps Platform | All |
| PostgreSQL server operation and backups | MLOps Platform | All |

---

## 9. Technology stack and justification

| Layer | Technology | Mandatory? | Can be postponed? | Owner |
|---|---|---|---|---|
| Streaming | Apache Kafka (KRaft) or Redpanda | Yes | No | Data Platform |
| Stream processing | Apache Flink | Yes | After first consumer works | Data Platform |
| Batch processing | Apache Spark (PySpark) | Yes | After lakehouse exists | Data Platform |
| Object storage | MinIO | Yes | No | Data Platform |
| Lakehouse | Apache Iceberg | Yes | No | Data Platform |
| Batch orchestration | Apache Airflow | Recommended | Yes (cron first) | Data Platform |
| Data quality | Great Expectations | Recommended | Yes | Data Platform |
| Data lineage | OpenLineage (+ Marquez UI) | `[OPTIONAL]` | Yes | Data Platform |
| Backend | FastAPI | Yes | No | AI Application |
| Frontend | Next.js | Yes | No | AI Application |
| Agent orchestration | LangGraph | Yes | No | AI Application |
| Vector database | Qdrant | Yes | No | AI Application |
| Operational database | PostgreSQL | Yes | No | MLOps Platform operates, AI Application schema |
| LLM observability | Langfuse | Yes | No | LLMOps |
| LLM evaluation | DeepEval / Ragas | Yes | No | LLMOps |
| ML experiments | MLflow | Yes | No | MLOps Platform |
| Dataset versioning | DVC | Yes | Yes (after first dataset) | MLOps Platform |
| ML monitoring | Evidently | Recommended | Yes | MLOps Platform |
| Containers | Docker | Yes | No | MLOps Platform |
| Orchestration | Kubernetes (k3d/kind/minikube) | Yes | Docker Compose first | MLOps Platform |
| Packaging | Helm | Yes | After raw manifests work | MLOps Platform |
| CI/CD | Jenkins | Yes | No | MLOps Platform |
| Metrics / dashboards / alerts | Prometheus / Grafana / Alertmanager | Yes | No | MLOps Platform |
| Telemetry | OpenTelemetry | Recommended | Yes | MLOps Platform |
| Workflow automation | n8n | `[OPTIONAL]` | Yes | — |

### Known overlaps (and how we resolve them)

- **Langfuse vs OpenTelemetry tracing:** Langfuse traces LLM calls (prompts, tokens, cost). OpenTelemetry traces HTTP/Kafka spans between services. They are linked by `execution_id` = Langfuse trace ID stored as an OTel span attribute.
- **MLflow model registry vs prompt registry:** MLflow versions trained ML models (MLOps Platform). The prompt registry versions prompts and agent skills (LLMOps). Langfuse prompt management **is** the prompt registry backend; LLMOps wraps it with an approval workflow.
- **Airflow vs Jenkins:** Airflow schedules **data** jobs. Jenkins builds and deploys **code and artefacts**. Jenkins never runs data pipelines; Airflow never deploys services.
- **Flink vs Spark:** Flink for continuous, low-latency, stateful processing. Spark for large historical batch jobs. Both read/write Iceberg.

---

## 10. Resource budget (16 vCPU / 32 GB)

The budget does not allow every component to run at once at full size. We use **profiles**.

### Development profile (default, everything core)

| Component | CPU request | Memory | Notes |
|---|---|---|---|
| Kubernetes system (k3d/k3s) | 0.5 | 1.0 GB | Control plane + CoreDNS + Traefik |
| Redpanda (1 broker) + Schema Registry built-in | 1.0 | 2.0 GB | Kafka API compatible, lower memory than Kafka+JVM |
| Flink JobManager + 1 TaskManager (2 slots) | 1.5 | 3.0 GB | Parallelism 2 |
| MinIO (single node) | 0.25 | 0.5 GB | |
| Iceberg REST catalog | 0.25 | 0.5 GB | |
| PostgreSQL (shared, multi-database) | 0.5 | 1.0 GB | |
| Qdrant | 0.5 | 1.0 GB | |
| writeops-api + agent worker + web | 1.0 | 2.0 GB | |
| Langfuse (web + worker) + ClickHouse + Redis | 1.5 | 4.0 GB | Langfuse v3 requires ClickHouse, Redis and S3 (MinIO) |
| MLflow + classifier API | 0.5 | 1.0 GB | |
| Prometheus + Grafana + Alertmanager | 0.75 | 1.5 GB | Short retention (3 days) |
| **Total** | **~8.25** | **~17.5 GB** | Leaves room for on-demand jobs |

### On-demand jobs (start only when needed)

| Job | CPU | Memory | When |
|---|---|---|---|
| Spark (driver + 2 executors) | 3 | 6 GB | Nightly batch / training-set build |
| Airflow (scheduler + webserver, LocalExecutor) | 1 | 2 GB | Only when running DAGs |
| Evaluation runner (DeepEval / Ragas) | 1 | 2 GB | Candidate evaluation |
| Model training | 2 | 4 GB | Training runs |
| Marquez (OpenLineage UI) | 0.5 | 1 GB | Optional demos |

LLM inference is assumed to be an **external API** (for example the Claude API). Self-hosting a 7B+ model is out of budget without a GPU and is marked `[FUTURE IMPROVEMENT]`.

### Advanced profile (optional)

- 3 Kafka brokers (KRaft) with replication factor 3 — demonstrates real replication, costs ~6 GB.
- Flink with 2 TaskManagers, parallelism 4.
- Prometheus retention 15 days, Loki for logs.
- Only possible if Spark and Airflow are stopped while it runs.

---

## 11. Global roadmap

```mermaid
gantt
    title WriteOps global roadmap (all teams)
    dateFormat  YYYY-MM-DD
    axisFormat  %d %b
    section Data Platform Data
    Kafka + first RSS ingestor           :t1a, 2026-12-01, 10d
    Iceberg bronze + Flink writer        :t1b, after t1a, 14d
    Spark silver/gold + Airflow          :t1c, after t1b, 14d
    section AI Application App
    FastAPI + Postgres skeleton          :t2a, 2026-12-01, 10d
    LangGraph agent v1 + SSE             :t2b, after t2a, 14d
    RAG + human review UI                :t2c, after t2b, 14d
    section LLMOps LLMOps
    Langfuse + prompt registry           :t3a, 2026-12-01, 10d
    Evaluation suite + regression set    :t3b, after t3a, 14d
    Feedback analysis + candidates       :t3c, after t3b, 14d
    section MLOps Platform Platform
    Compose dev stack + Jenkins          :t4a, 2026-12-01, 10d
    k8s + Helm + monitoring              :t4b, after t4a, 14d
    Classifier + MLflow + serving        :t4c, after t4b, 14d
    section Integration
    End-to-end demo                      :milestone, 2027-01-26, 1d
```

---

## 12. Prototype versus production

WriteOps is an **academic prototype with production-oriented engineering**. It is not production-ready because it runs on Kubernetes.

| Area | What we build | What real production would also need |
|---|---|---|
| Availability | Single-node Kubernetes, single broker in dev | Multi-node clusters, multi-AZ, replication factor 3 |
| Security | Kubernetes Secrets, JWT auth, network policies | External secret manager (Vault), SSO, audits, pen tests |
| Data | Sampled GDELT and datasets | Full licensing review, retention policies, GDPR process |
| LLM | External API with cost limits | Contracts, fallbacks across providers, red-teaming |
| Operations | Dashboards and alerts for the demo | 24/7 on-call, SLOs, incident management |

---

## 13. Status labels

| Label | Meaning |
|---|---|
| `[IMPLEMENTED]` | Exists in the repository and was verified. **Currently: nothing is implemented.** |
| `[PLANNED]` | Part of the agreed design for this project. |
| `[OPTIONAL]` | Useful, but the project succeeds without it. |
| `[FUTURE IMPROVEMENT]` | Out of scope for the academic project. |

---

## 14. Documentation audit summary

A consistency audit was run after writing all five files. Results:

- **Event names:** all handbooks use the 11 required events plus one documented addition (`news.article.ingested`) and the `*.dlq` convention.
- **Envelope:** identical 8-field envelope in all handbooks.
- **Storage:** all handbooks use the bucket, catalog, table and database names listed in [section 7](#7-shared-storage-and-naming-conventions).
- **Ownership:** every component in [section 8](#8-ownership-matrix) has exactly one owner; handbooks reference other teams' components as dependencies only.
- **Sketch inconsistencies:** Delta Lake → Iceberg and n8n → optional are documented in [section 1](#1-repository-status-read-this-first).
- **Status:** no component is labelled `[IMPLEMENTED]`, because the repository contains no code.

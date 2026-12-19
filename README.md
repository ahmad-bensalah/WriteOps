<p align="center">
  <img src="assets/writeops-logo.svg" alt="WriteOps logo: a fountain pen nib leaving a red editor's mark, inside a feedback loop that joins four component nodes" width="168">
</p>

<h1 align="center">WriteOps</h1>

<p align="center">
  A data platform for news processing and AI writing agents<br>
  that learn from journalists' edits, under evaluation and human approval.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/status-in%20development-F59E0B" alt="Status: in development">
  <img src="https://img.shields.io/badge/Kafka-+%20Flink-231F20?logo=apachekafka&logoColor=white" alt="Kafka and Flink">
  <img src="https://img.shields.io/badge/Iceberg-lakehouse-4338CA" alt="Apache Iceberg">
  <img src="https://img.shields.io/badge/LangGraph-agent-0D9488" alt="LangGraph agent">
  <img src="https://img.shields.io/badge/Airflow-3.4-017CEE?logo=apacheairflow&logoColor=white" alt="Apache Airflow 3.4">
</p>

<p align="center">
  <a href="#what-it-does">What it does</a>
  ·
  <a href="#architecture">Architecture</a>
  ·
  <a href="#components">Components</a>
  ·
  <a href="#repository-layout">Layout</a>
  ·
  <a href="#documentation">Documentation</a>
  ·
  <a href="#status">Status</a>
</p>

<br>

A journalist submits a press release, or GDELT surfaces a news event. An AI
agent writes a draft and checks its facts against retrieved knowledge. The
journalist edits and approves it. WriteOps then studies those edits to improve
its prompts, skills and knowledge. No change reaches production until it
passes offline evaluation and a human approves it.

## What it does

1. **Ingest** news from institutional feeds (EC Press Corner, gov.uk) and GDELT, plus press releases from the app.
2. **Stream** every event through Kafka (Redpanda) and Flink into an Iceberg lakehouse.
3. **Orchestrate** the Spark batch layer, maintenance and quality checks with Airflow.
4. **Write** drafts with a LangGraph agent that uses RAG over Qdrant.
5. **Review** drafts in a Next.js workspace, with the draft streamed over SSE.
6. **Learn** from corrections: trace with Langfuse, find recurring issues, propose prompt candidates, evaluate them against gates, and promote or roll back with a second reviewer *(code written; first full run pending)*.
7. **Run** everything on Kubernetes, with Jenkins, MLflow and Prometheus/Grafana *(planned; Docker Compose today)*.

## Architecture

```mermaid
flowchart LR
    gdelt["GDELT<br/>RSS + API"] --> ing["Ingestors"]
    ing --> kafka[("Kafka<br/>+ Schema Registry")]
    app["Next.js + FastAPI"] <--> kafka
    kafka --> flink["Flink"]
    flink --> lake[("MinIO + Iceberg<br/>bronze / silver / gold")]
    lake --> spark["Spark batch"]
    airflow["Airflow DAGs"] -.->|schedules| spark
    kafka --> agent["LangGraph agent<br/>RAG on Qdrant"]
    agent --> app
    agent --> langfuse["Langfuse traces"]
    lake --> eval["Evaluation<br/>DeepEval / Ragas"]
    eval --> registry["Prompt registry<br/>human approval"]
    registry -->|promoted| agent
    lake --> mlflow["MLflow<br/>correction classifier"]

    classDef data fill:#c7d2fe,stroke:#4f46e5,color:#1b1b1b
    classDef appc fill:#fde68a,stroke:#d97706,color:#1b1b1b
    classDef llm fill:#99f6e4,stroke:#0d9488,color:#1b1b1b
    classDef ml fill:#bae6fd,stroke:#0284c7,color:#1b1b1b
    class ing,kafka,flink,lake,spark,airflow data
    class app,agent appc
    class langfuse,eval,registry llm
    class mlflow ml
```

Streaming gives freshness. Batch gives completeness and reproducibility. The
Iceberg lakehouse is where the two meet. All services share one event
envelope, and each event type is also its Kafka topic name.

## Components

| Component | Owns | Handbook | Code |
|---|---|---|---|
| **Data Platform** · data engineering & streaming | Ingestion, Redpanda/Kafka, Flink, Spark, Iceberg, Airflow, data quality | [data-platform.md](docs/data-platform.md) | [`data-platform/`](data-platform/README.md) |
| **AI Application** · agents & RAG | FastAPI, Next.js, LangGraph agent, Qdrant RAG | [ai-application.md](docs/ai-application.md) | [`ai-application/`](ai-application/README.md) |
| **LLMOps** · self-improvement | Langfuse, prompt registry, evaluation, improvement loop | [llmops.md](docs/llmops.md) · [code](llmops/) | code written, unit-tested; full run pending |
| **MLOps Platform** · ML, DevOps & infrastructure | Correction classifier + MLflow, Docker, Kubernetes, Helm, Jenkins, monitoring | [mlops-platform.md](docs/mlops-platform.md) | planned |

Components talk through contracts: Kafka event schemas, REST APIs, Iceberg
tables and Helm charts.

## Repository layout

```text
WriteOps/
├── README.md            this file
├── assets/              logo and images
├── docs/                engineering handbook + one handbook per component
├── data-platform/       ingestion, Redpanda/Kafka, Flink, Spark, Iceberg, Airflow, quality gates
├── ai-application/      FastAPI API, LangGraph agent, RAG, Next.js web app, Docker
└── llmops/              prompt registry, offline evaluation, feedback analysis, prompt improvement
```

Each component folder is self-contained, with its own README, Makefile,
`pyproject.toml`, tests and `.env.example`. Go into one folder and follow its
README:

```bash
cd data-platform    # or: cd ai-application, cd llmops
```

| Folder | Start here |
|---|---|
| `data-platform/` | [README](data-platform/README.md) · [architecture](data-platform/docs/architecture.md) · [event contracts](data-platform/docs/event-contracts.md) · [Airflow](data-platform/airflow/README.md) |
| `ai-application/` | [README](ai-application/README.md) · [steps](ai-application/STEPS.md) |
| `llmops/` | [README](llmops/README.md) · [runbook](llmops/RUNBOOK.md) · [progress](llmops/PROGRESS.md) |

The built parts talk through Kafka events that share one Avro envelope
(schemas in `data-platform/schemas/avro/`):

```mermaid
flowchart LR
    DP["Data Platform<br/>ingestion + lakehouse"] -->|"news.article.ingested<br/>Kafka, Avro"| APP["AI Application<br/>newsroom app + agent"]
    APP -->|"article events:<br/>created, published, feedback"| DP
    APP -->|"feedback.received"| LLM["LLMOps<br/>registry + evaluation"]
    LLM -->|"prompt labels<br/>(60 s cache)"| APP
    LLM -->|"prompt.* events"| DP
```

Never commit a `.env` file: each folder has a `.env.example` template.

## Documentation

- [Engineering handbook](docs/handbook.md): global architecture, event
  catalogue, naming conventions, ownership, stack, resource budget and roadmap.
- One handbook per component, linked in the table above.

## Status

WriteOps is an academic project. The data platform and the AI application have
working code in this repository (`data-platform/` and `ai-application/`).
LLMOps (`llmops/`) has its code written and its unit tests passing, but it has not run
against the real stacks yet; [llmops/RUNBOOK.md](llmops/RUNBOOK.md) lists the steps for the
first full run. The MLOps platform is still in design: its handbook describes `[PLANNED]`
components, and code blocks there are reference implementations.

The first end-to-end demo is planned for late January 2027.

<p align="center">
  <img src="assets/writeops-logo.svg" alt="WriteOps logo: a fountain pen nib leaving a red editor's mark, inside a feedback loop that joins four team nodes" width="168">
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
  <img src="https://img.shields.io/badge/Kubernetes-Helm-326CE5?logo=kubernetes&logoColor=white" alt="Kubernetes and Helm">
</p>

<p align="center">
  <a href="#what-it-does">What it does</a>
  ·
  <a href="#architecture">Architecture</a>
  ·
  <a href="#the-four-teams">Teams</a>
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

1. **Ingest** news from GDELT (RSS and API, polled) and press releases from the app.
2. **Stream** every event through Kafka and Flink into an Iceberg lakehouse.
3. **Write** drafts with a LangGraph agent that uses RAG over Qdrant.
4. **Review** drafts in a Next.js workspace, with the draft streamed over SSE.
5. **Learn** from corrections: trace with Langfuse, evaluate with DeepEval and Ragas, propose prompt candidates.
6. **Run** everything on Kubernetes, with Jenkins, MLflow and Prometheus/Grafana.

## Architecture

```mermaid
flowchart LR
    gdelt["GDELT<br/>RSS + API"] --> ing["Ingestors"]
    ing --> kafka[("Kafka<br/>+ Schema Registry")]
    app["Next.js + FastAPI"] <--> kafka
    kafka --> flink["Flink"]
    flink --> lake[("MinIO + Iceberg<br/>bronze / silver / gold")]
    lake --> spark["Spark batch"]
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
    class ing,kafka,flink,lake,spark data
    class app,agent appc
    class langfuse,eval,registry llm
    class mlflow ml
```

Streaming gives freshness. Batch gives completeness and reproducibility. The
Iceberg lakehouse is where the two meet. All services share one event
envelope, and each event type is also its Kafka topic name.

## The four teams

| Team | Owns | Handbook |
|---|---|---|
| 1 · Data Engineering & Streaming | Ingestion, Kafka, Flink, Spark, Iceberg, Airflow | [TEAM_1](docs/TEAM_1_DATA_ENGINEERING_README.md) |
| 2 · AI Application & Agents | FastAPI, Next.js, LangGraph agent, Qdrant RAG | [TEAM_2](docs/TEAM_2_AI_APPLICATION_README.md) |
| 3 · LLMOps & Self-Improvement | Langfuse, prompt registry, evaluation, improvement loop | [TEAM_3](docs/TEAM_3_LLMOPS_README.md) |
| 4 · MLOps, DevOps & Platform | Classifier + MLflow, Docker, Kubernetes, Helm, Jenkins, monitoring | [TEAM_4](docs/TEAM_4_MLOPS_DEVOPS_README.md) |

Teams talk through contracts: Kafka event schemas, REST APIs, Iceberg tables
and Helm charts.

## Repository layout

```text
WriteOps/
├── README.md                 this file
├── assets/                   logo and images
├── docs/                     engineering handbook + one handbook per team
├── team1-data-pipeline/      Team 1: ingestion, Redpanda/Kafka, Flink, Spark, Iceberg, quality gates
└── team2-writeops-app/       Team 2: FastAPI API, LangGraph agent, RAG, Next.js web app, Docker
```

Each team folder is self-contained, with its own README, Makefile,
`pyproject.toml`, tests and `.env.example`. Go into one folder and follow its
README:

```bash
cd team1-data-pipeline    # or: cd team2-writeops-app
```

| Folder | Start here |
|---|---|
| `team1-data-pipeline/` | [README](team1-data-pipeline/README.md) · [architecture](team1-data-pipeline/docs/architecture.md) · [event contracts](team1-data-pipeline/docs/event-contracts.md) |
| `team2-writeops-app/` | [README](team2-writeops-app/README.md) · [steps](team2-writeops-app/STEPS.md) |

The two built parts talk through Kafka events that share one Avro envelope
(schemas in `team1-data-pipeline/schemas/avro/`):

```mermaid
flowchart LR
    T1["Team 1<br/>data pipeline"] -->|"news.article.ingested<br/>Kafka, Avro"| T2["Team 2<br/>WriteOps app"]
    T2 -->|"article events:<br/>created, published, feedback"| T1
```

Never commit a `.env` file: each folder has a `.env.example` template.

## Documentation

- [Engineering handbook](docs/README_writeops.md): global architecture, event
  catalogue, naming conventions, ownership, stack, resource budget and roadmap.
- The four team handbooks linked above, one per team.

## Status

WriteOps is an academic project. Teams 1 and 2 have working code in this
repository (`team1-data-pipeline/` and `team2-writeops-app/`). Teams 3 and 4
are still in design: their handbooks describe `[PLANNED]` components, and code
blocks there are reference implementations.

The first end-to-end demo is planned for late January 2027.

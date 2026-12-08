# WriteOps

An AI writing assistant for a newsroom, built by several teams. Each team has its own folder,
with its own README, Makefile and tests.

| Folder | Team | What it does |
|---|---|---|
| [team1-data-pipeline/](team1-data-pipeline/README.md) | Team 1: data | Ingests news and press releases into Redpanda, MinIO + Iceberg (bronze, silver, gold), and builds the datasets. |
| [team2-writeops-app/](team2-writeops-app/README.md) | Team 2: AI app | The newsroom app: API, AI agent (LangGraph), RAG on news, live stream, web app, Langfuse traces, Docker images for Kubernetes. |

## How the two parts connect

```mermaid
flowchart LR
    T1[Team 1<br/>data pipeline] -->|news.article.ingested<br/>Kafka, Avro| T2[Team 2<br/>WriteOps app]
    T2 -->|article events:<br/>created, published, feedback| T1
```

Both teams use the same event format (Avro envelope, schemas in `team1-data-pipeline/schemas/avro/`).

## Start

Go into one folder and follow its README:

```bash
cd team1-data-pipeline    # or: cd team2-writeops-app
```

Never commit a `.env` file: each folder has a `.env.example` template.

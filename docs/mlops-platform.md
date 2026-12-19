# MLOps, DevOps & Platform Engineering Handbook

> Part of the [WriteOps Engineering Handbook](handbook.md). Other parts: [Data Platform](data-platform.md) · [AI Application](ai-application.md) · [LLMOps](llmops.md)

**Status:** no Dockerfile, manifest, Helm chart, Jenkinsfile or model exists yet. Everything is `[PLANNED]`. No model metrics are reported because no model has been trained.

---

## Table of contents

1. [Introduction and mission](#1-introduction-and-mission)
2. [How MLOps Platform contributes](#2-how-team-4-contributes)
3. [Global architecture context](#3-global-architecture-context)
4. [Component architecture](#4-component-architecture)
5. [Responsibility boundaries](#5-responsibility-boundaries)
6. [Technology stack](#6-technology-stack)
7. [Prerequisites](#7-prerequisites)
8. [The ML lifecycle and the correction classifier](#8-the-ml-lifecycle-and-the-correction-classifier)
9. [Data and model versioning](#9-data-and-model-versioning)
10. [MLflow tracking and registry](#10-mlflow-tracking-and-registry)
11. [Model serving](#11-model-serving)
12. [Drift monitoring with Evidently](#12-drift-monitoring-with-evidently)
13. [Containers and Docker](#13-containers-and-docker)
14. [Kubernetes](#14-kubernetes)
15. [Helm](#15-helm)
16. [CI/CD with Jenkins](#16-cicd-with-jenkins)
17. [Observability](#17-observability)
18. [Reliability: backup, recovery, rollback](#18-reliability-backup-recovery-rollback)
19. [Resource planning](#19-resource-planning)
20. [Directory structure](#20-directory-structure)
21. [Installation](#21-installation)
22. [Implementation roadmap](#22-implementation-roadmap)
23. [Testing strategy](#23-testing-strategy)
24. [Integration contracts](#24-integration-contracts)
25. [Security](#25-security)
26. [Troubleshooting](#26-troubleshooting)
27. [Common mistakes](#27-common-mistakes)
28. [Definition of Done and acceptance criteria](#28-definition-of-done-and-acceptance-criteria)
29. [Final demonstration scenario](#29-final-demonstration-scenario)
30. [Further learning](#30-further-learning)
31. [Glossary](#31-glossary)
32. [Interview and defense questions](#32-interview-and-defense-questions)

---

## 1. Introduction and mission

**Mission:** build the traditional ML lifecycle (the correction classifier) and the production-oriented infrastructure that runs all of WriteOps.

MLOps Platform has two hats:

1. **MLOps:** train, version, register, serve and monitor a classical ML model that classifies journalist corrections.
2. **Platform:** give every team containers, a Kubernetes cluster, Helm charts, CI/CD and monitoring.

The platform is the foundation: if it is fragile, every team's work looks broken in the demo.

---

## 2. How MLOps Platform contributes

```mermaid
flowchart LR
    subgraph IN[Inputs]
        A[gold.correction_training_set - Data Platform]
        B[Source code of all teams]
        C[Prompt eval CLI - LLMOps]
    end
    subgraph T4[MLOps Platform]
        TR[Training pipeline]
        MLF[MLflow]
        SRV[Classifier API]
        EVI[Evidently]
        JEN[Jenkins]
        K8S[Kubernetes + Helm]
        OBS[Prometheus / Grafana / OTel]
    end
    subgraph OUT[Outputs]
        D[/v1/classify for AI Application and 3/]
        E[model.version.promoted]
        F[Deployed services]
        G[Dashboards + alerts]
    end
    A --> TR --> MLF --> SRV --> D
    MLF --> E
    B --> JEN --> K8S --> F
    C --> JEN
    EVI --> G
    OBS --> G
```

---

## 3. Global architecture context

```mermaid
flowchart TB
    subgraph CLUSTER[Kubernetes cluster - MLOps Platform]
        subgraph NSD[writeops-data]
            T1S[Data Platform: Redpanda, Flink, MinIO, Iceberg REST]
        end
        subgraph NSA[writeops-app]
            T2S[AI Application: api, agent-worker, web, Qdrant, Redis, Postgres]
        end
        subgraph NSL[writeops-llmops]
            T3S[LLMOps: Langfuse, registry, eval jobs]
        end
        subgraph NSM[writeops-mlops]
            T4S[MLflow, correction-classifier, Evidently jobs]
        end
        subgraph NSO[writeops-observability]
            OBS[Prometheus, Grafana, Alertmanager, OTel Collector]
        end
    end
    JEN[Jenkins] -->|helm upgrade| CLUSTER
    REG[(Container registry)] --> CLUSTER
    JEN --> REG
    OBS -.->|scrape| NSD
    OBS -.-> NSA
    OBS -.-> NSL
    OBS -.-> NSM
```

The single PostgreSQL server runs in `writeops-app` and hosts the databases `writeops_app`, `langfuse`, `mlflow`, `iceberg_catalog`, `airflow`. MLOps Platform operates it; each team owns its database schema.

---

## 4. Component architecture

```mermaid
flowchart LR
    subgraph ML[MLOps]
        DS[(Iceberg gold table)] --> PREP[prepare.py<br/>snapshot pinned]
        PREP --> DVC[DVC tracked dataset<br/>remote s3://writeops-dvc]
        DVC --> TRAIN[train.py]
        TRAIN --> MLFT[MLflow tracking]
        MLFT --> REGM[MLflow registry<br/>alias champion / challenger]
        REGM --> SERVE[classifier FastAPI]
        SERVE --> LOGS[(prediction logs)]
        LOGS --> EV[Evidently drift job]
    end
    subgraph PLAT[Platform]
        GIT[Git] --> J[Jenkins]
        J --> IMG[Docker build + scan]
        IMG --> REG[(Registry)]
        J --> HELM[Helm upgrade]
        HELM --> K[Kubernetes]
        K --> PROM[Prometheus]
        PROM --> GRAF[Grafana]
        PROM --> AM[Alertmanager]
    end
```

---

## 5. Responsibility boundaries

| MLOps Platform owns | MLOps Platform does NOT own |
|---|---|
| Correction classifier (features, training, serving) | Correction taxonomy definition (LLMOps, shared) |
| MLflow, DVC remote, Evidently | Building the training table (Data Platform) |
| Base images, Kubernetes cluster, namespaces, Helm umbrella chart | Application code (Teams 1–3) |
| Jenkins and pipeline templates | Prompt evaluation logic (LLMOps provides the CLI, MLOps Platform runs it) |
| Prometheus, Grafana, Alertmanager, OTel Collector | Langfuse (LLMOps) |
| PostgreSQL / MinIO operation, backups | Database schemas (each team) |

---

## 6. Technology stack

| Technology | Why | Mandatory | Postpone? |
|---|---|---|---|
| scikit-learn | TF-IDF + Logistic Regression baseline | Yes | No |
| LightGBM | Gradient boosting on engineered features | Yes | After baseline |
| MLflow | Tracking + registry + model packaging | Yes | No |
| DVC | Dataset versioning with Git | Yes | After first dataset |
| Evidently | Data/prediction drift reports | Recommended | Yes |
| Docker | Packaging | Yes | No |
| Kubernetes (k3d recommended) | Orchestration | Yes | Compose first |
| Helm | Templated deployments | Yes | After raw manifests |
| Jenkins | CI/CD (required by project) | Yes | No |
| Prometheus / Grafana / Alertmanager | Metrics, dashboards, alerts | Yes | No |
| OpenTelemetry | Traces/metrics standard | Recommended | Yes |

**Iceberg snapshots vs DVC — overlap?** Iceberg snapshots version the table inside the lakehouse. DVC versions the exported training files together with the Git commit of the training code. We use both: the DVC metadata stores the Iceberg snapshot ID it was exported from.

---

## 7. Prerequisites

1. Linux, networking (ports, DNS), shell scripting.
2. Python ML: pandas, scikit-learn, train/val/test, metrics.
3. Docker basics.
4. YAML.
5. Git branching.

---

## 8. The ML lifecycle and the correction classifier

### 8.1 The task

Given a correction (`before` text, `after` text), predict its label: `factual_error, missing_info, style, grammar, structure, tone, other`. The taxonomy is shared with [LLMOps](llmops.md#124-correction-taxonomy-shared-with-team-2-and-team-4).

Why classical ML here? It is cheap, fast (<10 ms), explainable, and runs on CPU — ideal for tagging every correction. LLMs are used only for hard cases (LLMOps).

### 8.2 Lifecycle

```mermaid
flowchart LR
    A[Problem framing] --> B[Data collection<br/>gold table]
    B --> C[Feature engineering]
    C --> D[Training + validation]
    D --> E[Evaluation on test]
    E --> F[Register challenger]
    F --> G{Beats champion?<br/>gates}
    G -->|yes + approval| H[Promote champion<br/>model.version.promoted]
    G -->|no| X[Archive]
    H --> I[Serve]
    I --> J[Monitor: drift,<br/>live accuracy from<br/>journalist-confirmed tags]
    J -->|drift or decay| B
```

### 8.3 Features

| Feature | Source | Example |
|---|---|---|
| TF-IDF of `before`, `after` (word 1–2 grams) | text | baseline |
| TF-IDF of the **diff tokens** (added / removed words) | difflib | "five" removed, "four" added |
| Numeric changes count | regex | numbers changed = 1 |
| Named-entity changes | spaCy | person name changed |
| Length ratio, edit ratio | text | 0.92 |
| Punctuation-only change flag | text | grammar signal |

### 8.4 Training code

```python
# ml/train.py  [PLANNED]
import mlflow, mlflow.sklearn, pandas as pd, json
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, classification_report

mlflow.set_tracking_uri("http://mlflow.writeops-mlops:5000")
mlflow.set_experiment("correction-classifier")

meta = json.load(open("data/dataset_meta.json"))   # written by prepare.py
df = pd.read_parquet("data/corrections.parquet")    # DVC-tracked
train, val, test = (df[df.split == s] for s in ("train", "val", "test"))

features = ColumnTransformer([
    ("diff", TfidfVectorizer(ngram_range=(1, 2), min_df=2), "diff_tokens"),
    ("after", TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=20000), "after"),
])
pipe = Pipeline([("features", features),
                 ("clf", LogisticRegression(max_iter=2000, class_weight="balanced", C=2.0))])

with mlflow.start_run(run_name="tfidf-logreg") as run:
    mlflow.log_params({"model": "logreg", "C": 2.0,
                       "iceberg_snapshot_id": meta["snapshot_id"], "dvc_rev": meta["dvc_rev"]})
    pipe.fit(train, train.label)
    for name, part in (("val", val), ("test", test)):
        pred = pipe.predict(part)
        mlflow.log_metric(f"{name}_macro_f1", f1_score(part.label, pred, average="macro"))
    mlflow.log_text(classification_report(test.label, pipe.predict(test)), "report.txt")
    mlflow.sklearn.log_model(pipe, "model", registered_model_name="correction-classifier",
                             input_example=test.head(2))
```

Primary metric: **macro-F1** (classes are imbalanced; accuracy would hide poor minority-class performance). Also log per-class recall, especially `factual_error`.

### 8.5 Baseline vs LightGBM

```mermaid
flowchart LR
    B[Baseline: TF-IDF + LogReg] -->|macro-F1 on val| CMP{Compare}
    L[LightGBM on TF-IDF SVD +<br/>engineered features] -->|macro-F1 on val| CMP
    CMP -->|significant gain<br/>+ latency OK| CH[challenger]
    CMP -->|no gain| KEEP[keep simpler model]
```

Always start with the baseline. A complex model must justify its complexity.

---

## 9. Data and model versioning

```mermaid
sequenceDiagram
    participant AF as Airflow - Data Platform
    participant ICE as Iceberg gold table
    participant PREP as prepare.py
    participant DVC as DVC + Git
    participant TR as train.py
    participant MLF as MLflow
    AF->>ICE: nightly build -> snapshot 4920394859203
    PREP->>ICE: read VERSION AS OF snapshot
    PREP->>PREP: write corrections.parquet + dataset_meta.json
    PREP->>DVC: dvc add, dvc push (s3://writeops-dvc), git commit .dvc
    TR->>DVC: dvc pull at git rev
    TR->>MLF: log params snapshot_id, dvc_rev, git_sha
```

```yaml
# ml/dvc.yaml  [PLANNED]
stages:
  prepare:
    cmd: python prepare.py --snapshot ${snapshot_id}
    params: [snapshot_id]
    outs: [data/corrections.parquet, data/dataset_meta.json]
  train:
    cmd: python train.py
    deps: [data/corrections.parquet, train.py]
    metrics: [metrics.json: {cache: false}]
```

Reproduce any model: checkout the Git SHA logged in MLflow → `dvc pull` → `dvc repro`.

---

## 10. MLflow tracking and registry

### 10.1 Architecture

```mermaid
flowchart LR
    C[Training job] -->|REST| S[MLflow server]
    S -->|runs, params, metrics| PG[(Postgres db mlflow)]
    S -->|artefacts: model files| M[(MinIO s3://writeops-mlflow)]
    SV[Classifier API] -->|load models:/correction-classifier@champion| S
```

### 10.2 Model states with aliases

```mermaid
stateDiagram-v2
    [*] --> Registered: log_model creates version N
    Registered --> Challenger: alias challenger (passes offline gates)
    Challenger --> Shadow: served in shadow mode, predictions logged only
    Shadow --> Champion: approval + shadow agreement OK
    Shadow --> Archived: worse than champion
    Champion --> Archived: replaced
    Champion --> Champion: rollback = move alias back to previous version
```

Promotion gates:

| Gate | Rule |
|---|---|
| Macro-F1 | ≥ champion + 0.02 on the same test snapshot (bootstrap CI excludes 0) |
| `factual_error` recall | not lower than champion |
| Latency p95 | < 30 ms on CPU |
| Size | < 200 MB |
| Approval | MLOps Platform reviewer + LLMOps acknowledgement |

```python
from mlflow import MlflowClient
c = MlflowClient()
c.set_registered_model_alias("correction-classifier", "champion", version=7)
```

After promotion the pipeline emits `model.version.promoted` (`payload: {model_name, version, alias, previous_version, metrics_uri}`).

---

## 11. Model serving

```python
# ml/serve/app.py  [PLANNED]
import mlflow.pyfunc, os, time
from fastapi import FastAPI
from pydantic import BaseModel
from prometheus_client import Histogram, Counter, make_asgi_app

MODEL_URI = os.getenv("MODEL_URI", "models:/correction-classifier@champion")
model = mlflow.pyfunc.load_model(MODEL_URI)
VERSION = model.metadata.run_id

app = FastAPI()
app.mount("/metrics", make_asgi_app())
LAT = Histogram("classifier_latency_seconds", "inference latency")
PRED = Counter("classifier_predictions_total", "predictions", ["label"])

class CorrectionIn(BaseModel):
    before: str
    after: str

class Prediction(BaseModel):
    label: str
    confidence: float
    model_version: str

@app.post("/v1/classify", response_model=list[Prediction])
def classify(items: list[CorrectionIn]):
    t = time.perf_counter()
    df = to_features([i.model_dump() for i in items])
    probs = model.unwrap_python_model().predict_proba(df) if hasattr(model, "unwrap_python_model") else model.predict(df)
    out = [Prediction(label=l, confidence=float(p), model_version=VERSION) for l, p in top1(probs)]
    LAT.observe(time.perf_counter() - t)
    for o in out:
        PRED.labels(o.label).inc()
    log_prediction(items, out)      # async append to prediction log for Evidently
    return out

@app.get("/healthz")
def healthz(): return {"status": "ok"}

@app.get("/readyz")
def readyz(): return {"model_version": VERSION}
```

Contract for AI Application/LLMOps: `POST /v1/classify` with a list of `{before, after}`; response list of `{label, confidence, model_version}`. Callers must handle timeout (500 ms) and fall back to "no auto-tag".

---

## 12. Drift monitoring with Evidently

| Drift type | Meaning | Detection |
|---|---|---|
| Data drift | Input distribution changes (new topics, longer texts) | Evidently `DataDriftPreset` on features |
| Prediction drift | Label distribution of predictions changes | Compare predicted label shares |
| Concept drift | Relation input→label changes | Live accuracy vs journalist-confirmed labels |

```python
# ml/monitor/drift_job.py  [PLANNED]
from evidently import Report
from evidently.presets import DataDriftPreset
ref = load_reference()          # test split of champion training snapshot
cur = load_predictions(days=7)
report = Report([DataDriftPreset()]).run(reference_data=ref, current_data=cur)
report.save_html("/reports/drift.html")
push_gauge("classifier_drift_share", extract_drift_share(report))
```

Alert when drift share > 0.3 for 2 consecutive runs, or live macro-F1 (on confirmed tags, ≥ 100 samples) drops by 0.05. Retraining is triggered **manually** after review — drift is a reason to investigate, not an automatic retrain trigger.

---

## 13. Containers and Docker

### 13.1 What a container really is

A container is a normal Linux process isolated by kernel features:

```mermaid
flowchart TB
    P[Container process] --> NS[Namespaces: pid, net, mnt,<br/>uts, ipc, user - what it can SEE]
    P --> CG[cgroups v2: cpu, memory,<br/>io limits - what it can USE]
    P --> FS[Union filesystem overlayfs:<br/>read-only image layers + writable layer]
    P --> SEC[seccomp, capabilities - what it can DO]
    IMG[Image = stack of layers + config] --> FS
```

It is **not** a VM: it shares the host kernel. That is why it starts in milliseconds.

### 13.2 Multi-stage Dockerfile

```dockerfile
# app/api/Dockerfile  [PLANNED] - template provided by MLOps Platform
FROM python:3.11-slim AS builder
WORKDIR /build
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-dev > requirements.txt && \
    pip wheel --no-cache-dir -r requirements.txt -w /wheels

FROM python:3.11-slim AS runtime
RUN useradd --uid 10001 --create-home app
WORKDIR /app
COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir /wheels/* && rm -rf /wheels
COPY --chown=app:app app/ ./app/
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/healthz')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

- Builder stage has compilers; runtime stage does not → smaller and safer image.
- Copy dependency files **before** source code so the dependency layer is cached.
- Run as non-root.

### 13.3 Docker Compose (first environment)

```yaml
# deploy/compose/docker-compose.yml  [PLANNED] (excerpt)
services:
  postgres:
    image: postgres:16
    environment: {POSTGRES_PASSWORD_FILE: /run/secrets/pg_password}
    volumes: [pg-data:/var/lib/postgresql/data, ./init-dbs.sql:/docker-entrypoint-initdb.d/init.sql]
    healthcheck: {test: ["CMD-SHELL", "pg_isready -U postgres"], interval: 10s}
    secrets: [pg_password]
  mlflow:
    image: ghcr.io/mlflow/mlflow:v2.17.2
    command: mlflow server --backend-store-uri postgresql://mlflow@postgres/mlflow
             --artifacts-destination s3://writeops-mlflow --host 0.0.0.0
    depends_on: {postgres: {condition: service_healthy}}
volumes: {pg-data: {}}
secrets: {pg_password: {file: ./secrets/pg_password.txt}}
```

Compose networking: services reach each other by service name via an internal DNS on a user-defined bridge network.

---

## 14. Kubernetes

### 14.1 Architecture

```mermaid
flowchart TB
    subgraph CP[Control plane]
        API[kube-apiserver]
        ETCD[(etcd)]
        SCH[scheduler]
        CM[controller-manager]
    end
    subgraph N1[Worker node]
        KL[kubelet]
        KP[kube-proxy]
        CR[containerd]
        P1[Pod]
        P2[Pod]
    end
    U[kubectl / helm / Jenkins] --> API
    API <--> ETCD
    SCH --> API
    CM --> API
    KL --> API
    KL --> CR --> P1
    CR --> P2
```

**Reconciliation loop:** you declare desired state (e.g. 2 replicas). Controllers continuously compare desired vs actual and act. If a pod dies, the ReplicaSet controller creates a new one.

### 14.2 What happens on `kubectl apply` of a Deployment

```mermaid
sequenceDiagram
    participant U as Jenkins / kubectl
    participant A as kube-apiserver
    participant E as etcd
    participant D as Deployment controller
    participant R as ReplicaSet controller
    participant S as Scheduler
    participant K as kubelet
    U->>A: apply Deployment
    A->>E: store
    D->>A: watch: create ReplicaSet
    R->>A: create Pods (Pending)
    S->>A: bind Pod to node (resources fit)
    K->>A: watch: pod assigned to me
    K->>K: pull image, start container (containerd)
    K->>K: run startup/readiness probes
    K->>A: Pod Ready -> added to Service endpoints
```

### 14.3 Core objects for WriteOps

```yaml
# Deployment + Service for the classifier  [PLANNED]
apiVersion: apps/v1
kind: Deployment
metadata: {name: correction-classifier, namespace: writeops-mlops}
spec:
  replicas: 1
  selector: {matchLabels: {app: correction-classifier}}
  strategy: {type: RollingUpdate, rollingUpdate: {maxUnavailable: 0, maxSurge: 1}}
  template:
    metadata:
      labels: {app: correction-classifier}
      annotations: {prometheus.io/scrape: "true", prometheus.io/port: "8080"}
    spec:
      securityContext: {runAsNonRoot: true}
      containers:
        - name: api
          image: registry.local/writeops/correction-classifier:1.4.0
          ports: [{containerPort: 8080}]
          envFrom: [{configMapRef: {name: classifier-config}}, {secretRef: {name: classifier-secrets}}]
          resources:
            requests: {cpu: 100m, memory: 256Mi}
            limits: {memory: 512Mi}
          startupProbe: {httpGet: {path: /healthz, port: 8080}, failureThreshold: 30, periodSeconds: 2}
          readinessProbe: {httpGet: {path: /readyz, port: 8080}, periodSeconds: 5}
          livenessProbe: {httpGet: {path: /healthz, port: 8080}, periodSeconds: 10}
---
apiVersion: v1
kind: Service
metadata: {name: correction-classifier, namespace: writeops-mlops}
spec:
  selector: {app: correction-classifier}
  ports: [{port: 8080, targetPort: 8080}]
```

| Object | Purpose in WriteOps |
|---|---|
| Pod | One running instance (e.g. agent-worker) |
| Deployment | Stateless services: api, web, classifier, registry |
| StatefulSet | Stateful: PostgreSQL, Redpanda, Qdrant, MinIO (stable names + volumes) |
| Service | Stable DNS name + load balancing to ready pods |
| ConfigMap | Non-secret config (URLs, flags) |
| Secret | Credentials (base64, not encrypted by default — enable etcd encryption) |
| PVC / PV | Persistent disks for stateful services |
| Ingress | HTTP routing: `writeops.local` → web, `/api` → api, `grafana.writeops.local` |
| HPA | Scale api/agent-worker on CPU or custom metric |
| Job / CronJob | Training, evaluation, drift reports, backups |

### 14.4 Probes

| Probe | Question | On failure |
|---|---|---|
| startup | Has the app finished starting? (model loading) | Keep waiting, then restart |
| readiness | Can it receive traffic now? | Remove from Service endpoints |
| liveness | Is it stuck? | Restart container |

Liveness must not check dependencies (DB down → all pods restart → outage gets worse).

### 14.5 Requests, limits, HPA

- **Request:** what the scheduler reserves. **Limit:** the ceiling. Exceeding memory limit → OOMKilled. Exceeding CPU limit → throttled.
- We set memory limits but often no CPU limit to avoid throttling latency-sensitive apps.

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata: {name: writeops-api, namespace: writeops-app}
spec:
  scaleTargetRef: {apiVersion: apps/v1, kind: Deployment, name: writeops-api}
  minReplicas: 1
  maxReplicas: 3
  metrics: [{type: Resource, resource: {name: cpu, target: {type: Utilization, averageUtilization: 70}}}]
```

For agent-workers, CPU is a poor signal (they wait on LLM I/O); Kafka consumer lag via KEDA is better — `[OPTIONAL]`.

---

## 15. Helm

Helm packages Kubernetes YAML as **charts** with templates and values per environment.

```text
deploy/helm/
├── writeops/                    # umbrella chart
│   ├── Chart.yaml               # dependencies: api, web, agent, classifier, ...
│   ├── values-dev.yaml
│   └── values-advanced.yaml
└── charts/service/              # reusable chart for any Python service
    ├── templates/{deployment,service,hpa,servicemonitor,configmap}.yaml
    └── values.yaml
```

```yaml
# charts/service/templates/deployment.yaml (excerpt)
spec:
  replicas: {{ .Values.replicas }}
  template:
    spec:
      containers:
        - name: {{ .Chart.Name }}
          image: "{{ .Values.image.repository }}:{{ .Values.image.tag }}"
          resources: {{- toYaml .Values.resources | nindent 12 }}
```

```bash
helm upgrade --install writeops deploy/helm/writeops -n writeops-app -f values-dev.yaml --atomic --timeout 5m
helm rollback writeops 12
```

`--atomic` rolls back automatically if the release does not become healthy.

---

## 16. CI/CD with Jenkins

### 16.1 Principles

- **CI:** every push is built and tested automatically.
- **CD:** every green main build can be deployed automatically to dev; staging/prod need approval.
- **Build once, deploy many:** the same image digest moves through environments.

### 16.2 Git workflow

Trunk-based: short-lived feature branches → PR → review → merge to `main`. Tags `vX.Y.Z` create releases.

### 16.3 Pipeline

```mermaid
flowchart LR
    A[Push / PR] --> B[Checkout]
    B --> C[Lint + unit tests]
    C --> D[Build image<br/>tag = git sha]
    D --> E[Scan image - Trivy]
    E --> F[Integration tests<br/>Testcontainers]
    F --> G{branch main?}
    G -->|no| END[Report to PR]
    G -->|yes| H[Push image]
    H --> I[helm upgrade dev]
    I --> J[Smoke tests]
    J --> K[Manual approval]
    K --> L[helm upgrade staging]
```

```groovy
// Jenkinsfile  [PLANNED] - shared template
pipeline {
  agent { kubernetes { yamlFile 'ci/pod.yaml' } }
  environment { IMAGE = "registry.local/writeops/${env.SERVICE}:${env.GIT_COMMIT.take(8)}" }
  stages {
    stage('Test')  { steps { container('python') { sh 'make lint test' } } }
    stage('Build') { steps { container('kaniko') { sh "/kaniko/executor --destination=${IMAGE} --no-push" } } }
    stage('Scan')  { steps { container('trivy')  { sh "trivy image --exit-code 1 --severity CRITICAL ${IMAGE}" } } }
    stage('Push')  { when { branch 'main' } steps { container('kaniko') { sh "/kaniko/executor --destination=${IMAGE}" } } }
    stage('Deploy dev') { when { branch 'main' }
      steps { container('helm') { sh "helm upgrade --install ${SERVICE} deploy/helm/charts/service -n ${NS} --set image.tag=${GIT_COMMIT.take(8)} --atomic" } } }
    stage('Approve staging') { when { branch 'main' } steps { input 'Deploy to staging?' } }
  }
  post { failure { echo 'notify team channel' } }
}
```

### 16.4 Model and prompt release pipelines

```mermaid
flowchart TB
    subgraph MODEL[Model release]
        M1[Trigger: new gold snapshot or manual] --> M2[dvc repro]
        M2 --> M3[Register version in MLflow]
        M3 --> M4[Gates vs champion]
        M4 --> M5[Approval]
        M5 --> M6[Set alias champion]
        M6 --> M7[Rolling restart classifier]
        M7 --> M8[Emit model.version.promoted]
    end
    subgraph PROMPT[Prompt release - LLMOps logic]
        P1[PR on prompts/] --> P2[LLMOps eval CLI gates]
        P2 --> P3[Registry approval + labels]
    end
```

---

## 17. Observability

### 17.1 Four kinds of monitoring

| Kind | Question | Tools | Owner |
|---|---|---|---|
| Infrastructure monitoring | Are nodes, pods, disks healthy? | Prometheus, node-exporter, kube-state-metrics | MLOps Platform |
| Application observability | Are requests fast and correct? Where is latency? | Metrics (RED), logs, OTel traces | MLOps Platform, teams instrument |
| ML monitoring | Is the classifier still accurate? Drift? | Evidently, prediction metrics | MLOps Platform |
| LLM observability | What did the LLM see/produce? Cost? Quality? | Langfuse | LLMOps |

### 17.2 Architecture

```mermaid
flowchart LR
    APPS[Services /metrics] --> PROM[Prometheus]
    KSM[kube-state-metrics] --> PROM
    NE[node-exporter] --> PROM
    APPS -->|OTLP traces| COL[OTel Collector]
    COL --> TEMPO[(Tempo or Jaeger - OPTIONAL)]
    COL --> PROM
    PROM --> GRAF[Grafana]
    PROM -->|rules| AM[Alertmanager] --> CH[Email / chat]
    LF[Langfuse - LLMOps] -.->|link by trace id| GRAF
```

Install with `kube-prometheus-stack` Helm chart (Prometheus Operator, Grafana, Alertmanager, exporters).

### 17.3 Alert examples

```yaml
# deploy/monitoring/rules.yaml  [PLANNED]
groups:
- name: writeops
  rules:
  - alert: ApiHighErrorRate
    expr: sum(rate(http_requests_total{service="writeops-api",status=~"5.."}[5m]))
          / sum(rate(http_requests_total{service="writeops-api"}[5m])) > 0.05
    for: 10m
    labels: {severity: critical}
  - alert: KafkaConsumerLagHigh
    expr: max by (group) (kafka_consumergroup_lag) > 10000
    for: 10m
  - alert: PodOOMKilled
    expr: increase(kube_pod_container_status_restarts_total[15m]) > 3
  - alert: ClassifierDrift
    expr: classifier_drift_share > 0.3
    for: 1d
```

Dashboards: Platform overview, Data platform (Data Platform panels), Application RED, Classifier, LLM quality (LLMOps panels).

---

## 18. Reliability: backup, recovery, rollback

| Asset | Backup | Restore test |
|---|---|---|
| PostgreSQL (all DBs) | Nightly `pg_dump` CronJob → MinIO `s3://writeops-backups` (separate disk), keep 7 | Monthly restore to a scratch DB |
| MinIO lakehouse | `mc mirror` to external disk weekly | Restore one table |
| MLflow artefacts | In MinIO (covered) | Load model by version |
| Kubernetes config | Git (Helm values) | Recreate cluster from scratch |
| Secrets | Encrypted with Sealed Secrets or SOPS in Git | — |

Rollback mechanisms:

| What | How |
|---|---|
| Service release | `helm rollback` or `--atomic` |
| Model | Move MLflow alias `champion` back |
| Prompt | LLMOps registry rollback |
| Data | Iceberg `rollback_to_snapshot` (Data Platform) |

```mermaid
flowchart TD
    INC[Alert fires] --> T[Triage in Grafana]
    T --> Q{Recent change?}
    Q -->|service deploy| R1[helm rollback]
    Q -->|model| R2[MLflow alias back]
    Q -->|prompt| R3[Registry rollback]
    Q -->|no| INV[Investigate logs/traces]
    R1 --> V[Verify metrics recover]
    R2 --> V
    R3 --> V
    V --> PM[Write short post-mortem]
```

---

## 19. Resource planning

Machine: ~16 vCPU, ~32 GB RAM. Recommended local cluster: **k3d** (k3s in Docker) — lighter than full kubeadm, multi-node possible.

| Namespace | Always-on (dev) CPU req / RAM | On-demand |
|---|---|---|
| system (k3s, Traefik, CoreDNS) | 0.5 / 1 GB | — |
| writeops-data | 3.0 / 6 GB (Redpanda, Flink, MinIO, Iceberg REST) | Spark 3 / 6 GB, Airflow 1 / 2 GB |
| writeops-app | 2.0 / 4 GB (api, worker, web, Postgres, Qdrant, Redis) | — |
| writeops-llmops | 1.5 / 4 GB (Langfuse + ClickHouse + Redis) | eval jobs 1 / 2 GB |
| writeops-mlops | 0.5 / 1 GB (MLflow, classifier) | training 2 / 4 GB |
| writeops-observability | 0.75 / 1.5 GB | Tempo 0.5 / 1 GB (optional) |
| **Total always-on** | **~8.25 vCPU / ~17.5 GB** | |

Rules:

- Never run Spark, training and full evaluation at the same time.
- Prometheus retention 3 days in dev.
- Use `ResourceQuota` per namespace so one team cannot starve others.
- LLM inference is external; self-hosted LLMs are `[FUTURE IMPROVEMENT]` (needs GPU).

Advanced profile: 3-broker Kafka, Flink parallelism 4, HPA up to 3 replicas — only with on-demand jobs stopped.

---

## 20. Directory structure

```text
platform/                        # [PLANNED]
├── ml/ (prepare.py, train.py, dvc.yaml, params.yaml, serve/, monitor/)
├── docker/base/ (python.Dockerfile)
├── deploy/
│   ├── compose/
│   ├── k3d/cluster.yaml
│   ├── helm/ (writeops umbrella, charts/service)
│   ├── monitoring/ (values, rules, dashboards/*.json)
│   └── backups/ (cronjobs)
├── ci/ (Jenkinsfile templates, pod.yaml)
└── docs/runbooks/
```

---

## 21. Installation

```bash
k3d cluster create writeops --servers 1 --agents 2 \
  --k3s-arg "--disable=traefik@server:0" -p "80:80@loadbalancer"
kubectl create ns writeops-data writeops-app writeops-llmops writeops-mlops writeops-observability
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install monitoring prometheus-community/kube-prometheus-stack -n writeops-observability \
  -f deploy/monitoring/values-dev.yaml
helm upgrade --install writeops deploy/helm/writeops -f deploy/helm/writeops/values-dev.yaml
```

Jenkins can run in the cluster (Jenkins Helm chart) or on the host; in-cluster uses Kubernetes agents.

---

## 22. Implementation roadmap

```mermaid
gantt
    title MLOps Platform roadmap
    dateFormat YYYY-MM-DD
    axisFormat %d %b
    Phase 1 Linux, Docker, k8s basics    :c1, 2026-12-01, 4d
    Phase 2 Compose dev stack            :c2, after c1, 4d
    Phase 3 Jenkins first pipeline       :c3, after c2, 4d
    Phase 4 k3d, Helm, baseline model    :c4, after c3, 12d
    Phase 5 Serve classifier, deploy all :c5, after c4, 7d
    Phase 6 Tests, gates                 :c6, after c5, 5d
    Phase 7 Monitoring, backups, drift   :c7, after c6, 5d
    Phase 8 Demo                         :milestone, after c7, 1d
```

| Phase | Objective | Files | Acceptance | Common mistakes | Depends on |
|---|---|---|---|---|---|
| 1 | Foundations | — | Explain namespaces/cgroups, pods | — | — |
| 2 | Compose with Postgres, MinIO, MLflow | `deploy/compose/` | `docker compose ps` all healthy | No healthchecks | — |
| 3 | Jenkins builds + tests one service | `Jenkinsfile` | Green build on PR | Secrets in Jenkinsfile | AI Application repo |
| 4 | k3d + Helm; baseline classifier in MLflow | `deploy/helm`, `ml/` | Model v1 registered with snapshot id | No resource requests | Data Platform gold table (or synthetic seed) |
| 5 | Classifier API, all services deployed | charts | `/v1/classify` reachable from api pod | Liveness checks DB | All teams images |
| 6 | Tests, model gates | tests | Bad model blocked | Gate on accuracy only | — |
| 7 | Monitoring, alerts, backups, Evidently | monitoring | Alert fires on test fault; restore works | Untested backups | — |
| 8 | Demo | — | Rehearsed | — | All |

Before Data Platform's gold table exists, train on a small hand-labelled seed set (clearly marked synthetic/seed in MLflow tags).

---

## 23. Testing strategy

| Level | Example |
|---|---|
| Unit | Feature functions (`diff_tokens`) |
| Model tests | Minimum macro-F1 on fixed test set; invariance (changing a name only in both before/after keeps label) |
| Serving tests | Contract test of `/v1/classify` schema |
| Infra tests | `helm lint`, `helm template | kubeconform`, `hadolint` on Dockerfiles |
| Smoke tests | After deploy: `curl /readyz` for each service |
| Chaos tests | Delete a pod; verify recovery and no alert storm |

---

## 24. Integration contracts

| Contract | Consumer |
|---|---|
| `POST /v1/classify` (`correction-classifier.writeops-mlops:8080`) | AI Application API, LLMOps analyzer |
| `model.version.promoted` event (envelope as in [README §6](README.md#6-shared-event-architecture)) | Data Platform lake, AI Application |
| `gold.correction_training_set` contract | from Data Platform |
| Service Helm chart + required endpoints `/healthz`, `/readyz`, `/metrics` | All teams |
| Jenkins evaluation stage running LLMOps CLI | LLMOps |
| Namespaces, ResourceQuotas, Secrets | All teams |

```json
{
  "event_id": "5d2c1a77-0b8e-4f0a-a9e3-7c1d2e3f4a5b",
  "event_type": "model.version.promoted",
  "timestamp": "2026-11-26T12:00:00Z",
  "source": "mlops-release-pipeline",
  "article_id": null,
  "execution_id": null,
  "schema_version": "1.0",
  "payload": {"model_name": "correction-classifier", "version": 7, "alias": "champion",
              "previous_version": 6, "iceberg_snapshot_id": 4920394859203}
}
```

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

## 25. Security

- Images: minimal base, non-root, Trivy scan, pinned versions.
- Secrets: Kubernetes Secrets sealed in Git (Sealed Secrets/SOPS); external Vault is `[FUTURE IMPROVEMENT]`.
- RBAC: each team has edit rights only in its namespace; Jenkins service account limited to deploy namespaces.
- NetworkPolicies: e.g. only `writeops-app` may call the classifier; only Langfuse may reach ClickHouse.
- TLS on ingress (self-signed / cert-manager in dev).
- Never expose MinIO, Postgres, Kafka outside the cluster.

---

## 26. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Pod `Pending` | Not enough requested resources | Lower requests or stop on-demand jobs |
| `CrashLoopBackOff` | App exits at start | `kubectl logs --previous` |
| `OOMKilled` | Memory limit too low | Raise limit or reduce memory use |
| `ImagePullBackOff` | Wrong tag / registry auth | Check image name, imagePullSecret |
| Service no endpoints | Readiness failing / wrong selector | `kubectl describe endpoints` |
| MLflow artefact upload fails | Missing S3 env vars | Set `MLFLOW_S3_ENDPOINT_URL` + credentials |
| Jenkins build slow | No layer caching | Use cache repo in kaniko |

---

## 27. Common mistakes

1. Deploying to Kubernetes before Compose works.
2. Using `latest` image tags.
3. No resource requests → noisy neighbours.
4. Liveness probes that check dependencies.
5. Untested backups.
6. Training without recording data version.
7. Using accuracy on imbalanced classes.
8. Auto-retraining on drift without review.
9. Calling the platform "production-ready" because it runs on Kubernetes.

---

## 28. Definition of Done and acceptance criteria

| ID | Criterion |
|---|---|
| MLOPS-AC1 | `make up` (Compose) and `helm upgrade --install` both start the core stack healthy within the resource budget. |
| MLOPS-AC2 | A PR with a failing test is blocked by Jenkins; a merged change is deployed to dev automatically. |
| MLOPS-AC3 | Every MLflow model version has `iceberg_snapshot_id`, `dvc_rev`, `git_sha` recorded and can be reproduced. |
| MLOPS-AC4 | `/v1/classify` p95 < 30 ms for single items in dev. |
| MLOPS-AC5 | Promoting a model emits `model.version.promoted`; rollback by alias works without redeploy restart issues. |
| MLOPS-AC6 | Killing a pod triggers recovery; stopping the API triggers an alert within 10 minutes. |
| MLOPS-AC7 | PostgreSQL backup restored successfully into a scratch database. |

---

## 29. Final demonstration scenario

1. Show the cluster: namespaces, pods, resource usage in Grafana.
2. Push a code change → Jenkins builds, scans, deploys to dev.
3. Show MLflow experiments (baseline vs LightGBM) and lineage to the Iceberg snapshot.
4. Promote a challenger; show the event and the classifier serving the new version.
5. Classify a correction from AI Application's editor in real time.
6. Show the Evidently drift report.
7. Delete a pod; show self-healing. Run `helm rollback`.

---

## 30. Further learning

- *Kubernetes Up & Running* — Burns, Beda, Hightower.
- *Designing Machine Learning Systems* — Chip Huyen.
- *Site Reliability Engineering* — Google (monitoring, alerting).
- MLflow, DVC, Evidently, Helm, Jenkins documentation.
- Docker docs: multi-stage builds, best practices.
- Brendan Gregg — Linux performance (cgroups, namespaces).

---

## 31. Glossary

| Term | Meaning |
|---|---|
| Alias (MLflow) | Named pointer to a model version (champion) |
| cgroup | Kernel resource limit group |
| Champion / challenger | Current vs candidate model |
| Drift | Change in data or relationship over time |
| HPA | Horizontal Pod Autoscaler |
| Namespace (Linux) | Kernel isolation of a resource view |
| Probe | Kubernetes health check |
| Reconciliation | Controller loop converging actual to desired state |
| Shadow mode | Serving a model without using its outputs |

---

## 32. Interview and defense questions

**Q1. What is the difference between a container and a VM?**
A VM virtualises hardware and runs its own kernel. A container is a host process isolated with namespaces and limited by cgroups, sharing the host kernel. Containers start faster and use less memory but give weaker isolation.

**Q2. Explain readiness vs liveness probes.**
Readiness decides if the pod receives traffic; failing removes it from the Service. Liveness decides if the container is stuck; failing restarts it. Liveness should not depend on external services, otherwise a database outage causes a restart storm.

**Q3. How is a model reproducible in WriteOps?**
MLflow records the Git SHA, DVC revision and Iceberg snapshot ID. Checking out the commit, pulling the DVC data (or reading the snapshot) and running `dvc repro` rebuilds the same dataset and model.

**Q4. Why macro-F1?**
Correction labels are imbalanced. Macro-F1 averages F1 per class equally, so poor performance on rare but important classes (e.g. `factual_error`) is visible. Accuracy would be dominated by frequent classes.

**Q5. Infrastructure monitoring vs ML monitoring vs LLM observability?**
Infrastructure monitoring checks resources and health. Application observability checks request latency/errors and traces across services. ML monitoring checks input/prediction drift and model accuracy. LLM observability records prompts, outputs, tokens, cost and quality scores per prompt version.

**Q6. Is WriteOps production-ready because it runs on Kubernetes?**
No. Kubernetes provides scheduling and self-healing, but production also needs multi-node high availability, replicated data, external secret management, security audits, SLOs, on-call processes and legal review of data. These are documented as gaps.

**Q7. Why not retrain automatically on drift?**
Drift indicates change, not necessarily degradation. Automatic retraining on bad or unrepresentative data can make the model worse. We investigate, check live accuracy on confirmed labels, then retrain through the same gated pipeline.

**Q8. How does a rolling update avoid downtime?**
With `maxUnavailable: 0, maxSurge: 1`, Kubernetes starts a new pod, waits for readiness, then removes an old pod. Traffic only goes to ready pods, so capacity is maintained.

"""Prometheus exporter for the four Phase 4 signals plus gold row counts.

Run on the host (`make metrics`); Prometheus reaches it at host.docker.internal:9108. Every
scrape recomputes the values with a short cache. A backend failure omits that metric instead of
failing the whole scrape, so one broken dependency does not blind the dashboard.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from confluent_kafka import Consumer, ConsumerGroupTopicPartitions, TopicPartition
from confluent_kafka.admin import AdminClient

BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092")
FLINK_REST = os.environ.get("FLINK_REST_URL", "http://localhost:8082")
ICEBERG_REST = os.environ.get("ICEBERG_REST_URI", "http://localhost:8181")
PORT = int(os.environ.get("METRICS_PORT", "9108"))
FRESHNESS_TOPICS = (
    "news.article.ingested",
    "press-release.received",
    "feedback.received",
    "quality.metric.calculated",
)
CONSUMER_GROUPS = (
    "flink-bronze-news-articles",
    "flink-bronze-press-releases",
    "flink-bronze-feedback",
    "flink-bronze-quality-metrics",
)
GOLD_TABLES = ("correction_training_set", "llm_eval_set")
CACHE_SECONDS = 10.0


def age_seconds(now: float, last_event_ms: int | None) -> float:
    if not last_event_ms:
        return float("inf")
    return max(0.0, now - last_event_ms / 1000.0)


def lag_total(committed: dict[str, int], high: dict[str, int]) -> int:
    total = 0
    for key, offset in committed.items():
        total += max(0, high.get(key, 0) - offset)
    return total


def snapshot_total_records(metadata: dict) -> int | None:
    """Read total-records from the current Iceberg snapshot summary."""
    current = metadata.get("current-snapshot-id")
    for snapshot in metadata.get("snapshots") or []:
        if snapshot.get("snapshot-id") == current:
            value = (snapshot.get("summary") or {}).get("total-records")
            return int(value) if value is not None else None
    return None


def render(metrics: dict[str, float], labels: dict[str, dict[str, str]] | None = None) -> str:
    labels = labels or {}
    lines: list[str] = []
    for name in sorted(metrics):
        line_labels = labels.get(name, {})
        if line_labels:
            body = ",".join(f'{key}="{value}"' for key, value in sorted(line_labels.items()))
            lines.append(f"{name}{{{body}}} {metrics[name]}")
        else:
            lines.append(f"{name} {metrics[name]}")
    return "\n".join(lines) + "\n"


def _fetch_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310 - fixed local URLs
        return json.loads(response.read().decode("utf-8"))


def _topic_names() -> list[str]:
    consumer = Consumer(
        {
            "bootstrap.servers": BOOTSTRAP,
            "group.id": "team1-metrics-topics",
            "enable.auto.commit": False,
        }
    )
    try:
        metadata = consumer.list_topics(timeout=5)
        return list(metadata.topics)
    finally:
        consumer.close()


def _watermarks(topic: str) -> dict[int, tuple[int, int]]:
    consumer = Consumer(
        {
            "bootstrap.servers": BOOTSTRAP,
            "group.id": "team1-metrics-watermarks",
            "enable.auto.commit": False,
        }
    )
    try:
        partitions = consumer.list_topics(topic, timeout=5).topics[topic].partitions
        return {
            partition: consumer.get_watermark_offsets(
                TopicPartition(topic, partition), timeout=5, cached=False
            )
            for partition in partitions
        }
    finally:
        consumer.close()


def _last_event_ms(topic: str) -> int | None:
    consumer = Consumer(
        {
            "bootstrap.servers": BOOTSTRAP,
            "group.id": "team1-metrics-freshness",
            "enable.auto.commit": False,
        }
    )
    newest: int | None = None
    try:
        partitions = consumer.list_topics(topic, timeout=5).topics[topic].partitions
        for partition in partitions:
            _low, high = consumer.get_watermark_offsets(
                TopicPartition(topic, partition), timeout=5, cached=False
            )
            if high <= 0:
                continue
            consumer.assign([TopicPartition(topic, partition, high - 1)])
            message = consumer.poll(1.0)
            if message is None or message.error():
                continue
            timestamp_type, timestamp = message.timestamp()
            if timestamp_type != 0 and timestamp > (newest or 0):
                newest = timestamp
    finally:
        consumer.close()
    return newest


def _lag() -> dict[str, int]:
    admin = AdminClient({"bootstrap.servers": BOOTSTRAP})
    result: dict[str, int] = {}
    for group in CONSUMER_GROUPS:
        try:
            request = [ConsumerGroupTopicPartitions(group)]
            offsets = admin.list_consumer_group_offsets(request, request_timeout=5)[group].result(
                timeout=5
            )
        except Exception:  # noqa: BLE001 - a missing group has no lag
            continue
        committed: dict[str, int] = {}
        topics = {tp.topic for tp in offsets.topic_partitions}
        high: dict[str, int] = {}
        for tp in offsets.topic_partitions:
            committed[f"{tp.topic}:{tp.partition}"] = tp.offset
        for topic in topics:
            for partition, (_low, end) in _watermarks(topic).items():
                high[f"{topic}:{partition}"] = end
        result[group] = lag_total(committed, high)
    return result


def _checkpoint() -> tuple[float | None, int | None]:
    jobs = _fetch_json(f"{FLINK_REST}/jobs/overview").get("jobs") or []
    running = [job for job in jobs if job.get("state") == "RUNNING"]
    if not running:
        return None, None
    detail = _fetch_json(f"{FLINK_REST}/jobs/{running[0]['jid']}/checkpoints")
    latest = (detail.get("latest") or {}).get("completed")
    if not latest:
        return None, detail.get("counts", {}).get("completed")
    duration = latest.get("end_to_end_duration")
    completed = detail.get("counts", {}).get("completed")
    return (duration / 1000.0 if duration is not None else None), completed


def _gold_rows() -> dict[str, int]:
    rows: dict[str, int] = {}
    for table in GOLD_TABLES:
        url = f"{ICEBERG_REST}/v1/namespaces/gold/tables/{urllib.parse.quote(table)}"
        payload = _fetch_json(url)
        total = snapshot_total_records(payload.get("metadata") or {})
        if total is not None:
            rows[table] = total
    return rows


@dataclass
class Cache:
    at: float = 0.0
    metrics: dict[str, float] = field(default_factory=dict)
    labels: dict[str, dict[str, str]] = field(default_factory=dict)

    def get(self, now: float) -> tuple[dict[str, float], dict[str, dict[str, str]]]:
        if now - self.at > CACHE_SECONDS or not self.metrics:
            self.metrics, self.labels = collect(now)
            self.at = now
        return self.metrics, self.labels


def collect(now: float) -> tuple[dict[str, float], dict[str, dict[str, str]]]:
    metrics: dict[str, float] = {}
    labels: dict[str, dict[str, str]] = {}

    newest = None
    for topic in FRESHNESS_TOPICS:
        try:
            timestamp = _last_event_ms(topic)
        except Exception as exc:  # noqa: BLE001 - keep the other signals alive
            print(f"exporter: freshness {topic}: {exc}", file=sys.stderr)
            continue
        if timestamp and (newest is None or timestamp > newest):
            newest = timestamp
    if newest is not None:
        metrics["writeops_ingest_freshness_seconds"] = round(age_seconds(now, newest), 1)

    try:
        for group, lag in _lag().items():
            metrics[f'writeops_consumer_lag_messages{{group="{group}"}}'] = float(lag)
    except Exception as exc:  # noqa: BLE001
        print(f"exporter: lag: {exc}", file=sys.stderr)

    try:
        dlq_end = _watermarks("dlq")
        metrics["writeops_dlq_messages_total"] = float(sum(end for _low, end in dlq_end.values()))
    except Exception as exc:  # noqa: BLE001
        print(f"exporter: dlq: {exc}", file=sys.stderr)

    try:
        duration, completed = _checkpoint()
        if duration is not None:
            metrics["writeops_checkpoint_duration_seconds"] = round(duration, 3)
        if completed is not None:
            metrics["writeops_checkpoint_completed_total"] = float(completed)
    except Exception as exc:  # noqa: BLE001
        print(f"exporter: checkpoint: {exc}", file=sys.stderr)

    try:
        for table, rows in _gold_rows().items():
            metrics[f'writeops_gold_rows{{table="{table}"}}'] = float(rows)
    except Exception as exc:  # noqa: BLE001
        print(f"exporter: gold rows: {exc}", file=sys.stderr)

    return metrics, labels


CACHE = Cache()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
        if self.path not in ("/metrics", "/healthz"):
            self.send_error(404)
            return
        if self.path == "/healthz":
            body = b"ok\n"
        else:
            metrics, labels = CACHE.get(time.time())
            body = render(metrics, labels).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # silence per-scrape access logs
        return


def main() -> int:
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"exporter: listening on 0.0.0.0:{PORT}/metrics", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

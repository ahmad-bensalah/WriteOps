"""Outbox relay: send unsent outbox rows to Kafka every 500 ms (handbook §8.3).

Run alone:      make relay         (python -m app.services.outbox_relay)
Or in the API:  OUTBOX_RELAY_IN_API=true

One round (relay_once):
  1. SELECT up to 100 rows WHERE published_at IS NULL ... FOR UPDATE SKIP LOCKED
     (two relays never take the same row: rows locked by one are skipped by the other)
  2. serialize each envelope with its Avro schema, produce to topic = event_type, key = article_id
  3. flush = wait for the broker to confirm every message (acks=all)
  4. confirmed -> published_at = now            broker error -> attempts + 1, last_error
     bad data (does not fit the schema) or too many attempts -> sent to "<topic>.dlq"
  5. COMMIT (also releases the locks)

Crash between step 3 and step 5? The row is still unsent, so it is sent again next round.
That is "at least once". Consumers drop the copy with the deterministic event_id.
"""

import asyncio
import json
import logging
from datetime import UTC, datetime

from confluent_kafka import KafkaError, Producer
from confluent_kafka.serialization import MessageField, SerializationContext, SerializationError
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.kafka import build_producer, dlq_topic, serializer_for
from app.models import Outbox

log = logging.getLogger("outbox_relay")


def _headers(row: Outbox) -> list[tuple[str, bytes]]:
    base = {"event_id": row.event_id, "event_type": row.event_type, **(row.headers or {})}
    return [(k, str(v).encode()) for k, v in base.items()]


def _to_dlq(producer: Producer, row: Outbox, reason: str, on_delivery) -> None:
    body = json.dumps({"event": row.envelope, "error": reason}, default=str).encode()
    producer.produce(dlq_topic(row.event_type), key=row.message_key.encode(), value=body,
                     headers=[*_headers(row), ("error", reason[:500].encode())],
                     on_delivery=on_delivery)


async def relay_once(producer: Producer) -> dict[str, int]:
    """Send one batch. Returns counts: sent, failed, dlq."""
    settings = get_settings()
    counts = {"sent": 0, "failed": 0, "dlq": 0}
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(Outbox).where(Outbox.published_at.is_(None))
            .order_by(Outbox.created_at).limit(settings.outbox_batch_size)
            .with_for_update(skip_locked=True))).scalars().all()
        if not rows:
            return counts

        errors: dict[str, str] = {}  # event_id -> broker error, filled by the callbacks
        dlq: set[str] = set()

        def callback_for(event_id: str):
            # one callback per row that already knows its event_id
            # (a failed message comes back without its headers, so we cannot read it there)
            def on_delivery(err: KafkaError | None, _msg) -> None:
                if err is not None:
                    errors[event_id] = str(err)
            return on_delivery

        for row in rows:
            if row.attempts >= settings.outbox_max_attempts:
                _to_dlq(producer, row, f"gave up after {row.attempts} attempts: {row.last_error}",
                        callback_for(row.event_id))
                dlq.add(row.event_id)
                continue
            try:
                value = serializer_for(row.event_type)(
                    row.envelope, SerializationContext(row.event_type, MessageField.VALUE))
            # data does not fit the schema -> retrying will not help. (Registry down raises
            # another error: the whole round fails and is retried, nothing goes to the DLQ.)
            except (SerializationError, ValueError, TypeError, KeyError) as e:
                _to_dlq(producer, row, f"serialization: {e}", callback_for(row.event_id))
                dlq.add(row.event_id)
                continue
            producer.produce(row.event_type, key=row.message_key.encode(), value=value,
                             headers=_headers(row), on_delivery=callback_for(row.event_id))

        # flush blocks until the broker answers -> run it in a thread, keep the event loop free
        left = await asyncio.to_thread(producer.flush, 15)
        now = datetime.now(UTC)
        for row in rows:
            err = errors.get(row.event_id) or ("not confirmed in 15 s" if left else None)
            if err is None:
                row.published_at = now
                if row.event_id in dlq:
                    row.last_error = "sent to dlq"
                    counts["dlq"] += 1
                else:
                    counts["sent"] += 1
            else:
                row.attempts += 1
                row.last_error = err[:1000]
                counts["failed"] += 1
        await db.commit()

    log.info("outbox batch", extra=counts)
    return counts


async def run_forever(stop: asyncio.Event | None = None) -> None:
    """Loop: one batch, then sleep 500 ms (no sleep while there is a backlog)."""
    settings = get_settings()
    stop = stop or asyncio.Event()
    producer = build_producer()
    log.info("outbox relay started", extra={"interval_ms": settings.outbox_interval_ms})
    while not stop.is_set():
        try:
            counts = await relay_once(producer)
            busy = counts["sent"] + counts["dlq"] >= settings.outbox_batch_size
        except Exception:  # database down etc.: log, wait, try again
            log.exception("outbox relay round failed")
            busy = False
        if not busy:
            try:
                await asyncio.wait_for(stop.wait(), settings.outbox_interval_ms / 1000)
            except TimeoutError:
                pass
    await asyncio.to_thread(producer.flush, 10)
    log.info("outbox relay stopped")


if __name__ == "__main__":
    from app.logging_setup import setup_logging

    setup_logging(get_settings().log_level, "writeops-outbox-relay")
    try:
        asyncio.run(run_forever())
    except KeyboardInterrupt:
        pass

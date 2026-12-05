from __future__ import annotations

from ingest.config import Settings
from ingest.producer import KafkaEventPublisher


def test_unknown_event_type_is_quarantined_not_dropped() -> None:
    publisher = KafkaEventPublisher(Settings.from_env())
    publisher.publish(
        {
            "event_id": "e1",
            "event_type": "feedback.received",
            "source": "test",
            "payload": {"doc_id": "d1"},
        }
    )
    assert publisher.rejected == 1

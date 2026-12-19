"""Outbox relay: send unsent outbox events to Kafka, then mark them sent.

    make relay          # loops every 2 s
    make relay ONCE=1   # one pass, for scripts and tests

At-least-once: a crash between send and mark resends; event_id is deterministic, so silver
collapses the duplicate.
"""

from __future__ import annotations

import argparse
import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from registry.db import Outbox, make_sessionmaker, utcnow
from shared.config import get_settings
from shared.events import Publisher, get_publisher

log = logging.getLogger("llmops.relay")


def relay_once(db: Session, publisher: Publisher, batch: int = 100) -> int:
    rows = db.scalars(
        select(Outbox).where(Outbox.sent_at.is_(None)).order_by(Outbox.created_at).limit(batch)
    ).all()
    for row in rows:
        publisher.publish(row.event)
    publisher.flush()
    for row in rows:
        row.sent_at = utcnow()
    db.commit()
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = get_settings()
    sessions = make_sessionmaker(settings.database_url)
    publisher = get_publisher(settings)
    while True:
        with sessions() as db:
            sent = relay_once(db, publisher)
        if sent:
            log.info("relayed %d event(s)", sent)
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())

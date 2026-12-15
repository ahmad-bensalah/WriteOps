"""JSON logs to stdout (handbook §24).

Every log line is one JSON object, so Datadog can search by article_id / execution_id.
Use: log.info("draft ready", extra={"article_id": ..., "execution_id": ...})
"""

import logging
import sys

from pythonjsonlogger.json import JsonFormatter


def setup_logging(level: str = "INFO", service: str = "writeops-api") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        JsonFormatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s",
            rename_fields={"asctime": "timestamp", "levelname": "level"},
            static_fields={"service": service},
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)

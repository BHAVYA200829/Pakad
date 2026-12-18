"""Structured logs. Every line carries the trace id so Loki can jump to Tempo."""
import json
import logging
import os
import sys
from datetime import datetime, timezone

from app.config import settings
from app.telemetry import current_trace_id


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
            "trace_id": current_trace_id(),
        }
        for key, value in getattr(record, "extra_fields", {}).items():
            payload[key] = value
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def setup_logging():
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(JsonFormatter())
    root.addHandler(stream)

    try:
        directory = os.path.dirname(settings.LOG_FILE)
        if directory:
            os.makedirs(directory, exist_ok=True)
        file_handler = logging.FileHandler(settings.LOG_FILE, encoding="utf-8")
        file_handler.setFormatter(JsonFormatter())
        root.addHandler(file_handler)
    except OSError:
        # Read only volume, or no volume at all. Stdout is still enough for Alloy.
        pass

    logging.getLogger("uvicorn.access").disabled = True
    return root


def log_event(event, level=logging.INFO, **fields):
    logging.getLogger("pakad").log(level, event, extra={"extra_fields": fields})

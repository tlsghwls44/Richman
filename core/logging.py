"""JSON event logging. Unstructured messages and exception text are not emitted."""

import json
import logging
import sys
from datetime import UTC, datetime

from core.config import Settings

SAFE_EVENTS = frozenset(
    {"application_start", "application_stop", "database_unavailable", "application_error"}
)


class JsonFormatter(logging.Formatter):
    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        safe_message = message if message in SAFE_EVENTS else "unstructured_message_redacted"
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "service": self.settings.application_name,
            "environment": self.settings.app_env.value,
            "application_version": self.settings.application_version,
            "git_sha": self.settings.git_sha,
            "message": safe_message,
        }
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(settings: Settings) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(settings))
    logging.basicConfig(level=settings.log_level, handlers=[handler], force=True)
    for name in ("uvicorn", "uvicorn.error", "sqlalchemy.engine"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    # URL query strings can contain credentials; no access log in this foundation.
    logging.getLogger("uvicorn.access").disabled = True

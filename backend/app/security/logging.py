"""Centralized log redaction filter (SEC-08)."""

from __future__ import annotations

import logging
import re

_REDACT_PATTERNS = [
    (re.compile(r"(?i)(passphrase|password|secret|token|authorization|cookie|x-csrf-token|fin_session)\s*[:=]\s*[^\s,;\"']+"), r"\1=[REDACTED]"),
    (re.compile(r"x'[0-9a-fA-F]{32,}'"), "x'[REDACTED]'"),
    (re.compile(r"https?://[^\s:@]+:[^\s@]+@"), "https://[REDACTED]@"),
]


def _scrub(text: str) -> str:
    for pattern, repl in _REDACT_PATTERNS:
        text = pattern.sub(repl, text)
    return text


class RedactingFilter(logging.Filter):
    """Scrubs potential secrets/tokens from all log records without breaking uvicorn AccessFormatter."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) == 5:
            record.args = tuple(_scrub(a) if isinstance(a, str) else a for a in record.args)
            return True
        msg = _scrub(record.getMessage())
        record.msg = msg
        record.args = ()
        return True


def configure_logging() -> None:
    """Attach the redacting filter to root and uvicorn loggers."""
    filt = RedactingFilter()
    root = logging.getLogger()
    root.addFilter(filt)
    for name in ("uvicorn", "uvicorn.access", "uvicorn.error", "fin"):
        logger = logging.getLogger(name)
        logger.addFilter(filt)

"""Immutable append-only audit logger for all platform actions."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, Optional

from fund_platform.core.logging import logger


class AuditLogger:
    """
    Writes an append-only audit trail to both:
    1. A JSONL flat file (audit.log) – human readable, easy to grep
    2. SQLAlchemy AuditLog table (when DB is available)
    """

    LOG_FILE = "audit.log"

    def __init__(self):
        self._db_available = False
        try:
            from fund_platform.core.database import SessionLocal, AuditLog, init_db
            init_db()
            self._SessionLocal = SessionLocal
            self._AuditLog = AuditLog
            self._db_available = True
        except Exception as exc:
            logger.warning(f"[audit] DB not available, using file-only logging: {exc}")

    def log(
        self,
        event_type: str,
        actor: str,
        description: str,
        entity_type: Optional[str] = None,
        entity_id: Optional[int] = None,
        payload: Optional[Dict[str, Any]] = None,
        severity: str = "info",
    ) -> None:
        """Append an audit event to the trail."""
        entry = {
            "timestamp": datetime.utcnow().isoformat(),
            "event_type": event_type,
            "actor": actor,
            "description": description,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "payload": payload or {},
            "severity": severity,
        }

        # Write to JSONL file
        try:
            with open(self.LOG_FILE, "a") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception as exc:
            logger.error(f"[audit] Failed to write audit log file: {exc}")

        # Write to DB
        if self._db_available:
            try:
                db = self._SessionLocal()
                record = self._AuditLog(
                    event_type=event_type,
                    actor=actor,
                    description=description,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    payload=payload or {},
                    severity=severity,
                )
                db.add(record)
                db.commit()
                db.close()
            except Exception as exc:
                logger.debug(f"[audit] DB write failed: {exc}")

        # Also emit to structured log
        log_method = getattr(logger, severity if severity in ("info", "warning", "error", "debug") else "info")
        log_method(f"[AUDIT] {event_type} | {actor} | {description}")

    def get_recent(self, limit: int = 100) -> list:
        """Return the most recent audit entries from the JSONL file."""
        try:
            with open(self.LOG_FILE) as f:
                lines = f.readlines()
            entries = []
            for line in lines[-limit:]:
                try:
                    entries.append(json.loads(line.strip()))
                except Exception:
                    pass
            return list(reversed(entries))
        except FileNotFoundError:
            return []
        except Exception as exc:
            logger.error(f"[audit] Failed to read audit log: {exc}")
            return []

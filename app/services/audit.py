from __future__ import annotations

import logging
from typing import Any

from app import db


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("imperion-automation")


def log_audit(
    *,
    event: str,
    message: str,
    workspace_id: str | None = None,
    actor_id: str | None = None,
    before: Any = None,
    after: Any = None,
) -> None:
    logger.info("%s - %s", event, message)
    db.execute(
        """
        INSERT INTO audit_logs (id, workspace_id, actor_id, event, message, before_json, after_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            db.new_id("aud"),
            workspace_id,
            actor_id,
            event,
            message,
            db.encode_json(before) if before is not None else None,
            db.encode_json(after) if after is not None else None,
            db.now_iso(),
        ),
    )


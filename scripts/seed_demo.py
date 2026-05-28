from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db
from app.core.config import settings
from app.services.workflows import workflow_service


def ensure_workflow(workspace: dict, actor_id: str, payload: dict) -> dict:
    existing = db.query_one(
        "SELECT id FROM workflows WHERE workspace_id = ? AND name = ?",
        (workspace["id"], payload["name"]),
    )
    if existing:
        return workflow_service.get_workflow(existing["id"])
    return workflow_service.create_workflow(workspace=workspace, actor_id=actor_id, payload=payload)


async def main() -> None:
    db.init_db()
    admin = db.query_one("SELECT * FROM users WHERE email = ?", (settings.default_admin_email,))
    workspace = workflow_service.workspace_for_user(admin["id"])

    ensure_workflow(
        workspace,
        admin["id"],
        {
            "name": "Lead Intake Omni Sync",
            "description": "Captures qualified leads and syncs them to CRM, Sheets, email, WhatsApp, and handoff.",
            "status": "active",
            "trigger_type": "lead_created",
            "definition": {
                "trigger": {"type": "lead_created"},
                "condition": {"field": "lead.score", "operator": "gte", "value": 45},
                "actions": [
                    {"type": "crm.upsert_lead", "name": "CRM sync"},
                    {"type": "sheets.append_row", "name": "Sheets row"},
                    {"type": "gmail.send_email", "name": "Gmail follow-up", "subject": "Next steps for your automation request"},
                    {"type": "whatsapp.send_message", "name": "WhatsApp alert"},
                    {"type": "human_handoff.create_task", "name": "Human handoff"},
                ],
                "follow_up": {
                    "delay_minutes": 1,
                    "action": {
                        "type": "calendar.create_event",
                        "name": "Create discovery calendar draft",
                        "title": "Discovery call with {lead.name}",
                    },
                },
            },
        },
    )

    ensure_workflow(
        workspace,
        admin["id"],
        {
            "name": "Hot Lead Alert and Webhook",
            "description": "Routes hot leads to Slack, webhook replay logs, and calendar booking.",
            "status": "active",
            "trigger_type": "lead_created",
            "definition": {
                "trigger": {"type": "lead_created"},
                "condition": {"field": "lead.score", "operator": "gte", "value": 75},
                "actions": [
                    {"type": "slack.alert", "name": "Slack alert", "template": "Hot lead {lead.name} scored {lead.score}."},
                    {"type": "webhook.post", "name": "Webhook POST"},
                    {"type": "calendar.create_event", "name": "Calendar event", "title": "Priority call with {lead.name}"},
                ],
                "follow_up": {},
            },
        },
    )

    if not db.query_one("SELECT id FROM leads WHERE workspace_id = ? LIMIT 1", (workspace["id"],)):
        lead = workflow_service.create_lead(
            workspace=workspace,
            payload={
                "name": "Riya Sharma",
                "email": "riya@example.com",
                "phone": "+919876543210",
                "company": "Bright Retail",
                "metadata": {"budget": "₹60,000", "timeline": "ASAP demo next week", "intent": "crm automation"},
            },
            source="seed_demo",
        )
        await workflow_service.trigger(workspace=workspace, trigger_type="lead_created", payload=lead, lead_id=lead["id"])
        await workflow_service.process_due_jobs(limit=20)

    print("Seeded Imperion demo workspace, workflows, lead, queue runs, and integration events.")


if __name__ == "__main__":
    asyncio.run(main())

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from app import db
from app.core.config import settings
from app.services.audit import log_audit


class AiService:
    async def generate_workflow(self, *, prompt: str, workspace_id: str, user_id: str) -> dict[str, Any]:
        fallback = self._fallback_workflow(prompt)
        if not settings.groq_api_key:
            self._record_usage(workspace_id, user_id, "offline", "local-fallback", prompt, json.dumps(fallback), 0, True)
            return fallback

        start = time.perf_counter()
        messages = [
            {
                "role": "system",
                "content": (
                    "You generate JSON workflow definitions for an SME automation platform. "
                    "Return only JSON with name, description, trigger_type, and definition. "
                    "Definition must include trigger, condition, actions, and follow_up. "
                    "Available action types: gmail.send_email, sheets.append_row, calendar.create_event, crm.upsert_lead, "
                    "whatsapp.send_message, webhook.post, slack.alert, human_handoff.create_task."
                ),
            },
            {"role": "user", "content": prompt},
        ]
        payload = {
            "model": settings.groq_model,
            "messages": messages,
            "temperature": 0.15,
            "max_tokens": 1100,
        }
        headers = {"Authorization": f"Bearer {settings.groq_api_key}", "Content-Type": "application/json"}
        last_error = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=settings.groq_timeout_seconds) as client:
                    response = await client.post(f"{settings.groq_base_url}/chat/completions", json=payload, headers=headers)
                    response.raise_for_status()
                    data = response.json()
                content = data["choices"][0]["message"]["content"].strip()
                parsed = self._extract_json(content)
                usage = data.get("usage") or {}
                self._record_usage(
                    workspace_id,
                    user_id,
                    "groq",
                    settings.groq_model,
                    prompt,
                    content,
                    int((time.perf_counter() - start) * 1000),
                    True,
                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                    completion_tokens=int(usage.get("completion_tokens") or 0),
                )
                return parsed
            except Exception as exc:
                last_error = exc
                log_audit(event="groq_retry", message=f"AI workflow generation retry {attempt + 1}", workspace_id=workspace_id)
                await self._sleep(attempt)
        self._record_usage(workspace_id, user_id, "offline", "local-fallback", prompt, json.dumps(fallback), 0, False)
        log_audit(event="groq_fallback", message=f"Groq unavailable: {last_error}", workspace_id=workspace_id)
        return fallback

    async def _sleep(self, attempt: int) -> None:
        import asyncio

        await asyncio.sleep(0.5 * (attempt + 1))

    def _extract_json(self, content: str) -> dict[str, Any]:
        content = content.strip()
        if content.startswith("```"):
            content = content.strip("`")
            content = content.replace("json\n", "", 1).replace("JSON\n", "", 1)
        start = content.find("{")
        end = content.rfind("}")
        if start >= 0 and end > start:
            content = content[start : end + 1]
        parsed = json.loads(content)
        parsed.setdefault("trigger_type", parsed.get("definition", {}).get("trigger", {}).get("type", "lead_created"))
        parsed.setdefault("description", "AI generated automation workflow")
        return parsed

    def _fallback_workflow(self, prompt: str) -> dict[str, Any]:
        lower = prompt.lower()
        high_intent = any(word in lower for word in ("hot", "urgent", "demo", "book", "qualified"))
        return {
            "name": "AI Generated Lead Follow-up",
            "description": "Generated from prompt using local fallback because no Groq key was configured.",
            "trigger_type": "lead_created",
            "definition": {
                "trigger": {"type": "lead_created"},
                "condition": {"field": "lead.score", "operator": "gte", "value": 70 if high_intent else 45},
                "actions": [
                    {"type": "crm.upsert_lead", "name": "Sync lead to CRM"},
                    {"type": "sheets.append_row", "name": "Add lead to Sheets"},
                    {"type": "gmail.send_email", "name": "Send personalized follow-up", "template": "Thanks {lead.name}, we received your request and will follow up shortly."},
                    {"type": "whatsapp.send_message", "name": "Send WhatsApp alert", "template": "New lead: {lead.name} scored {lead.score}."},
                ],
                "follow_up": {"delay_minutes": 30, "action": {"type": "calendar.create_event", "name": "Prepare discovery slot"}},
            },
        }

    def _record_usage(
        self,
        workspace_id: str,
        user_id: str,
        provider: str,
        model: str,
        prompt: str,
        completion: str,
        latency_ms: int,
        success: bool,
        *,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
    ) -> None:
        prompt_tokens = prompt_tokens if prompt_tokens is not None else max(1, int(len(prompt.split()) * 1.3))
        completion_tokens = completion_tokens if completion_tokens is not None else max(1, int(len(completion.split()) * 1.3))
        db.execute(
            """
            INSERT INTO ai_usage (id, workspace_id, user_id, provider, model, prompt_tokens, completion_tokens, latency_ms, success, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                db.new_id("aiu"),
                workspace_id,
                user_id,
                provider,
                model,
                prompt_tokens,
                completion_tokens,
                latency_ms,
                1 if success else 0,
                db.now_iso(),
            ),
        )


ai_service = AiService()


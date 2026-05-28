from __future__ import annotations

import csv
import json
import smtplib
import time
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx

from app import db
from app.core.config import settings


class IntegrationLayer:
    async def execute(self, *, workspace: dict[str, Any], action: dict[str, Any], lead: dict[str, Any] | None, context: dict[str, Any]) -> dict[str, Any]:
        action_type = action.get("type", "")
        provider, _, name = action_type.partition(".")
        handler = getattr(self, f"_{provider}_{name}", None)
        if handler is None:
            raise ValueError(f"Unsupported action type: {action_type}")
        started = time.perf_counter()
        request_payload = {"action": action, "lead": lead, "context": context}
        try:
            output = await handler(workspace, action, lead, context)
            status = "success"
        except Exception as exc:
            output = {"error": str(exc)}
            status = "failed"
            raise
        finally:
            duration_ms = int((time.perf_counter() - started) * 1000)
            db.execute(
                """
                INSERT INTO integration_events (id, workspace_id, provider, action, status, request_json, response_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    db.new_id("evt"),
                    workspace["id"],
                    provider or "unknown",
                    action_type,
                    locals().get("status", "failed"),
                    db.encode_json(request_payload),
                    db.encode_json({**locals().get("output", {}), "duration_ms": duration_ms}),
                    db.now_iso(),
                ),
            )
        return output

    async def _gmail_send_email(self, workspace: dict[str, Any], action: dict[str, Any], lead: dict[str, Any] | None, context: dict[str, Any]) -> dict[str, Any]:
        cfg = self._integration_config(workspace, "gmail")
        to_email = action.get("to") or (lead or {}).get("email") or workspace["settings"].get("notification_email")
        subject = self._render(action.get("subject") or "Thanks for contacting us", lead, context)
        body = self._render(action.get("template") or "Hi {lead.name}, thanks for your interest. Our team will follow up shortly.", lead, context)
        if cfg.get("mode") == "smtp" and cfg.get("smtp_host"):
            msg = EmailMessage()
            msg["From"] = cfg.get("from_email", "automation@example.com")
            msg["To"] = to_email
            msg["Subject"] = subject
            msg.set_content(body)
            with smtplib.SMTP(cfg["smtp_host"], int(cfg.get("smtp_port", 587)), timeout=15) as smtp:
                if cfg.get("smtp_tls", True):
                    smtp.starttls()
                if cfg.get("smtp_user"):
                    smtp.login(cfg["smtp_user"], cfg.get("smtp_password", ""))
                smtp.send_message(msg)
            return {"mode": "smtp", "to": to_email, "subject": subject}
        file_path = settings.outbox_dir / f"email_{db.new_id('mail')}.eml"
        file_path.write_text(f"To: {to_email}\nSubject: {subject}\n\n{body}", encoding="utf-8")
        return {"mode": "sandbox", "to": to_email, "subject": subject, "file": str(file_path)}

    async def _sheets_append_row(self, workspace: dict[str, Any], action: dict[str, Any], lead: dict[str, Any] | None, context: dict[str, Any]) -> dict[str, Any]:
        cfg = self._integration_config(workspace, "sheets")
        row = {
            "lead_id": (lead or {}).get("id"),
            "name": (lead or {}).get("name"),
            "email": (lead or {}).get("email"),
            "phone": (lead or {}).get("phone"),
            "company": (lead or {}).get("company"),
            "score": (lead or {}).get("score"),
            "status": (lead or {}).get("status"),
            "source": (lead or {}).get("source"),
        }
        path = settings.export_dir / f"{workspace['slug']}_leads_sheet.csv"
        exists = path.exists()
        with path.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(row.keys()))
            if not exists:
                writer.writeheader()
            writer.writerow(row)
        if cfg.get("webhook_url"):
            await self._post_with_retries(cfg["webhook_url"], row, headers=cfg.get("headers") or {})
        return {"mode": cfg.get("mode", "sandbox"), "row": row, "file": str(path)}

    async def _calendar_create_event(self, workspace: dict[str, Any], action: dict[str, Any], lead: dict[str, Any] | None, context: dict[str, Any]) -> dict[str, Any]:
        cfg = self._integration_config(workspace, "calendar")
        title = self._render(action.get("title") or "Discovery call with {lead.name}", lead, context)
        start = action.get("start") or "2026-06-01T10:00:00"
        ics = "\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "BEGIN:VEVENT",
                f"SUMMARY:{title}",
                f"DESCRIPTION:Lead score {(lead or {}).get('score', '')}",
                f"DTSTART:{start.replace('-', '').replace(':', '')}",
                "DURATION:PT30M",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        path = settings.calendar_dir / f"event_{db.new_id('cal')}.ics"
        path.write_text(ics, encoding="utf-8")
        if cfg.get("webhook_url"):
            await self._post_with_retries(cfg["webhook_url"], {"title": title, "start": start, "lead": lead})
        return {"mode": cfg.get("mode", "sandbox"), "title": title, "file": str(path)}

    async def _crm_upsert_lead(self, workspace: dict[str, Any], action: dict[str, Any], lead: dict[str, Any] | None, context: dict[str, Any]) -> dict[str, Any]:
        if not lead:
            raise ValueError("CRM sync requires a lead")
        cfg = self._integration_config(workspace, "crm")
        payload = {"pipeline": cfg.get("pipeline", "Default"), "lead": lead}
        path = settings.export_dir / f"{workspace['slug']}_crm_sync.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload) + "\n")
        if cfg.get("webhook_url"):
            await self._post_with_retries(cfg["webhook_url"], payload, headers=cfg.get("headers") or {})
        return {"mode": cfg.get("mode", "sandbox"), "pipeline": payload["pipeline"], "file": str(path)}

    async def _whatsapp_send_message(self, workspace: dict[str, Any], action: dict[str, Any], lead: dict[str, Any] | None, context: dict[str, Any]) -> dict[str, Any]:
        cfg = self._integration_config(workspace, "whatsapp")
        to_phone = action.get("to") or (lead or {}).get("phone") or "sandbox"
        message = self._render(action.get("template") or "New lead {lead.name} scored {lead.score}.", lead, context)
        if cfg.get("mode") == "cloud_api" and cfg.get("access_token") and cfg.get("phone_number_id"):
            url = f"https://graph.facebook.com/v20.0/{cfg['phone_number_id']}/messages"
            headers = {"Authorization": f"Bearer {cfg['access_token']}", "Content-Type": "application/json"}
            payload = {"messaging_product": "whatsapp", "to": to_phone, "type": "text", "text": {"body": message}}
            return await self._post_with_retries(url, payload, headers=headers)
        path = settings.outbox_dir / f"whatsapp_{db.new_id('wa')}.txt"
        path.write_text(f"To: {to_phone}\n{message}", encoding="utf-8")
        return {"mode": "sandbox", "to": to_phone, "message": message, "file": str(path)}

    async def _webhook_post(self, workspace: dict[str, Any], action: dict[str, Any], lead: dict[str, Any] | None, context: dict[str, Any]) -> dict[str, Any]:
        cfg = self._integration_config(workspace, "webhook")
        url = action.get("url") or cfg.get("url")
        payload = {"workspace": workspace["slug"], "lead": lead, "context": context, "action": action}
        if url:
            return await self._post_with_retries(url, payload, headers=cfg.get("headers") or {})
        return {"mode": "sandbox", "message": "No webhook URL configured", "payload": payload}

    async def _slack_alert(self, workspace: dict[str, Any], action: dict[str, Any], lead: dict[str, Any] | None, context: dict[str, Any]) -> dict[str, Any]:
        cfg = self._integration_config(workspace, "slack")
        text = self._render(action.get("template") or "Lead alert: {lead.name} scored {lead.score}", lead, context)
        if cfg.get("webhook_url"):
            return await self._post_with_retries(cfg["webhook_url"], {"text": text})
        path = settings.outbox_dir / f"slack_{db.new_id('slk')}.txt"
        path.write_text(text, encoding="utf-8")
        return {"mode": "sandbox", "message": text, "file": str(path)}

    async def _human_handoff_create_task(self, workspace: dict[str, Any], action: dict[str, Any], lead: dict[str, Any] | None, context: dict[str, Any]) -> dict[str, Any]:
        if lead:
            db.execute(
                "UPDATE leads SET human_handoff = 1, status = ?, updated_at = ? WHERE id = ?",
                ("handoff", db.now_iso(), lead["id"]),
            )
        return {"created": True, "owner": action.get("owner", "sales team"), "lead_id": (lead or {}).get("id")}

    def _integration_config(self, workspace: dict[str, Any], provider: str) -> dict[str, Any]:
        return ((workspace.get("settings") or {}).get("integrations") or {}).get(provider, {})

    def _render(self, template: str, lead: dict[str, Any] | None, context: dict[str, Any]) -> str:
        lead = lead or {}
        data = {
            "lead.name": lead.get("name") or "there",
            "lead.email": lead.get("email") or "",
            "lead.phone": lead.get("phone") or "",
            "lead.company": lead.get("company") or "",
            "lead.score": str(lead.get("score") or ""),
            "workspace.name": context.get("workspace_name") or "",
        }
        for key, value in data.items():
            template = template.replace("{" + key + "}", value)
        return template

    async def _post_with_retries(self, url: str, payload: dict[str, Any], headers: dict[str, str] | None = None) -> dict[str, Any]:
        last_error = None
        for attempt in range(settings.max_retry_attempts):
            try:
                async with httpx.AsyncClient(timeout=20) as client:
                    response = await client.post(url, json=payload, headers=headers or {})
                    response.raise_for_status()
                    return {"mode": "http", "url": url, "status_code": response.status_code}
            except Exception as exc:
                last_error = exc
        raise RuntimeError(f"Webhook delivery failed after retries: {last_error}")


integration_layer = IntegrationLayer()


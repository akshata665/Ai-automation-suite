from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from app import db
from app.core.config import settings
from app.services.audit import log_audit
from app.services.integrations import integration_layer


def parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class WorkflowService:
    def __init__(self) -> None:
        self._worker_task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    def workspace_for_user(self, user_id: str, workspace_id: str | None = None) -> dict[str, Any]:
        if workspace_id:
            row = db.query_one(
                """
                SELECT w.*, wm.role AS member_role
                FROM workspaces w
                JOIN workspace_members wm ON wm.workspace_id = w.id
                WHERE w.id = ? AND wm.user_id = ?
                """,
                (workspace_id, user_id),
            )
        else:
            row = db.query_one(
                """
                SELECT w.*, wm.role AS member_role
                FROM workspaces w
                JOIN workspace_members wm ON wm.workspace_id = w.id
                WHERE wm.user_id = ?
                ORDER BY w.created_at ASC
                LIMIT 1
                """,
                (user_id,),
            )
        if not row:
            raise ValueError("Workspace not found or access denied")
        return self.hydrate_workspace(row)

    def workspace_by_api_key(self, api_key: str) -> dict[str, Any] | None:
        row = db.query_one("SELECT * FROM workspaces WHERE api_key = ?", (api_key,))
        return self.hydrate_workspace(row) if row else None

    def hydrate_workspace(self, row: dict[str, Any]) -> dict[str, Any]:
        row = dict(row)
        row["settings"] = db.decode_json(row.pop("settings_json", None), {})
        return row

    def list_workspaces(self, user_id: str) -> list[dict[str, Any]]:
        rows = db.query(
            """
            SELECT w.*, wm.role AS member_role
            FROM workspaces w
            JOIN workspace_members wm ON wm.workspace_id = w.id
            WHERE wm.user_id = ?
            ORDER BY w.created_at ASC
            """,
            (user_id,),
        )
        return [self.hydrate_workspace(row) for row in rows]

    def create_workspace(self, *, name: str, slug: str, user_id: str) -> dict[str, Any]:
        slug = re.sub(r"[^a-z0-9-]", "-", slug.lower()).strip("-")
        if not slug:
            raise ValueError("Workspace slug is required")
        if db.query_one("SELECT id FROM workspaces WHERE slug = ?", (slug,)):
            raise ValueError("Workspace slug already exists")
        workspace_id = db.new_id("wsp")
        now = db.now_iso()
        settings_payload = {
            "timezone": "Asia/Kolkata",
            "brand_name": name,
            "notification_email": "",
            "integrations": {
                "gmail": {"mode": "sandbox", "from_email": "automation@example.com"},
                "sheets": {"mode": "sandbox"},
                "calendar": {"mode": "sandbox"},
                "crm": {"mode": "sandbox"},
                "whatsapp": {"mode": "sandbox"},
                "webhook": {"mode": "sandbox", "url": ""},
                "slack": {"mode": "sandbox", "webhook_url": ""},
            },
        }
        db.execute(
            """
            INSERT INTO workspaces (id, name, slug, api_key, owner_id, settings_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (workspace_id, name, slug, "live_" + db.new_id("key"), user_id, db.encode_json(settings_payload), now, now),
        )
        db.execute(
            "INSERT INTO workspace_members (workspace_id, user_id, role, created_at) VALUES (?, ?, ?, ?)",
            (workspace_id, user_id, "owner", now),
        )
        log_audit(event="workspace_created", message=f"Created workspace {name}", workspace_id=workspace_id, actor_id=user_id)
        return self.workspace_for_user(user_id, workspace_id)

    def update_settings(self, *, workspace: dict[str, Any], settings_payload: dict[str, Any], actor_id: str) -> dict[str, Any]:
        before = workspace["settings"]
        merged = {**before, **settings_payload}
        db.execute(
            "UPDATE workspaces SET settings_json = ?, updated_at = ? WHERE id = ?",
            (db.encode_json(merged), db.now_iso(), workspace["id"]),
        )
        log_audit(
            event="workspace_settings_updated",
            message="Updated client integration settings",
            workspace_id=workspace["id"],
            actor_id=actor_id,
            before=before,
            after=merged,
        )
        return self.workspace_for_user(actor_id, workspace["id"])

    def score_lead(self, payload: dict[str, Any]) -> tuple[int, bool, str]:
        text = " ".join(str(value) for value in payload.values()).lower()
        score = 20
        if payload.get("email"):
            score += 18
        if payload.get("phone"):
            score += 14
        if payload.get("company"):
            score += 10
        metadata = payload.get("metadata") or {}
        budget = metadata.get("budget") or payload.get("budget")
        timeline = metadata.get("timeline") or payload.get("timeline")
        if budget:
            score += 16
        if timeline:
            score += 14
        if any(word in text for word in ("urgent", "asap", "demo", "quote", "pricing", "book", "buy", "proposal")):
            score += 18
        score = min(score, 100)
        handoff = score >= 75 or any(word in text for word in ("urgent", "asap", "enterprise"))
        status = "hot" if score >= 75 else "warm" if score >= 45 else "cold"
        return score, handoff, status

    def create_lead(self, *, workspace: dict[str, Any], payload: dict[str, Any], source: str = "manual") -> dict[str, Any]:
        normalized = {
            "name": payload.get("name"),
            "email": payload.get("email"),
            "phone": payload.get("phone"),
            "company": payload.get("company"),
            "source": source or payload.get("source") or "manual",
            "metadata": payload.get("metadata") or {key: value for key, value in payload.items() if key not in {"name", "email", "phone", "company", "source"}},
        }
        score, handoff, status = self.score_lead(normalized)
        lead_id = db.new_id("lead")
        now = db.now_iso()
        db.execute(
            """
            INSERT INTO leads (
                id, workspace_id, name, email, phone, company, source, status, conversion_status,
                score, human_handoff, metadata_json, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lead_id,
                workspace["id"],
                normalized["name"],
                normalized["email"],
                normalized["phone"],
                normalized["company"],
                normalized["source"],
                status,
                "open",
                score,
                1 if handoff else 0,
                db.encode_json(normalized["metadata"]),
                now,
                now,
            ),
        )
        lead = self.get_lead(lead_id)
        log_audit(event="lead_created", message=f"Lead captured from {normalized['source']}", workspace_id=workspace["id"], after=lead)
        return lead

    def get_lead(self, lead_id: str) -> dict[str, Any]:
        row = db.query_one("SELECT * FROM leads WHERE id = ?", (lead_id,))
        if not row:
            raise ValueError("Lead not found")
        row["metadata"] = db.decode_json(row.pop("metadata_json", None), {})
        return row

    def list_leads(self, workspace_id: str) -> list[dict[str, Any]]:
        rows = db.query("SELECT * FROM leads WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 200", (workspace_id,))
        for row in rows:
            row["metadata"] = db.decode_json(row.pop("metadata_json", None), {})
        return rows

    def create_workflow(self, *, workspace: dict[str, Any], actor_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        workflow_id = db.new_id("wfl")
        now = db.now_iso()
        definition = payload["definition"]
        trigger_type = payload.get("trigger_type") or definition.get("trigger", {}).get("type", "manual")
        db.execute(
            """
            INSERT INTO workflows (id, workspace_id, name, description, status, trigger_type, definition_json, version, created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                workflow_id,
                workspace["id"],
                payload["name"],
                payload.get("description") or "",
                payload.get("status") or "draft",
                trigger_type,
                db.encode_json(definition),
                1,
                actor_id,
                now,
                now,
            ),
        )
        log_audit(event="workflow_created", message=f"Created workflow {payload['name']}", workspace_id=workspace["id"], actor_id=actor_id, after=payload)
        return self.get_workflow(workflow_id)

    def get_workflow(self, workflow_id: str) -> dict[str, Any]:
        row = db.query_one("SELECT * FROM workflows WHERE id = ?", (workflow_id,))
        if not row:
            raise ValueError("Workflow not found")
        row["definition"] = db.decode_json(row.pop("definition_json", None), {})
        return row

    def list_workflows(self, workspace_id: str) -> list[dict[str, Any]]:
        rows = db.query("SELECT * FROM workflows WHERE workspace_id = ? ORDER BY updated_at DESC", (workspace_id,))
        for row in rows:
            row["definition"] = db.decode_json(row.pop("definition_json", None), {})
        return rows

    def update_workflow(self, *, workflow_id: str, workspace: dict[str, Any], actor_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        current = self.get_workflow(workflow_id)
        if current["workspace_id"] != workspace["id"]:
            raise ValueError("Workflow access denied")
        db.execute(
            """
            INSERT INTO workflow_versions (id, workflow_id, version, definition_json, saved_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                db.new_id("ver"),
                workflow_id,
                current["version"],
                db.encode_json(current["definition"]),
                actor_id,
                db.now_iso(),
            ),
        )
        merged = {**current, **{key: value for key, value in updates.items() if value is not None}}
        if "definition" in updates and updates["definition"] is not None:
            merged["trigger_type"] = updates.get("trigger_type") or updates["definition"].get("trigger", {}).get("type", merged["trigger_type"])
        db.execute(
            """
            UPDATE workflows
            SET name = ?, description = ?, status = ?, trigger_type = ?, definition_json = ?, version = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                merged["name"],
                merged.get("description") or "",
                merged["status"],
                merged["trigger_type"],
                db.encode_json(merged["definition"]),
                current["version"] + 1,
                db.now_iso(),
                workflow_id,
            ),
        )
        updated = self.get_workflow(workflow_id)
        log_audit(event="workflow_updated", message="Updated workflow with rollback snapshot", workspace_id=workspace["id"], actor_id=actor_id, before=current, after=updated)
        return updated

    def rollback_workflow(self, *, workflow_id: str, version: int, workspace: dict[str, Any], actor_id: str) -> dict[str, Any]:
        current = self.get_workflow(workflow_id)
        if current["workspace_id"] != workspace["id"]:
            raise ValueError("Workflow access denied")
        snapshot = db.query_one(
            "SELECT * FROM workflow_versions WHERE workflow_id = ? AND version = ? ORDER BY created_at DESC LIMIT 1",
            (workflow_id, version),
        )
        if not snapshot:
            raise ValueError("Requested workflow version was not found")
        definition = db.decode_json(snapshot["definition_json"], {})
        updated = self.update_workflow(
            workflow_id=workflow_id,
            workspace=workspace,
            actor_id=actor_id,
            updates={"definition": definition, "status": current["status"]},
        )
        log_audit(event="workflow_rollback", message=f"Rolled back workflow to version {version}", workspace_id=workspace["id"], actor_id=actor_id)
        return updated

    def enqueue_workflow(
        self,
        *,
        workspace: dict[str, Any],
        workflow_id: str | None,
        lead_id: str | None,
        payload: dict[str, Any],
        run_after_seconds: int = 0,
        max_attempts: int | None = None,
    ) -> dict[str, Any]:
        job_id = db.new_id("job")
        now = datetime.now(timezone.utc)
        run_after = (now + timedelta(seconds=max(0, run_after_seconds))).isoformat()
        db.execute(
            """
            INSERT INTO queue_jobs (id, workspace_id, workflow_id, lead_id, status, run_after, attempts, max_attempts, payload_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                workspace["id"],
                workflow_id,
                lead_id,
                "queued",
                run_after,
                0,
                max_attempts or settings.max_retry_attempts,
                db.encode_json(payload),
                now.isoformat(),
                now.isoformat(),
            ),
        )
        log_audit(event="job_queued", message="Workflow job queued", workspace_id=workspace["id"], after={"job_id": job_id, "workflow_id": workflow_id})
        return db.query_one("SELECT * FROM queue_jobs WHERE id = ?", (job_id,))

    async def trigger(self, *, workspace: dict[str, Any], trigger_type: str, payload: dict[str, Any], lead_id: str | None = None) -> dict[str, Any]:
        workflows = db.query(
            "SELECT * FROM workflows WHERE workspace_id = ? AND status = 'active' AND trigger_type IN (?, 'any')",
            (workspace["id"], trigger_type),
        )
        for workflow in workflows:
            self.enqueue_workflow(
                workspace=workspace,
                workflow_id=workflow["id"],
                lead_id=lead_id,
                payload={"trigger_type": trigger_type, "payload": payload},
            )
        db.execute(
            """
            INSERT INTO trigger_history (id, workspace_id, trigger_type, payload_json, matched_workflows, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (db.new_id("trg"), workspace["id"], trigger_type, db.encode_json(payload), len(workflows), db.now_iso()),
        )
        return {"matched_workflows": len(workflows), "queued": len(workflows)}

    async def process_due_jobs(self, *, limit: int = 20) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        jobs = db.query(
            """
            SELECT * FROM queue_jobs
            WHERE status = 'queued' AND run_after <= ?
            ORDER BY run_after ASC
            LIMIT ?
            """,
            (now, limit),
        )
        results = []
        for job in jobs:
            db.execute("UPDATE queue_jobs SET status = 'running', attempts = attempts + 1, updated_at = ? WHERE id = ?", (db.now_iso(), job["id"]))
            try:
                result = await self._execute_job(job)
                db.execute("UPDATE queue_jobs SET status = 'completed', updated_at = ? WHERE id = ?", (db.now_iso(), job["id"]))
                results.append({"job_id": job["id"], "status": "completed", "result": result})
            except Exception as exc:
                attempts = int(job["attempts"]) + 1
                if attempts < int(job["max_attempts"]):
                    retry_at = (datetime.now(timezone.utc) + timedelta(seconds=settings.default_retry_delay_seconds * attempts)).isoformat()
                    db.execute(
                        "UPDATE queue_jobs SET status = 'queued', run_after = ?, last_error = ?, updated_at = ? WHERE id = ?",
                        (retry_at, str(exc), db.now_iso(), job["id"]),
                    )
                    results.append({"job_id": job["id"], "status": "retrying", "error": str(exc)})
                else:
                    db.execute(
                        "UPDATE queue_jobs SET status = 'failed', last_error = ?, updated_at = ? WHERE id = ?",
                        (str(exc), db.now_iso(), job["id"]),
                    )
                    results.append({"job_id": job["id"], "status": "failed", "error": str(exc)})
                    log_audit(event="job_failed", message=str(exc), workspace_id=job["workspace_id"], after={"job_id": job["id"]})
        return results

    async def _execute_job(self, job: dict[str, Any]) -> dict[str, Any]:
        workspace = self.hydrate_workspace(db.query_one("SELECT * FROM workspaces WHERE id = ?", (job["workspace_id"],)))
        payload = db.decode_json(job["payload_json"], {})
        workflow = self.get_workflow(job["workflow_id"]) if job.get("workflow_id") else None
        lead = self.get_lead(job["lead_id"]) if job.get("lead_id") else None
        if payload.get("_follow_up_only"):
            definition = {"condition": {}, "actions": [payload["action"]], "follow_up": {}}
            workflow_name = "Scheduled follow-up"
        elif workflow:
            definition = workflow["definition"]
            workflow_name = workflow["name"]
        else:
            raise ValueError("Job has no workflow")

        run_id = db.new_id("run")
        started = datetime.now(timezone.utc)
        db.execute(
            """
            INSERT INTO workflow_runs (id, workspace_id, workflow_id, lead_id, status, trigger_payload_json, started_at, attempts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, workspace["id"], job.get("workflow_id"), job.get("lead_id"), "running", db.encode_json(payload), started.isoformat(), int(job["attempts"]) + 1),
        )
        context = {"workspace_name": workspace["name"], "workflow_name": workflow_name, "job_id": job["id"], "payload": payload}
        try:
            if not self._condition_passes(definition.get("condition") or {}, lead, payload):
                finished = datetime.now(timezone.utc)
                db.execute(
                    "UPDATE workflow_runs SET status = ?, finished_at = ?, duration_ms = ? WHERE id = ?",
                    ("skipped", finished.isoformat(), int((finished - started).total_seconds() * 1000), run_id),
                )
                return {"run_id": run_id, "status": "skipped", "reason": "condition_not_met"}

            outputs = []
            for index, action in enumerate(definition.get("actions") or []):
                outputs.append(await self._execute_step(run_id, index, workspace, action, lead, context))

            follow_up = definition.get("follow_up") or {}
            if follow_up.get("action"):
                delay_minutes = int(follow_up.get("delay_minutes") or 0)
                self.enqueue_workflow(
                    workspace=workspace,
                    workflow_id=job.get("workflow_id"),
                    lead_id=job.get("lead_id"),
                    payload={"_follow_up_only": True, "action": follow_up["action"]},
                    run_after_seconds=delay_minutes * 60,
                )

            finished = datetime.now(timezone.utc)
            db.execute(
                "UPDATE workflow_runs SET status = ?, finished_at = ?, duration_ms = ? WHERE id = ?",
                ("completed", finished.isoformat(), int((finished - started).total_seconds() * 1000), run_id),
            )
            return {"run_id": run_id, "status": "completed", "steps": outputs}
        except Exception as exc:
            finished = datetime.now(timezone.utc)
            db.execute(
                "UPDATE workflow_runs SET status = ?, finished_at = ?, duration_ms = ?, error = ? WHERE id = ?",
                ("failed", finished.isoformat(), int((finished - started).total_seconds() * 1000), str(exc), run_id),
            )
            raise

    async def _execute_step(self, run_id: str, index: int, workspace: dict[str, Any], action: dict[str, Any], lead: dict[str, Any] | None, context: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        step_id = db.new_id("stp")
        try:
            output = await integration_layer.execute(workspace=workspace, action=action, lead=lead, context=context)
            db.execute(
                """
                INSERT INTO run_steps (id, run_id, step_index, name, status, input_json, output_json, duration_ms, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    step_id,
                    run_id,
                    index,
                    action.get("name") or action.get("type") or "action",
                    "completed",
                    db.encode_json(action),
                    db.encode_json(output),
                    int((time.perf_counter() - started) * 1000),
                    db.now_iso(),
                ),
            )
            return {"step_id": step_id, "status": "completed", "output": output}
        except Exception as exc:
            db.execute(
                """
                INSERT INTO run_steps (id, run_id, step_index, name, status, input_json, duration_ms, error, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    step_id,
                    run_id,
                    index,
                    action.get("name") or action.get("type") or "action",
                    "failed",
                    db.encode_json(action),
                    int((time.perf_counter() - started) * 1000),
                    str(exc),
                    db.now_iso(),
                ),
            )
            raise

    def _condition_passes(self, condition: dict[str, Any], lead: dict[str, Any] | None, payload: dict[str, Any]) -> bool:
        if not condition:
            return True
        field = condition.get("field")
        operator = condition.get("operator", "exists")
        expected = condition.get("value")
        actual = self._resolve_field(field, lead, payload)
        if operator == "exists":
            return actual not in (None, "", [])
        if operator == "eq":
            return actual == expected
        if operator == "ne":
            return actual != expected
        if operator == "gte":
            return float(actual or 0) >= float(expected or 0)
        if operator == "lte":
            return float(actual or 0) <= float(expected or 0)
        if operator == "contains":
            return str(expected).lower() in str(actual).lower()
        return True

    def _resolve_field(self, field: str | None, lead: dict[str, Any] | None, payload: dict[str, Any]) -> Any:
        if not field:
            return None
        root_name, _, rest = field.partition(".")
        current: Any = {"lead": lead or {}, "payload": payload}.get(root_name)
        for part in rest.split(".") if rest else []:
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return None
        return current

    async def start_worker(self) -> None:
        if self._worker_task and not self._worker_task.done():
            return
        self._stop = asyncio.Event()
        self._worker_task = asyncio.create_task(self._worker_loop())

    async def stop_worker(self) -> None:
        self._stop.set()
        if self._worker_task:
            await self._worker_task

    async def _worker_loop(self) -> None:
        while not self._stop.is_set():
            try:
                await self.process_due_jobs(limit=10)
            except Exception as exc:
                log_audit(event="worker_error", message=str(exc))
            await asyncio.sleep(settings.worker_poll_seconds)

    def queue_jobs(self, workspace_id: str) -> list[dict[str, Any]]:
        rows = db.query("SELECT * FROM queue_jobs WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 200", (workspace_id,))
        for row in rows:
            row["payload"] = db.decode_json(row.pop("payload_json", None), {})
        return rows

    def runs(self, workspace_id: str) -> list[dict[str, Any]]:
        rows = db.query(
            """
            SELECT wr.*, w.name AS workflow_name, l.name AS lead_name
            FROM workflow_runs wr
            LEFT JOIN workflows w ON w.id = wr.workflow_id
            LEFT JOIN leads l ON l.id = wr.lead_id
            WHERE wr.workspace_id = ?
            ORDER BY COALESCE(wr.started_at, '') DESC
            LIMIT 200
            """,
            (workspace_id,),
        )
        for row in rows:
            row["trigger_payload"] = db.decode_json(row.pop("trigger_payload_json", None), {})
        return rows

    def run_steps(self, run_id: str) -> list[dict[str, Any]]:
        rows = db.query("SELECT * FROM run_steps WHERE run_id = ? ORDER BY step_index ASC", (run_id,))
        for row in rows:
            row["input"] = db.decode_json(row.pop("input_json", None), {})
            row["output"] = db.decode_json(row.pop("output_json", None), {})
        return rows

    def analytics(self, workspace_id: str) -> dict[str, Any]:
        counts = {
            "leads": db.query_one("SELECT COUNT(*) AS count FROM leads WHERE workspace_id = ?", (workspace_id,))["count"],
            "workflows": db.query_one("SELECT COUNT(*) AS count FROM workflows WHERE workspace_id = ?", (workspace_id,))["count"],
            "runs": db.query_one("SELECT COUNT(*) AS count FROM workflow_runs WHERE workspace_id = ?", (workspace_id,))["count"],
            "failures": db.query_one("SELECT COUNT(*) AS count FROM workflow_runs WHERE workspace_id = ? AND status = 'failed'", (workspace_id,))["count"],
            "queue": db.query_one("SELECT COUNT(*) AS count FROM queue_jobs WHERE workspace_id = ? AND status IN ('queued','running')", (workspace_id,))["count"],
        }
        conversion = db.query(
            "SELECT conversion_status, COUNT(*) AS count FROM leads WHERE workspace_id = ? GROUP BY conversion_status",
            (workspace_id,),
        )
        lead_status = db.query("SELECT status, COUNT(*) AS count, ROUND(AVG(score), 1) AS avg_score FROM leads WHERE workspace_id = ? GROUP BY status", (workspace_id,))
        response = db.query_one(
            "SELECT ROUND(AVG(duration_ms), 1) AS avg_ms FROM workflow_runs WHERE workspace_id = ? AND duration_ms > 0",
            (workspace_id,),
        )
        integrations = db.query(
            "SELECT provider, status, COUNT(*) AS count FROM integration_events WHERE workspace_id = ? GROUP BY provider, status",
            (workspace_id,),
        )
        ai = db.query_one(
            "SELECT COUNT(*) AS calls, COALESCE(SUM(prompt_tokens + completion_tokens), 0) AS tokens FROM ai_usage WHERE workspace_id = ?",
            (workspace_id,),
        )
        return {
            "counts": counts,
            "conversion": conversion,
            "lead_status": lead_status,
            "avg_response_ms": response["avg_ms"] or 0,
            "integrations": integrations,
            "ai": ai,
        }


workflow_service = WorkflowService()


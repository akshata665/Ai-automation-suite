from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException

from app import db
from app.core.config import settings
from app.core.security import create_token, decode_token, hash_password, verify_password
from app.models.schemas import (
    AiWorkflowRequest,
    LeadCreate,
    LoginRequest,
    SignupRequest,
    TokenResponse,
    WorkflowCreate,
    WorkflowRunRequest,
    WorkflowUpdate,
    WorkspaceCreate,
    WorkspaceSettingsUpdate,
)
from app.services.ai import ai_service
from app.services.audit import log_audit
from app.services.workflows import workflow_service


router = APIRouter(prefix=settings.api_prefix)


def public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {"id": user["id"], "email": user["email"], "name": user["name"], "role": user["role"]}


async def current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing session token")
    payload = decode_token(authorization.split(" ", 1)[1])
    user = db.query_one("SELECT * FROM users WHERE id = ?", (payload["sub"],))
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


async def current_workspace(
    x_workspace_id: str | None = Header(default=None),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    try:
        return workflow_service.workspace_for_user(user["id"], x_workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "ai_provider": "groq" if settings.groq_api_key else "offline-fallback",
        "model": settings.groq_model if settings.groq_api_key else "local-fallback",
        "worker": "enabled",
    }


@router.post("/auth/signup", response_model=TokenResponse)
async def signup(payload: SignupRequest) -> TokenResponse:
    email = payload.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Enter a valid email address")
    if db.query_one("SELECT id FROM users WHERE email = ?", (email,)):
        raise HTTPException(status_code=409, detail="Email already exists")
    role = "admin" if db.query_one("SELECT COUNT(*) AS count FROM users")["count"] == 0 else "operator"
    user_id = db.new_id("usr")
    db.execute(
        "INSERT INTO users (id, email, name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, email, payload.name.strip(), hash_password(payload.password), role, db.now_iso()),
    )
    workspace = db.query_one("SELECT id FROM workspaces ORDER BY created_at ASC LIMIT 1")
    if workspace:
        db.execute(
            "INSERT OR IGNORE INTO workspace_members (workspace_id, user_id, role, created_at) VALUES (?, ?, ?, ?)",
            (workspace["id"], user_id, "operator", db.now_iso()),
        )
    user = db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))
    log_audit(event="signup", message="User registered", actor_id=user_id, after=public_user(user))
    return TokenResponse(access_token=create_token(user_id, role), user=public_user(user))


@router.post("/auth/login", response_model=TokenResponse)
async def login(payload: LoginRequest) -> TokenResponse:
    user = db.query_one("SELECT * FROM users WHERE email = ?", (payload.email.strip().lower(),))
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return TokenResponse(access_token=create_token(user["id"], user["role"]), user=public_user(user))


@router.get("/auth/me")
async def me(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return public_user(user)


@router.get("/workspaces")
async def list_workspaces(user: dict[str, Any] = Depends(current_user)) -> list[dict[str, Any]]:
    return workflow_service.list_workspaces(user["id"])


@router.post("/workspaces")
async def create_workspace(payload: WorkspaceCreate, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    try:
        return workflow_service.create_workspace(name=payload.name, slug=payload.slug, user_id=user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/workspace")
async def get_workspace(workspace: dict[str, Any] = Depends(current_workspace)) -> dict[str, Any]:
    return workspace


@router.put("/workspace/settings")
async def update_workspace_settings(
    payload: WorkspaceSettingsUpdate,
    user: dict[str, Any] = Depends(current_user),
    workspace: dict[str, Any] = Depends(current_workspace),
) -> dict[str, Any]:
    return workflow_service.update_settings(workspace=workspace, settings_payload=payload.settings, actor_id=user["id"])


@router.get("/analytics/summary")
async def analytics(workspace: dict[str, Any] = Depends(current_workspace)) -> dict[str, Any]:
    return workflow_service.analytics(workspace["id"])


@router.post("/leads")
async def create_lead(
    payload: LeadCreate,
    workspace: dict[str, Any] = Depends(current_workspace),
) -> dict[str, Any]:
    lead = workflow_service.create_lead(workspace=workspace, payload=payload.model_dump(), source=payload.source)
    await workflow_service.trigger(workspace=workspace, trigger_type="lead_created", payload=lead, lead_id=lead["id"])
    return lead


@router.get("/leads")
async def list_leads(workspace: dict[str, Any] = Depends(current_workspace)) -> list[dict[str, Any]]:
    return workflow_service.list_leads(workspace["id"])


@router.post("/webhooks/{api_key}/lead")
async def inbound_lead_webhook(api_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    workspace = workflow_service.workspace_by_api_key(api_key)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace webhook key not found")
    lead = workflow_service.create_lead(workspace=workspace, payload=payload, source=payload.get("source") or "webhook")
    trigger = await workflow_service.trigger(workspace=workspace, trigger_type="lead_created", payload=lead, lead_id=lead["id"])
    return {"lead": lead, "trigger": trigger}


@router.get("/trigger-history")
async def trigger_history(workspace: dict[str, Any] = Depends(current_workspace)) -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM trigger_history WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 100", (workspace["id"],))
    for row in rows:
        row["payload"] = db.decode_json(row.pop("payload_json", None), {})
    return rows


@router.post("/workflows")
async def create_workflow(
    payload: WorkflowCreate,
    user: dict[str, Any] = Depends(current_user),
    workspace: dict[str, Any] = Depends(current_workspace),
) -> dict[str, Any]:
    return workflow_service.create_workflow(workspace=workspace, actor_id=user["id"], payload=payload.model_dump())


@router.get("/workflows")
async def list_workflows(workspace: dict[str, Any] = Depends(current_workspace)) -> list[dict[str, Any]]:
    return workflow_service.list_workflows(workspace["id"])


@router.put("/workflows/{workflow_id}")
async def update_workflow(
    workflow_id: str,
    payload: WorkflowUpdate,
    user: dict[str, Any] = Depends(current_user),
    workspace: dict[str, Any] = Depends(current_workspace),
) -> dict[str, Any]:
    try:
        return workflow_service.update_workflow(
            workflow_id=workflow_id,
            workspace=workspace,
            actor_id=user["id"],
            updates=payload.model_dump(exclude_unset=True),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/workflows/ai-generate")
async def ai_generate_workflow(
    payload: AiWorkflowRequest,
    user: dict[str, Any] = Depends(current_user),
    workspace: dict[str, Any] = Depends(current_workspace),
) -> dict[str, Any]:
    generated = await ai_service.generate_workflow(prompt=payload.prompt, workspace_id=workspace["id"], user_id=user["id"])
    workflow = workflow_service.create_workflow(workspace=workspace, actor_id=user["id"], payload={**generated, "status": "draft"})
    return {"generated": generated, "workflow": workflow}


@router.post("/workflows/{workflow_id}/run")
async def run_workflow(
    workflow_id: str,
    payload: WorkflowRunRequest,
    workspace: dict[str, Any] = Depends(current_workspace),
) -> dict[str, Any]:
    workflow = workflow_service.get_workflow(workflow_id)
    if workflow["workspace_id"] != workspace["id"]:
        raise HTTPException(status_code=403, detail="Workflow access denied")
    job = workflow_service.enqueue_workflow(
        workspace=workspace,
        workflow_id=workflow_id,
        lead_id=payload.lead_id,
        payload={"trigger_type": "manual", "payload": payload.payload},
        run_after_seconds=payload.run_after_seconds,
    )
    return {"job": job}


@router.post("/workflows/{workflow_id}/rollback/{version}")
async def rollback_workflow(
    workflow_id: str,
    version: int,
    user: dict[str, Any] = Depends(current_user),
    workspace: dict[str, Any] = Depends(current_workspace),
) -> dict[str, Any]:
    try:
        return workflow_service.rollback_workflow(workflow_id=workflow_id, version=version, workspace=workspace, actor_id=user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/workflows/{workflow_id}/versions")
async def workflow_versions(workflow_id: str, workspace: dict[str, Any] = Depends(current_workspace)) -> list[dict[str, Any]]:
    workflow = workflow_service.get_workflow(workflow_id)
    if workflow["workspace_id"] != workspace["id"]:
        raise HTTPException(status_code=403, detail="Workflow access denied")
    rows = db.query("SELECT * FROM workflow_versions WHERE workflow_id = ? ORDER BY version DESC", (workflow_id,))
    for row in rows:
        row["definition"] = db.decode_json(row.pop("definition_json", None), {})
    return rows


@router.get("/queue")
async def queue_jobs(workspace: dict[str, Any] = Depends(current_workspace)) -> list[dict[str, Any]]:
    return workflow_service.queue_jobs(workspace["id"])


@router.post("/queue/process")
async def process_queue() -> list[dict[str, Any]]:
    return await workflow_service.process_due_jobs(limit=25)


@router.get("/runs")
async def runs(workspace: dict[str, Any] = Depends(current_workspace)) -> list[dict[str, Any]]:
    return workflow_service.runs(workspace["id"])


@router.get("/runs/{run_id}/steps")
async def run_steps(run_id: str) -> list[dict[str, Any]]:
    return workflow_service.run_steps(run_id)


@router.get("/integrations/events")
async def integration_events(workspace: dict[str, Any] = Depends(current_workspace)) -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM integration_events WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 200", (workspace["id"],))
    for row in rows:
        row["request"] = db.decode_json(row.pop("request_json", None), {})
        row["response"] = db.decode_json(row.pop("response_json", None), {})
    return rows


@router.post("/integrations/test/{provider}")
async def test_integration(provider: str, workspace: dict[str, Any] = Depends(current_workspace)) -> dict[str, Any]:
    lead = {
        "id": "demo",
        "name": "Demo Lead",
        "email": "demo@example.com",
        "phone": "+911234567890",
        "company": "Demo Co",
        "score": 82,
        "status": "hot",
        "source": "test",
    }
    action_map = {
        "gmail": {"type": "gmail.send_email", "name": "Test Gmail"},
        "sheets": {"type": "sheets.append_row", "name": "Test Sheets"},
        "calendar": {"type": "calendar.create_event", "name": "Test Calendar"},
        "crm": {"type": "crm.upsert_lead", "name": "Test CRM"},
        "whatsapp": {"type": "whatsapp.send_message", "name": "Test WhatsApp"},
        "webhook": {"type": "webhook.post", "name": "Test Webhook"},
        "slack": {"type": "slack.alert", "name": "Test Slack"},
    }
    if provider not in action_map:
        raise HTTPException(status_code=400, detail="Unknown provider")
    from app.services.integrations import integration_layer

    return await integration_layer.execute(
        workspace=workspace,
        action=action_map[provider],
        lead=lead,
        context={"workspace_name": workspace["name"], "payload": {}},
    )


@router.get("/audit")
async def audit_logs(workspace: dict[str, Any] = Depends(current_workspace)) -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM audit_logs WHERE workspace_id IS NULL OR workspace_id = ? ORDER BY created_at DESC LIMIT 200", (workspace["id"],))
    for row in rows:
        row["before"] = db.decode_json(row.pop("before_json", None), None)
        row["after"] = db.decode_json(row.pop("after_json", None), None)
    return rows


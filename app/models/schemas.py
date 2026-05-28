from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str
    password: str


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str
    password: str = Field(min_length=8, max_length=120)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict[str, Any]


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    slug: str = Field(min_length=2, max_length=80)


class WorkspaceSettingsUpdate(BaseModel):
    settings: dict[str, Any]


class LeadCreate(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    company: str | None = None
    source: str = "manual"
    metadata: dict[str, Any] = {}


class WorkflowDefinition(BaseModel):
    trigger: dict[str, Any]
    condition: dict[str, Any] = {}
    actions: list[dict[str, Any]] = []
    follow_up: dict[str, Any] = {}


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = ""
    status: Literal["draft", "active", "paused"] = "draft"
    trigger_type: str = "manual"
    definition: WorkflowDefinition


class WorkflowUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    status: Literal["draft", "active", "paused"] | None = None
    trigger_type: str | None = None
    definition: WorkflowDefinition | None = None


class WorkflowRunRequest(BaseModel):
    lead_id: str | None = None
    payload: dict[str, Any] = {}
    run_after_seconds: int = 0


class AiWorkflowRequest(BaseModel):
    prompt: str = Field(min_length=5, max_length=1200)


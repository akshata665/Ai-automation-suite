from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import db
from app.api.routes import router
from app.core.config import settings
from app.services.audit import log_audit
from app.services.workflows import workflow_service


app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    description="Client-ready SME workflow automation platform with integrations, queue execution, analytics, and rollback.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins + ["*"] if settings.environment == "development" else settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup() -> None:
    db.init_db()
    await workflow_service.start_worker()
    log_audit(event="startup", message="Imperion automation platform started")


@app.on_event("shutdown")
async def shutdown() -> None:
    await workflow_service.stop_worker()


app.include_router(router)

static_dir = Path(__file__).resolve().parents[1] / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(static_dir / "index.html")


@app.get("/{path:path}")
async def spa_fallback(path: str) -> FileResponse:
    if path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API route not found")
    return FileResponse(static_dir / "index.html")


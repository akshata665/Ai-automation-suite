from __future__ import annotations

import os
from pathlib import Path


def load_dotenv() -> None:
    env_path = Path.cwd() / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


load_dotenv()


class Settings:
    app_name: str = os.getenv("APP_NAME", "Imperion AI Automation Suite")
    environment: str = os.getenv("ENVIRONMENT", "development")
    api_prefix: str = "/api"

    base_dir: Path = Path(__file__).resolve().parents[2]
    data_dir: Path = Path(os.getenv("DATA_DIR", base_dir / "data")).resolve()
    database_path: Path = Path(os.getenv("DATABASE_PATH", data_dir / "imperion.db")).resolve()
    outbox_dir: Path = Path(os.getenv("OUTBOX_DIR", data_dir / "outbox")).resolve()
    export_dir: Path = Path(os.getenv("EXPORT_DIR", data_dir / "exports")).resolve()
    calendar_dir: Path = Path(os.getenv("CALENDAR_DIR", data_dir / "calendar")).resolve()

    jwt_secret: str = os.getenv("JWT_SECRET", "change-me-before-production")
    token_expire_minutes: int = int(os.getenv("TOKEN_EXPIRE_MINUTES", "1440"))

    default_admin_email: str = os.getenv("DEFAULT_ADMIN_EMAIL", "admin@imperion.local")
    default_admin_password: str = os.getenv("DEFAULT_ADMIN_PASSWORD", "admin12345")

    groq_api_key: str | None = os.getenv("GROQ_API_KEY") or None
    groq_base_url: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    groq_timeout_seconds: float = float(os.getenv("GROQ_TIMEOUT_SECONDS", "35"))

    worker_poll_seconds: float = float(os.getenv("WORKER_POLL_SECONDS", "2"))
    max_retry_attempts: int = int(os.getenv("MAX_RETRY_ATTEMPTS", "3"))
    default_retry_delay_seconds: int = int(os.getenv("DEFAULT_RETRY_DELAY_SECONDS", "10"))

    cors_origins: list[str] = [
        value.strip()
        for value in os.getenv("CORS_ORIGINS", "http://localhost:8010,http://127.0.0.1:8010").split(",")
        if value.strip()
    ]

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.outbox_dir, self.export_dir, self.calendar_dir):
            path.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()

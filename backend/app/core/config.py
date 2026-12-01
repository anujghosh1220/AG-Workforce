from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    jwt_secret: str = "dev-only-secret-change-me"
    jwt_expire_minutes: int = 60 * 24 * 7
    database_url: str = "sqlite+aiosqlite:///./agworkforce.db"

    ollama_base_url: str = "http://localhost:11434"
    default_model: str = "qwen2.5:7b"

    groq_api_key: str = ""
    openai_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    tavily_api_key: str = ""          # optional research provider; DDG/Wikipedia used when unset
    output_dir: str = "./outputs"     # generated documents/reports land here

    max_delegation_depth: int = 3
    max_tasks_per_mission: int = 25
    default_task_timeout_seconds: int = 600
    agent_max_steps: int = 12
    task_token_budget: int = 60000      # per-task; forces final summary past this
    mission_token_budget: int = 250000  # across all tasks; fails remaining work past this
    tool_result_max_chars: int = 6000   # cap on any single tool result in context

    # Embeddings (Phase 9)
    embedding_model: str = "nomic-embed-text"
    embedding_dim: int = 768
    embedding_enabled: bool = True

    # Collaboration limits (Phase 10)
    collab_max_participants: int = 5
    collab_max_rounds: int = 3
    collab_max_per_task: int = 10
    collab_max_per_mission: int = 30
    collab_max_body_chars: int = 4000
    max_parallel_tasks: int = 2

    # ── Deployment / cost controls ─────────────────────────────────────
    # app_env: "local" | "hosted". Hosted mode expects auth_enabled=true and
    # documents that the loopback guard is relaxed only behind a TLS proxy.
    app_env: str = "local"
    # ZERO_BUDGET_MODE: never call a metered/paid provider (Groq, Tavily, …)
    # even if keys are configured. Ollama and keyless fallbacks still work.
    zero_budget_mode: bool = False
    # Durable job worker: runs inside the API process by default (same model
    # as the briefing scheduler). Set false when a dedicated worker host runs
    # `python -m app.jobs.worker` instead.
    job_worker_enabled: bool = True
    job_worker_poll_seconds: float = 2.0
    job_lease_seconds: int = 600
    # Authentication for hosted deployments. OFF by default — local mode is
    # intentionally unauthenticated + loopback-only. Enable only together
    # with app_env=hosted behind TLS.
    auth_enabled: bool = False
    auth_session_hours: int = 72
    # HMAC key for session tokens. REQUIRED (>=16 chars, non-default) whenever
    # auth_enabled=true — there is deliberately NO fallback to jwt_secret.
    auth_token_secret: str = ""
    # When false, the loopback-only middleware is disabled. ONLY safe behind
    # an authenticating reverse proxy — never expose this publicly without
    # auth_enabled=true.
    local_only_guard: bool = True
    # Comma-separated extra origins allowed by CORS + CSRF guard — set to the
    # hosted frontend origin(s), e.g. "https://app.example.com". Empty = dev only.
    public_origins: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()

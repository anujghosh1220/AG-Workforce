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


@lru_cache
def get_settings() -> Settings:
    return Settings()

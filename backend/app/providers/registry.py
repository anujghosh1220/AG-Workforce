from app.core.config import get_settings
from app.providers.base import ModelProvider
from app.providers.ollama import OllamaProvider
from app.providers.openai_compat import OpenAICompatProvider

_providers: dict[str, ModelProvider] = {}


def _build() -> dict[str, ModelProvider]:
    s = get_settings()
    return {
        "ollama": OllamaProvider(),
        "groq": OpenAICompatProvider("groq", s.groq_api_key, s.groq_base_url),
    }


def get_provider(name: str) -> ModelProvider:
    global _providers
    if not _providers:
        _providers = _build()
    if name not in _providers:
        raise KeyError(f"Unknown provider: {name}")
    return _providers[name]


def provider_names() -> list[str]:
    return list(_build().keys())


def resolve(agent_provider: str, agent_model: str) -> tuple[ModelProvider, str]:
    """Resolve provider+model for an agent. Empty agent provider -> ollama default."""
    s = get_settings()
    provider_name = agent_provider or "ollama"
    model = agent_model or s.default_model
    return get_provider(provider_name), model

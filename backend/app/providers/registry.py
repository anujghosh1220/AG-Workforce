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


def is_metered(provider_name: str) -> bool:
    """True for providers that can incur cost (anything but local Ollama)."""
    return provider_name != "ollama"


def resolve(agent_provider: str, agent_model: str) -> tuple[ModelProvider, str]:
    """Resolve provider+model for an agent. Empty agent provider -> ollama default.

    ZERO_BUDGET_MODE hard-blocks metered providers even when API keys are
    configured — the founder must explicitly disable the flag to spend money.
    """
    s = get_settings()
    provider_name = agent_provider or "ollama"
    if s.zero_budget_mode and is_metered(provider_name):
        raise RuntimeError(
            f"ZERO_BUDGET_MODE: metered provider '{provider_name}' is blocked. "
            "Use ollama or unset ZERO_BUDGET_MODE to allow paid inference."
        )
    model = agent_model or s.default_model
    try:
        return get_provider(provider_name), model
    except KeyError:
        raise RuntimeError(
            f"Unknown model_provider '{provider_name}' — "
            f"available: {', '.join(provider_names())}") from None

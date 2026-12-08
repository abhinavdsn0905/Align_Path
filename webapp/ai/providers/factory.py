"""Config-driven factory for creating text-generation providers."""

from dataclasses import dataclass

from django.conf import settings

from .base import ProviderConfigurationError
from .gemini import GeminiProvider


DEFAULT_PROVIDER_NAME = "gemini"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEFAULT_TIMEOUT_SECONDS = 25


@dataclass(frozen=True)
class ProviderConfig:
    """Normalized settings needed to instantiate a provider adapter."""

    name: str
    api_key: str
    model: str
    timeout_seconds: int


def _build_gemini_provider(config):
    if not config.api_key:
        raise ProviderConfigurationError(
            "Gemini API key is missing.",
            code="missing_api_key",
        )
    if not config.model:
        raise ProviderConfigurationError(
            "Gemini model is missing.",
            code="missing_model",
        )
    return GeminiProvider(
        api_key=config.api_key,
        model=config.model,
        timeout_seconds=config.timeout_seconds,
    )


_PROVIDER_BUILDERS = {
    "gemini": _build_gemini_provider,
}

# Placeholder registry for future adapters (e.g. "openai", "anthropic") without
# adding SDK dependencies or runtime activation in Stage 1.
SUPPORTED_PROVIDER_NAMES = tuple(_PROVIDER_BUILDERS)


def resolve_provider_name(provider_name=None, purpose=None):
    """Determine the configured provider identifier without exposing secrets."""
    if provider_name is not None:
        candidate = provider_name
    elif purpose == "extraction" and getattr(settings, "LLM_EXTRACTION_PROVIDER", ""):
        candidate = settings.LLM_EXTRACTION_PROVIDER
    elif purpose == "insights" and getattr(settings, "LLM_INSIGHTS_PROVIDER", ""):
        candidate = settings.LLM_INSIGHTS_PROVIDER
    else:
        candidate = getattr(settings, "LLM_PROVIDER", DEFAULT_PROVIDER_NAME)

    if not isinstance(candidate, str) or not candidate.strip():
        raise ProviderConfigurationError(
            "Configured provider name is empty.",
            code="invalid_provider",
        )
    return candidate.strip().casefold()


def _resolve_timeout_seconds():
    raw_timeout = getattr(settings, "GEMINI_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS)
    if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, (int, float)) or raw_timeout <= 0:
        raise ProviderConfigurationError(
            "Provider timeout must be a positive number of seconds.",
            code="invalid_timeout",
        )
    return raw_timeout


def _config_for(name):
    if name == "gemini":
        api_key = getattr(settings, "GEMINI_API_KEY", "")
        model = getattr(settings, "GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
        return ProviderConfig(
            name=name,
            api_key=api_key.strip() if isinstance(api_key, str) else "",
            model=model.strip() if isinstance(model, str) else "",
            timeout_seconds=_resolve_timeout_seconds(),
        )
    raise ProviderConfigurationError(
        f"Unsupported LLM provider '{name}'.",
        code="unknown_provider",
    )


def create_provider(provider_name=None, purpose=None):
    """Instantiate the configured TextGenerationProvider."""
    name = resolve_provider_name(provider_name=provider_name, purpose=purpose)
    builder = _PROVIDER_BUILDERS.get(name)
    if builder is None:
        raise ProviderConfigurationError(
            f"Unsupported LLM provider '{name}'.",
            code="unknown_provider",
        )
    return builder(_config_for(name))

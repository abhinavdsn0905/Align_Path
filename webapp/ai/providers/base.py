"""Provider-neutral interfaces and normalized error hierarchy."""

from socket import timeout as SocketTimeout
from typing import Protocol
from urllib.error import HTTPError, URLError


class ProviderError(RuntimeError):
    """Base error for provider failures without exposing secrets or raw payloads."""

    default_code = "provider_error"

    def __init__(self, message="Provider request failed.", code=None):
        super().__init__(message)
        self.code = code or self.default_code


class ProviderConfigurationError(ProviderError):
    """Raised when provider selection or required configuration is invalid."""

    default_code = "configuration_error"


class ProviderAuthenticationError(ProviderError):
    """Raised when the provider rejects credentials or access permissions."""

    default_code = "api_key_or_access_error"


class ProviderRateLimitError(ProviderError):
    """Raised when the provider rejects a request due to quota or rate limits."""

    default_code = "quota_or_rate_limit"


class ProviderUnavailableError(ProviderError):
    """Raised when the upstream provider service is temporarily unavailable."""

    default_code = "service_unavailable"


class ProviderTimeoutError(ProviderError):
    """Raised when a provider request exceeds its configured timeout."""

    default_code = "timeout"


class ProviderNetworkError(ProviderError):
    """Raised when a transport or DNS failure prevents reaching the provider."""

    default_code = "network_error"


class ProviderResponseError(ProviderError):
    """Raised when the provider returns an unexpected status or malformed body."""

    default_code = "invalid_response"


class TextGenerationProvider(Protocol):
    """A provider accepts a prompt and returns generated text."""

    def generate(self, prompt, system_instruction, response_schema=None):
        """Return generated text or raise a ProviderError."""
        ...


def normalize_provider_error(error):
    """Map transport, HTTP, or provider exceptions to a safe ProviderError.

    Never copies raw upstream response bodies, URLs, or credentials into the
    returned exception message.
    """
    if isinstance(error, ProviderError):
        return error
    if isinstance(error, (TimeoutError, SocketTimeout)):
        return ProviderTimeoutError("Provider request timed out.")
    if isinstance(error, HTTPError):
        status_code = getattr(error, "code", None)
        if status_code == 429:
            return ProviderRateLimitError("Provider rate limit or quota exceeded.")
        if status_code in {401, 403}:
            return ProviderAuthenticationError("Provider authentication failed.")
        if isinstance(status_code, int) and 500 <= status_code < 600:
            return ProviderUnavailableError("Provider service is unavailable.")
        code = f"http_{status_code}" if isinstance(status_code, int) else "invalid_response"
        return ProviderResponseError("Provider returned an HTTP error.", code=code)
    if isinstance(error, URLError):
        if isinstance(error.reason, (TimeoutError, SocketTimeout)):
            return ProviderTimeoutError("Provider request timed out.")
        return ProviderNetworkError("Provider network request failed.")
    if isinstance(error, OSError):
        return ProviderNetworkError("Provider network request failed.")
    return ProviderError("Provider request failed.")

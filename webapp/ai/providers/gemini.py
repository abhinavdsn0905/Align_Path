"""Google Gemini Developer API implementation using its JSON REST endpoint."""

import json
import ssl
from urllib.request import Request, urlopen

import certifi

from .base import (
    ProviderConfigurationError,
    ProviderError,
    ProviderResponseError,
    normalize_provider_error,
)


GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1/interactions"

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "assessment_explanation": {"type": "string"},
        "main_gaps": {"type": "array", "items": {"type": "object", "properties": {
            "skill_id": {"type": "string"}, "explanation": {"type": "string"},
        }, "required": ["skill_id", "explanation"]}},
        "recommendations": {"type": "array", "items": {"type": "object", "properties": {
            "skill_id": {"type": "string"}, "recommendation": {"type": "string"},
        }, "required": ["skill_id", "recommendation"]}},
        "resume_suggestions": {"type": "array", "items": {"type": "object", "properties": {
            "skill_id": {"type": "string"}, "suggestion": {"type": "string"},
        }, "required": ["skill_id", "suggestion"]}},
        "roadmap_30_days": {"type": "array", "items": {"type": "object", "properties": {
            "days": {"type": "string"}, "skill_ids": {"type": "array", "items": {"type": "string"}},
            "activity": {"type": "string"},
        }, "required": ["days", "skill_ids", "activity"]}},
        "roadmap_60_days": {"type": "array", "items": {"type": "object", "properties": {
            "days": {"type": "string"}, "skill_ids": {"type": "array", "items": {"type": "string"}},
            "activity": {"type": "string"},
        }, "required": ["days", "skill_ids", "activity"]}},
    },
    "required": ["assessment_explanation", "main_gaps", "recommendations", "resume_suggestions",
                 "roadmap_30_days", "roadmap_60_days"],
}


class GeminiProvider:
    """Send one stateless text request to the Gemini Developer API."""

    def __init__(self, api_key, model, timeout_seconds=25):
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds

    def generate(self, prompt, system_instruction, response_schema=None):
        """Return model text or raise a normalized ProviderError."""
        if not isinstance(self.api_key, str) or not self.api_key.strip():
            raise ProviderConfigurationError(
                "Gemini API key is missing.",
                code="missing_api_key",
            )
        request_body = {
            "model": self.model,
            "input": prompt,
            "system_instruction": system_instruction,
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": response_schema or RESPONSE_SCHEMA,
            },
            "store": False,
        }
        request = Request(
            GEMINI_INTERACTIONS_URL,
            data=json.dumps(request_body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )
        # Use Certifi's CA roots and leave hostname/certificate verification on.
        ssl_context = ssl.create_default_context(cafile=certifi.where())
        try:
            with urlopen(request, timeout=self.timeout_seconds, context=ssl_context) as response:
                interaction = json.loads(response.read().decode("utf-8"))
        except ProviderError:
            raise
        except (json.JSONDecodeError, UnicodeDecodeError, TypeError) as exc:
            raise ProviderResponseError("Provider returned an invalid response.") from None
        except Exception as exc:
            raise normalize_provider_error(exc) from None

        if not isinstance(interaction, dict) or interaction.get("status") != "completed":
            raise ProviderResponseError("Provider did not complete the request.")
        try:
            return interaction_output_text(interaction)
        except ValueError:
            raise ProviderResponseError("Provider returned an invalid response.") from None


def interaction_output_text(interaction):
    """Read text from the documented Interactions REST response structure."""
    for step in reversed(interaction.get("steps", [])):
        if step.get("type") != "model_output":
            continue
        for content in step.get("content", []):
            if content.get("type") == "text" and isinstance(content.get("text"), str):
                return content["text"]
    raise ValueError("Gemini response did not include text")


def assessment_prompt(structured_assessment):
    """Serialize only the privacy-limited assessment structure for Gemini."""
    return json.dumps(structured_assessment, ensure_ascii=False, separators=(",", ":"))

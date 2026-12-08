"""Focused tests for the provider-independent factory and error hierarchy."""

import json
from io import BytesIO
from socket import timeout as SocketTimeout
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.test import SimpleTestCase, override_settings

from assessment import assess_candidate
from skills import extract_job_skills, extract_resume_skills
from webapp.ai.extraction.service import run_shadow_pipeline
from webapp.ai.insights import generate_insights
from webapp.ai.providers import (
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderNetworkError,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    create_provider,
    normalize_provider_error,
)
from webapp.ai.providers.gemini import GeminiProvider


class ProviderFactoryTests(SimpleTestCase):
    @override_settings(
        LLM_PROVIDER="gemini",
        GEMINI_API_KEY="test-key",
        GEMINI_MODEL="gemini-3.8-flash",
        GEMINI_TIMEOUT_SECONDS=19,
    )
    def test_create_provider_builds_default_gemini_adapter(self):
        provider = create_provider()
        self.assertIsInstance(provider, GeminiProvider)
        self.assertEqual(provider.api_key, "test-key")
        self.assertEqual(provider.model, "gemini-3.8-flash")
        self.assertEqual(provider.timeout_seconds, 19)

    @override_settings(
        LLM_PROVIDER=" Gemini ",
        GEMINI_API_KEY=" test-key ",
        GEMINI_MODEL=" gemini-3.8-flash ",
        GEMINI_TIMEOUT_SECONDS=25,
    )
    def test_create_provider_normalizes_whitespace_and_case(self):
        provider = create_provider()
        self.assertIsInstance(provider, GeminiProvider)
        self.assertEqual(provider.api_key, "test-key")
        self.assertEqual(provider.model, "gemini-3.8-flash")

    @override_settings(
        LLM_PROVIDER="gemini",
        LLM_EXTRACTION_PROVIDER="unknown-extractor",
        LLM_INSIGHTS_PROVIDER="gemini",
        GEMINI_API_KEY="test-key",
    )
    def test_purpose_specific_provider_setting_overrides_default(self):
        self.assertIsInstance(create_provider(purpose="insights"), GeminiProvider)
        with self.assertRaises(ProviderConfigurationError) as ctx:
            create_provider(purpose="extraction")
        self.assertEqual(ctx.exception.code, "unknown_provider")

    @override_settings(GEMINI_API_KEY="test-key")
    def test_unknown_and_unimplemented_providers_raise_configuration_error(self):
        for name in ("unknown", "openai", "anthropic"):
            with self.assertRaises(ProviderConfigurationError) as ctx:
                create_provider(provider_name=name)
            self.assertEqual(ctx.exception.code, "unknown_provider")

    @override_settings(LLM_PROVIDER="   ", GEMINI_API_KEY="test-key")
    def test_empty_provider_name_raises_configuration_error(self):
        with self.assertRaises(ProviderConfigurationError) as ctx:
            create_provider()
        self.assertEqual(ctx.exception.code, "invalid_provider")

    @override_settings(LLM_PROVIDER="gemini", GEMINI_API_KEY="   ")
    def test_missing_api_key_raises_configuration_error(self):
        with self.assertRaises(ProviderConfigurationError) as ctx:
            create_provider()
        self.assertEqual(ctx.exception.code, "missing_api_key")

    @override_settings(LLM_PROVIDER="gemini", GEMINI_API_KEY="test-key", GEMINI_MODEL="  ")
    def test_missing_model_raises_configuration_error(self):
        with self.assertRaises(ProviderConfigurationError) as ctx:
            create_provider()
        self.assertEqual(ctx.exception.code, "missing_model")

    @override_settings(LLM_PROVIDER="gemini", GEMINI_API_KEY="test-key")
    def test_invalid_timeout_raises_configuration_error(self):
        for bad_timeout in (0, -5, True, "25"):
            with override_settings(GEMINI_TIMEOUT_SECONDS=bad_timeout):
                with self.assertRaises(ProviderConfigurationError) as ctx:
                    create_provider()
                self.assertEqual(ctx.exception.code, "invalid_timeout")


class ProviderErrorMappingTests(SimpleTestCase):
    def test_normalize_provider_error_maps_all_categories(self):
        cases = (
            (HTTPError("https://secret.invalid", 401, "bad key", None, None), ProviderAuthenticationError, "api_key_or_access_error"),
            (HTTPError("https://secret.invalid", 403, "forbidden", None, None), ProviderAuthenticationError, "api_key_or_access_error"),
            (HTTPError("https://secret.invalid", 429, "quota", None, None), ProviderRateLimitError, "quota_or_rate_limit"),
            (HTTPError("https://secret.invalid", 500, "internal", None, None), ProviderUnavailableError, "service_unavailable"),
            (HTTPError("https://secret.invalid", 503, "down", None, None), ProviderUnavailableError, "service_unavailable"),
            (HTTPError("https://secret.invalid", 400, "bad req", None, None), ProviderResponseError, "http_400"),
            (TimeoutError("raw timeout"), ProviderTimeoutError, "timeout"),
            (SocketTimeout("raw socket timeout"), ProviderTimeoutError, "timeout"),
            (URLError(TimeoutError("wrapped")), ProviderTimeoutError, "timeout"),
            (URLError("dns failure"), ProviderNetworkError, "network_error"),
            (OSError("connection reset"), ProviderNetworkError, "network_error"),
        )
        for raw_error, expected_type, expected_code in cases:
            mapped = normalize_provider_error(raw_error)
            self.assertIsInstance(mapped, expected_type)
            self.assertEqual(mapped.code, expected_code)

    def test_gemini_provider_normalizes_http_network_and_payload_errors_without_leaking(self):
        secret_key = "AIza-FAKE-SECRET-KEY"
        provider = GeminiProvider(secret_key, "gemini-3.8-flash", 10)

        http_err = HTTPError(
            "https://generativelanguage.googleapis.com/v1/interactions?key=" + secret_key,
            403,
            "RAW_UPSTREAM_PAYLOAD_SECRET",
            None,
            BytesIO(b'{"error":"RAW_BODY_SECRET"}'),
        )
        with patch("webapp.ai.providers.gemini.urlopen", side_effect=http_err):
            with self.assertRaises(ProviderAuthenticationError) as ctx:
                provider.generate("prompt", "instruction")
        self.assertEqual(ctx.exception.code, "api_key_or_access_error")
        self.assertNotIn(secret_key, str(ctx.exception))
        self.assertNotIn("RAW_UPSTREAM_PAYLOAD_SECRET", str(ctx.exception))
        self.assertNotIn("RAW_BODY_SECRET", str(ctx.exception))

        with patch("webapp.ai.providers.gemini.urlopen", side_effect=URLError("SENSITIVE_HOST_DETAIL")):
            with self.assertRaises(ProviderNetworkError) as net_ctx:
                provider.generate("prompt", "instruction")
        self.assertEqual(net_ctx.exception.code, "network_error")
        self.assertNotIn("SENSITIVE_HOST_DETAIL", str(net_ctx.exception))

        class BadJsonResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b"not-json"

        with patch("webapp.ai.providers.gemini.urlopen", return_value=BadJsonResponse()):
            with self.assertRaises(ProviderResponseError) as parse_ctx:
                provider.generate("prompt", "instruction")
        self.assertEqual(parse_ctx.exception.code, "invalid_response")

        class IncompleteResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps({"status": "failed"}).encode("utf-8")

        with patch("webapp.ai.providers.gemini.urlopen", return_value=IncompleteResponse()):
            with self.assertRaises(ProviderResponseError) as incomplete_ctx:
                provider.generate("prompt", "instruction")
        self.assertEqual(incomplete_ctx.exception.code, "invalid_response")


class ConsumerProviderFactoryIntegrationTests(SimpleTestCase):
    @override_settings(LLM_PROVIDER="unknown", GEMINI_API_KEY="test-key")
    def test_insights_falls_back_cleanly_for_unknown_provider(self):
        job = extract_job_skills("Required Skills\nPython\n")
        resume = extract_resume_skills("Skills\nSQL\n")
        assessment = assess_candidate(job, resume)

        insights = generate_insights(assessment)

        self.assertEqual(insights["status"], "fallback")
        self.assertIn("unavailable", insights["message"])
        self.assertEqual(insights["content"]["main_gaps"][0]["skill_id"], "python")

    @override_settings(
        LLM_PROVIDER="unknown",
        GEMINI_API_KEY="test-key",
        LLM_EXTRACTION_SHADOW_MODE=True,
    )
    def test_shadow_pipeline_reports_unknown_provider_without_raising(self):
        job = extract_job_skills("Required Skills\nPython\n")
        resume = extract_resume_skills("Skills\nPython\n")

        report = run_shadow_pipeline("Skills\nPython\n", "Required Skills\nPython\n", job, resume)

        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["errors"], [{"source_document": "both", "code": "unknown_provider"}])

    @override_settings(
        LLM_PROVIDER="gemini",
        GEMINI_API_KEY="test-key",
        LLM_EXTRACTION_SHADOW_MODE=True,
    )
    def test_shadow_pipeline_uses_factory_gemini_provider_and_maps_503_unavailable(self):
        job = extract_job_skills("Required Skills\nPython\n")
        resume = extract_resume_skills("Skills\nPython\n")
        unavailable = HTTPError("https://example.invalid", 503, "upstream down", None, None)

        with patch("webapp.ai.providers.gemini.urlopen", side_effect=unavailable):
            report = run_shadow_pipeline("Skills\nPython\n", "Required Skills\nPython\n", job, resume)

        self.assertEqual(report["status"], "failed")
        self.assertEqual(
            report["errors"],
            [
                {"source_document": "resume", "code": "service_unavailable"},
                {"source_document": "job_description", "code": "service_unavailable"},
            ],
        )
        self.assertNotIn("upstream down", repr(report))

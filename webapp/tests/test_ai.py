"""Tests for privacy-safe AI insights and deterministic fallback behavior."""

import json
import os
import ssl
from unittest.mock import patch

import certifi
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from assessment import assess_candidate
from assessment.explanations import explain_assessment
from skills import extract_job_skills, extract_resume_skills
from webapp.ai.insights import (
    build_structured_assessment,
    generate_insights,
)
from webapp.ai.providers.gemini import GeminiProvider
from webapp.session_payloads import assessment_to_payload
from webapp.tests.test_webapp import valid_form_data
from webapp.views import SESSION_RESULT_KEY


def sample_assessment():
    job = extract_job_skills("Required Skills\nPython and SQL are required.\n")
    resume = extract_resume_skills(
        "Skills\nPython\nProjects\nBuilt a private Python example; contact person@example.com.\n"
    )
    return assess_candidate(job, resume)


def successful_response():
    return {
        "assessment_explanation": "Python was detected, while SQL was not detected in the resume text.",
        "main_gaps": [{"skill_id": "sql", "explanation": "SQL was not detected in the resume text."}],
        "recommendations": [{"skill_id": "sql", "recommendation": "Practice a small SQL query task."}],
        "resume_suggestions": [{"skill_id": "python", "suggestion": "Explain your actual Python project contribution and result."}],
        "roadmap_30_days": [{"days": "Days 1-30", "skill_ids": ["sql"], "activity": "Practice basic SQL queries."}],
        "roadmap_60_days": [{"days": "Days 1-60", "skill_ids": ["sql"], "activity": "Complete a small SQL project using data you can explain."}],
    }


class InsightsServiceTests(SimpleTestCase):
    @override_settings(GEMINI_API_KEY="")
    def test_missing_key_uses_deterministic_fallback(self):
        result = generate_insights(sample_assessment())
        self.assertEqual(result["status"], "fallback")
        self.assertIn("deterministic", result["message"])
        self.assertEqual(result["content"]["main_gaps"][0]["skill_id"], "sql")

    @override_settings(GEMINI_API_KEY="test-key")
    def test_successful_provider_response_is_validated(self):
        class Provider:
            def generate(self, prompt, system_instruction):
                assert '"skill":"SQL"' in prompt
                return json.dumps(successful_response())

        result = generate_insights(sample_assessment(), Provider())
        self.assertEqual(result["status"], "generated")
        self.assertEqual(result["content"]["recommendations"][0]["skill_id"], "sql")

    @override_settings(GEMINI_API_KEY="test-key")
    def test_provider_failure_and_timeout_use_fallback(self):
        for error in (RuntimeError("provider unavailable"), TimeoutError("timed out")):
            class FailingProvider:
                def generate(self, prompt, system_instruction):
                    raise error

            result = generate_insights(sample_assessment(), FailingProvider())
            self.assertEqual(result["status"], "fallback")

    @override_settings(GEMINI_API_KEY="test-key")
    def test_malformed_or_unsupported_response_uses_fallback(self):
        for response in ("not json", json.dumps({**successful_response(), "coverage": 100}),
                         json.dumps({**successful_response(), "recommendations": [
                             {"skill_id": "invented", "recommendation": "Learn this."}
                         ]})):
            class MalformedProvider:
                def generate(self, prompt, system_instruction):
                    return response

            self.assertEqual(generate_insights(sample_assessment(), MalformedProvider())["status"], "fallback")

    def test_provider_prompt_excludes_source_text_excerpts_names_and_unknown_phrases(self):
        result = sample_assessment()
        structured = build_structured_assessment(result)
        prompt = json.dumps(structured)
        for private_value in ("person@example.com", "private Python example", "contact person"):
            self.assertNotIn(private_value, prompt)
        self.assertIn("projects", prompt.lower())
        self.assertNotIn('"context":', prompt.lower())

    @override_settings(GEMINI_API_KEY="test-key")
    def test_generated_insights_do_not_change_authoritative_assessment(self):
        result = sample_assessment()
        before = assessment_to_payload(result, explain_assessment(result))

        class Provider:
            def generate(self, prompt, system_instruction):
                return json.dumps(successful_response())

        generate_insights(result, Provider())
        after = assessment_to_payload(result, explain_assessment(result))
        self.assertEqual(before, after)
        self.assertEqual(result.coverage.matched_count, 1)
        self.assertEqual([item.skill_id for item in result.required.missing], ["sql"])

    def test_gemini_rest_request_is_stateless_and_contains_only_structured_input(self):
        result = sample_assessment()
        prompt = json.dumps(build_structured_assessment(result))

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({
                    "status": "completed",
                    "steps": [{"type": "model_output", "content": [{"type": "text", "text": "{}"}]}],
                }).encode()

        captured = {}

        def fake_urlopen(request, timeout, context):
            captured["url"] = request.full_url
            captured["headers"] = dict(request.header_items())
            captured["body"] = json.loads(request.data)
            captured["timeout"] = timeout
            captured["context"] = context
            return Response()

        provider = GeminiProvider("test-key", "gemini-3.8-flash", 17)
        ca_bundle = certifi.where()
        with patch("webapp.ai.providers.gemini.ssl.create_default_context", wraps=ssl.create_default_context) as context_factory, patch("webapp.ai.providers.gemini.urlopen", fake_urlopen):
            provider.generate(prompt, "system instruction")
        context_factory.assert_called_once_with(cafile=ca_bundle)
        self.assertTrue(os.path.isfile(ca_bundle))
        self.assertTrue(captured["url"].endswith("/v1/interactions"))
        self.assertEqual(captured["timeout"], 17)
        self.assertEqual(captured["context"].verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(captured["context"].check_hostname)
        self.assertGreater(captured["context"].cert_store_stats()["x509_ca"], 0)
        self.assertFalse(captured["body"]["store"])
        self.assertEqual(captured["headers"]["X-goog-api-key"], "test-key")
        self.assertNotIn("private Python example", captured["body"]["input"])
        self.assertNotIn("person@example.com", captured["body"]["input"])

    @override_settings(GEMINI_API_KEY="")
    def test_deterministic_fallback_roadmaps_span_full_30_and_60_day_windows(self):
        from webapp.ai.insights import deterministic_fallback

        for gap_count in (1, 2, 3, 4, 5):
            structured = {
                "required_skills": [
                    {"skill_id": f"skill-{i}", "skill": f"Skill {i}", "state": "not_detected", "resume_evidence": []}
                    for i in range(gap_count)
                ],
                "preferred_skills": [],
                "contextual_skill_names": [],
                "additional_resume_skills": [],
            }
            plan = deterministic_fallback(structured)
            self.assertTrue(plan["roadmap_30_days"][0]["days"].startswith("Days 1-"))
            self.assertTrue(plan["roadmap_30_days"][-1]["days"].endswith("-30"))
            self.assertTrue(plan["roadmap_60_days"][0]["days"].startswith("Days 31-"))
            self.assertTrue(plan["roadmap_60_days"][-1]["days"].endswith("-60"))

    @override_settings(GEMINI_API_KEY="")
    def test_tailored_fallback_uses_role_existing_projects_and_non_generic_tasks(self):
        job = extract_job_skills("Required Skills\nPython, SQL, Communication Skills\n")
        resume = extract_resume_skills("Projects\nBuilt a Python backend service.\n")
        assessment = assess_candidate(job, resume)

        insights = generate_insights(assessment, job_title="Python Backend Developer")
        content = insights["content"]

        self.assertIn("Python Backend Developer", content["assessment_explanation"])
        rec_by_id = {item["skill_id"]: item["recommendation"] for item in content["recommendations"]}
        self.assertIn("Schema design", rec_by_id["sql"])
        self.assertIn("Outcome:", rec_by_id["sql"])
        self.assertIn("Python", rec_by_id["sql"])
        self.assertIn("technical documentation", rec_by_id["communication"].lower())
        self.assertIn("project presentations", rec_by_id["communication"].lower())
        self.assertNotIn("Python", rec_by_id["communication"])

    @override_settings(GEMINI_API_KEY="")
    def test_soft_skill_recommendations_and_progressive_60_day_roadmap(self):
        job = extract_job_skills(
            "Required Skills\nSQL, Communication Skills, Attention to Detail\n"
        )
        resume = extract_resume_skills("Projects\nBuilt a C++ tool.\n")
        assessment = assess_candidate(job, resume)
        content = generate_insights(assessment, job_title="Full Stack Python Developer")["content"]
        rec_by_id = {item["skill_id"]: item["recommendation"] for item in content["recommendations"]}

        self.assertIn("documentation", rec_by_id["communication"].lower())
        self.assertIn("presentations", rec_by_id["communication"].lower())
        self.assertNotIn("C++", rec_by_id["communication"])
        self.assertIn("validation", rec_by_id["attention-to-detail"].lower())
        self.assertIn("edge-case", rec_by_id["attention-to-detail"].lower())
        self.assertNotIn("C++", rec_by_id["attention-to-detail"])

        for r30, r60 in zip(content["roadmap_30_days"], content["roadmap_60_days"]):
            self.assertNotEqual(r30["activity"], r60["activity"])
            self.assertIn("Build on Days 1-30", r60["activity"])


class AIResultPageTests(TestCase):
    @override_settings(GEMINI_API_KEY="")
    def test_ai_fallback_is_displayed_separately_from_official_results(self):
        data, files = valid_form_data()
        response = self.client.post(reverse("webapp:new_assessment"), {**data, **files})
        self.assertEqual(response.status_code, 302)
        session_result = self.client.session[SESSION_RESULT_KEY]
        self.assertEqual(session_result["ai_insights"]["status"], "fallback")
        response = self.client.get(reverse("webapp:results"))
        self.assertContains(response, "Deterministic gap-based guidance")
        self.assertContains(response, "30-day learning roadmap")
        self.assertContains(response, "60-day learning roadmap")
        self.assertContains(response, "does not verify proficiency")
        self.assertEqual(session_result["coverage"], self.client.session[SESSION_RESULT_KEY]["coverage"])

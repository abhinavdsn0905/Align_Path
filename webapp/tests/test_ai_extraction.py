"""Synthetic and mocked tests for the separate Gemini shadow extractor."""

import json
from urllib.error import HTTPError
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from assessment import assess_candidate
from skills import extract_job_skills, extract_resume_skills
from webapp.ai.extraction.privacy import redact_personal_information
from webapp.ai.extraction.service import run_shadow_pipeline, shadow_session_summary
from webapp.ai.extraction.validation import validate_cv_response, validate_jd_response
from webapp.ai.providers.gemini import GeminiProvider
from webapp.session_payloads import assessment_to_payload
from webapp.tests.helpers import make_docx
from webapp.tests.test_webapp import job_text, resume_text
from webapp.views import SESSION_RESULT_KEY, SHADOW_RESULT_KEY
from django.core.files.uploadedfile import SimpleUploadedFile


CV_TEXT = (
    "Name: Alex Example\nEmail: alex@example.test\n"
    "Skills\nPython, Django, HTML, CSS, HTMX and GraphQL\n"
    "Projects\nBuilt a Flask API integration with Python.\n"
    "Training\nPracticed FastAPI in guided exercises.\n"
    "Certifications\nAWS Certified Cloud Practitioner\n"
    "Other Skills\nGo is listed without programming context.\n"
)
JD_TEXT = (
    "Required Qualifications\nPython and Django are required.\n"
    "Preferred Skills\nFastAPI is preferred.\n"
    "Responsibilities\nUse Flask to build pages with HTML, CSS, and GraphQL. Teamwork with product teams.\n"
    "Education\nBachelor's degree in a related field.\n"
    "Experience\nTwo years of software development experience.\n"
    "Certifications\nIndustry safety certification preferred.\n"
    "Eligibility\nMust be authorized to work locally.\n"
    "Other Criteria\nLLM APIs are mentioned for review.\n"
    "ML is an asset but the context is limited.\n"
)


def source_record(text, phrase, heading="", occurrence_start=0, **extra):
    """Create exact source offsets/excerpts for trusted synthetic fixtures."""
    start = text.index(phrase, occurrence_start)
    end = start + len(phrase)
    excerpt_start = text.rfind("\n", 0, start) + 1
    excerpt_end = text.find("\n", end)
    if excerpt_end == -1:
        excerpt_end = len(text)
    record = {
        "phrase": phrase,
        "start": start,
        "end": end,
        "evidence_excerpt": text[excerpt_start:excerpt_end],
        "excerpt_start": excerpt_start,
        "excerpt_end": excerpt_end,
        "section_heading": heading,
    }
    record.update(extra)
    return record


def cv_response(text=CV_TEXT):
    skills = []
    for phrase, heading, category, evidence_type, skill_id in (
        ("Python", "Skills", "skills_list", "listed_only", "python"),
        ("Django", "Skills", "skills_list", "listed_only", "django"),
        ("HTML", "Skills", "skills_list", "listed_only", "html"),
        ("CSS", "Skills", "skills_list", "listed_only", "css"),
        ("HTMX", "Skills", "skills_list", "listed_only", ""),
        ("GraphQL", "Skills", "skills_list", "listed_only", ""),
        ("Flask", "Projects", "projects", "project_context", "flask"),
        ("FastAPI", "Training", "training", "training_context", "fastapi"),
        ("AWS", "Certifications", "certifications", "certification_mention", "aws"),
    ):
        skills.append(source_record(
            text, phrase, heading,
            canonical_skill_id=skill_id,
            skill_category="technical",
            evidence_category=category,
            evidence_type=evidence_type,
        ))
    unknown = source_record(text, "API integration", "Projects")
    return {
        "skills": skills,
        "ambiguous_candidates": [source_record(text, "Go", "Other Skills")],
        "unrecognized_candidates": [unknown],
    }


def jd_response(text=JD_TEXT):
    requirements = []
    for phrase, heading, class_name, skill_id in (
        ("Python", "Required Qualifications", "Required", "python"),
        ("Django", "Required Qualifications", "Required", "django"),
        ("FastAPI", "Preferred Skills", "Preferred", "fastapi"),
        ("Flask", "Responsibilities", "Contextual/Uncertain", "flask"),
        ("HTML", "Responsibilities", "Contextual/Uncertain", "html"),
        ("CSS", "Responsibilities", "Contextual/Uncertain", "css"),
        ("GraphQL", "Responsibilities", "Contextual/Uncertain", ""),
    ):
        requirements.append(source_record(
            text, phrase, heading,
            canonical_skill_id=skill_id,
            skill_category="technical",
            requirement_class=class_name,
        ))
    requirements.append(source_record(
        text, "Teamwork", "Responsibilities",
        canonical_skill_id="teamwork",
        skill_category="soft",
        requirement_class="Contextual/Uncertain",
    ))
    criteria = [
        source_record(
            text, "Bachelor's degree in a related field", "Education",
            criterion_type="education_requirement",
        ),
        source_record(
            text, "Two years of software development experience", "Experience",
            criterion_type="experience_requirement",
        ),
        source_record(
            text, "Industry safety certification preferred", "Certifications",
            criterion_type="certification_requirement",
        ),
        source_record(
            text, "Must be authorized to work locally", "Eligibility",
            criterion_type="eligibility_requirement",
        ),
    ]
    return {
        "requirements": requirements,
        "other_criteria": criteria,
        "ambiguous_candidates": [
            source_record(text, "ML", "Other Criteria", occurrence_start=text.rfind("ML"))
        ],
        "unrecognized_candidates": [source_record(text, "LLM APIs", "Other Criteria")],
    }


def build_deterministic_pair():
    job = extract_job_skills(JD_TEXT)
    resume = extract_resume_skills(CV_TEXT)
    return job, resume, assess_candidate(job, resume)


class ShadowExtractionValidationTests(SimpleTestCase):
    def test_cv_records_validate_provenance_and_keep_unknown_phrases_for_review(self):
        validated = validate_cv_response(json.dumps(cv_response()), CV_TEXT)
        skill_ids = {item["canonical_skill_id"] for item in validated["skills"]}

        self.assertEqual(skill_ids, {"python", "django", "html", "css", "flask", "fastapi", "aws"})
        self.assertEqual(
            {item["evidence_type"] for item in validated["skills"]},
            {"listed_only", "project_context", "training_context", "certification_mention"},
        )
        self.assertTrue(all(CV_TEXT[item["start"]:item["end"]] == item["phrase"] for item in validated["skills"]))
        self.assertEqual({item["source_document"] for item in validated["skills"]}, {"resume"})
        self.assertEqual(len({item["candidate_id"] for item in validated["skills"]}), len(validated["skills"]))
        self.assertEqual(len(validated["review_candidates"]), 4)
        self.assertTrue(any(item["phrase"] == "Go" for item in validated["review_candidates"]))
        self.assertEqual(validated["validation_failures"], [])

    def test_jd_extracts_classes_and_non_skill_criteria(self):
        validated = validate_jd_response(json.dumps(jd_response()), JD_TEXT)
        classes = {
            item["canonical_skill_id"]: item["requirement_class"]
            for item in validated["requirements"] if item["canonical_skill_id"]
        }

        self.assertEqual(classes["python"], "Required")
        self.assertEqual(classes["django"], "Required")
        self.assertEqual(classes["fastapi"], "Preferred")
        self.assertEqual(classes["flask"], "Contextual/Uncertain")
        self.assertEqual(classes["teamwork"], "Contextual/Uncertain")
        self.assertEqual(
            {item["criterion_type"] for item in validated["other_criteria"]},
            {
                "education_requirement",
                "experience_requirement",
                "certification_requirement",
                "eligibility_requirement",
            },
        )
        self.assertEqual(len(validated["review_candidates"]), 3)
        self.assertTrue(any(item["phrase"] == "ML" for item in validated["review_candidates"]))

    def test_contextual_ml_and_dsa_map_only_through_approved_aliases(self):
        text = "Skills\ncore ML concepts, core data structures/algorithms\n"
        ml = source_record(
            text, "ML", "Skills", canonical_skill_id="machine-learning",
            skill_category="technical",
            evidence_category="skills_list", evidence_type="listed_only",
        )
        dsa = source_record(
            text, "core data structures/algorithms", "Skills", canonical_skill_id="data-structures-algorithms",
            skill_category="technical",
            evidence_category="skills_list", evidence_type="listed_only",
        )
        raw = {"skills": [ml, dsa], "ambiguous_candidates": [], "unrecognized_candidates": []}
        result = validate_cv_response(json.dumps(raw), text)

        self.assertEqual(
            {item["canonical_skill_id"] for item in result["skills"]},
            {"machine-learning", "data-structures-algorithms"},
        )

    def test_invalid_excerpt_and_wrong_canonical_mapping_are_quarantined(self):
        text = "Skills\nPython and Django\n"
        wrong_id = source_record(
            text, "Python", "Skills", canonical_skill_id="django",
            skill_category="technical",
            evidence_category="skills_list", evidence_type="listed_only",
        )
        bad_excerpt = source_record(
            text, "Django", "Skills", canonical_skill_id="django",
            skill_category="technical",
            evidence_category="skills_list", evidence_type="listed_only",
        )
        bad_excerpt["evidence_excerpt"] = "I used Django at a company."
        raw = {"skills": [wrong_id, bad_excerpt], "ambiguous_candidates": [], "unrecognized_candidates": []}

        result = validate_cv_response(json.dumps(raw), text)

        self.assertEqual(result["skills"], [])
        self.assertEqual(
            {failure["reason"] for failure in result["validation_failures"]},
            {"canonical_id_not_supported_by_vocabulary_match", "excerpt_not_in_source"},
        )

    def test_wrong_but_previously_seen_heading_is_rejected_as_provenance_mismatch(self):
        text = "Education\nBachelor's degree\nProjects\nBuilt a Django application.\n"
        record = source_record(
            text, "Django", "Education", canonical_skill_id="django",
            skill_category="technical",
            evidence_category="projects", evidence_type="project_context",
        )
        raw = {"skills": [record], "ambiguous_candidates": [], "unrecognized_candidates": []}

        result = validate_cv_response(json.dumps(raw), text)

        self.assertEqual(result["skills"], [])
        self.assertEqual(
            result["validation_failures"][0]["reason"],
            "section_heading_mismatch",
        )
        self.assertEqual(result["validation_failures"][0]["source_document"], "resume")

    def test_duplicate_conflicting_source_records_are_quarantined(self):
        text = "Required Skills\nPython is required.\n"
        python = source_record(
            text, "Python", "Required Skills", canonical_skill_id="python",
            skill_category="technical",
            requirement_class="Required",
        )
        conflict = dict(python, requirement_class="Preferred")
        raw = {
            "requirements": [python, conflict], "other_criteria": [],
            "ambiguous_candidates": [], "unrecognized_candidates": [],
        }

        result = validate_jd_response(json.dumps(raw), text)

        self.assertEqual(result["requirements"], [])
        self.assertEqual(
            [failure["reason"] for failure in result["validation_failures"]],
            ["duplicate_or_conflicting_span", "duplicate_or_conflicting_span"],
        )

    def test_malformed_output_and_invalid_classification_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "malformed_json"):
            validate_cv_response("not JSON", CV_TEXT)
        record = source_record(
            JD_TEXT, "Python", "Required Qualifications", canonical_skill_id="python",
            skill_category="technical",
            requirement_class="Likely Required",
        )
        raw = {
            "requirements": [record], "other_criteria": [],
            "ambiguous_candidates": [], "unrecognized_candidates": [],
        }
        with self.assertRaisesRegex(ValueError, "unexpected_response_structure"):
            validate_jd_response(json.dumps({**raw, "unexpected": True}), JD_TEXT)
        raw["requirements"][0]["requirement_class"] = "Contextual/Uncertain"
        self.assertEqual(len(validate_jd_response(json.dumps(raw), JD_TEXT)["requirements"]), 1)


class ShadowPipelineTests(SimpleTestCase):
    def test_shadow_pipeline_comparison_never_changes_official_result(self):
        job, resume, official = build_deterministic_pair()
        official_payload_before = assessment_to_payload(official, [])

        class Provider:
            def __init__(self):
                self.calls = []

            def generate(self, prompt, system_instruction, response_schema=None):
                self.calls.append((prompt, response_schema))
                document_text = json.loads(prompt)["document_text"]
                if len(self.calls) == 1:
                    return json.dumps(cv_response(document_text))
                return json.dumps(jd_response(document_text))

        provider = Provider()
        with override_settings(GEMINI_API_KEY="test-key", LLM_EXTRACTION_SHADOW_MODE=True):
            report = run_shadow_pipeline(CV_TEXT, JD_TEXT, job, resume, provider)

        self.assertEqual(report["cv"]["validation_failures"], [])
        self.assertEqual(report["status"], "completed", report["errors"])
        self.assertEqual(len(provider.calls), 2)
        self.assertEqual(report["comparison"]["resume_skills"]["both"], ["aws", "css", "django", "fastapi", "flask", "html", "python"])
        self.assertEqual(assessment_to_payload(official, []), official_payload_before)
        self.assertNotIn("coverage", report)

    def test_redacted_documents_are_sent_and_personal_values_are_not(self):
        raw_resume = (
            "Name: A Candidate\nEmail: candidate@example.test\n"
            "Phone: +1 555 123 4567\nExperience\n2018 - 2023: Python development\nSkills\nPython\n"
        )
        redacted = redact_personal_information(raw_resume)
        self.assertNotIn("candidate@example.test", redacted)
        self.assertNotIn("555 123 4567", redacted)
        self.assertNotIn("Name: A Candidate", redacted)
        self.assertIn("2018 - 2023", redacted)
        self.assertIn("Skills", redacted)

        job, resume, _official = build_deterministic_pair()
        class Provider:
            def __init__(self):
                self.prompts = []

            def generate(self, prompt, system_instruction, response_schema=None):
                self.prompts.append(prompt)
                return "{}"

        provider = Provider()
        with override_settings(GEMINI_API_KEY="test-key", LLM_EXTRACTION_SHADOW_MODE=True):
            run_shadow_pipeline(raw_resume, "Python", job, resume, provider)
        self.assertEqual(len(provider.prompts), 2)
        self.assertNotIn("candidate@example.test", provider.prompts[0])

    def test_missing_key_timeout_and_malformed_response_are_reported_without_retries(self):
        job, resume, _official = build_deterministic_pair()
        with override_settings(GEMINI_API_KEY="", LLM_EXTRACTION_SHADOW_MODE=True):
            missing_key = run_shadow_pipeline(CV_TEXT, JD_TEXT, job, resume)
        self.assertEqual(missing_key["errors"][0]["code"], "missing_api_key")

        class TimeoutProvider:
            def __init__(self):
                self.calls = 0

            def generate(self, prompt, system_instruction, response_schema=None):
                self.calls += 1
                raise TimeoutError("timed out; response must not be logged")

        provider = TimeoutProvider()
        with override_settings(GEMINI_API_KEY="test-key", LLM_EXTRACTION_SHADOW_MODE=True):
            timed_out = run_shadow_pipeline(CV_TEXT, JD_TEXT, job, resume, provider)
        self.assertEqual(provider.calls, 2)
        self.assertEqual([item["code"] for item in timed_out["errors"]], ["timeout", "timeout"])
        self.assertNotIn("timed out", repr(timed_out))

        class QuotaProvider:
            def generate(self, prompt, system_instruction, response_schema=None):
                raise HTTPError("https://example.invalid", 429, "sensitive quota detail", None, None)

        with override_settings(GEMINI_API_KEY="test-key", LLM_EXTRACTION_SHADOW_MODE=True):
            quota = run_shadow_pipeline(CV_TEXT, JD_TEXT, job, resume, QuotaProvider())
        self.assertEqual([item["code"] for item in quota["errors"]], ["quota_or_rate_limit"] * 2)
        self.assertNotIn("sensitive quota detail", repr(quota))

        class MalformedProvider:
            def generate(self, prompt, system_instruction, response_schema=None):
                return "not JSON"

        with override_settings(GEMINI_API_KEY="test-key", LLM_EXTRACTION_SHADOW_MODE=True):
            malformed = run_shadow_pipeline(CV_TEXT, JD_TEXT, job, resume, MalformedProvider())
        self.assertEqual([item["code"] for item in malformed["errors"]], ["validation_error", "validation_error"])

    def test_session_summary_does_not_store_excerpts_or_review_phrases(self):
        report = {
            "status": "completed", "errors": [],
            "cv": {"validation_failures": [], "review_candidates": [{"phrase": "PRIVATE PHRASE"}]},
            "job_description": {"validation_failures": [], "review_candidates": []},
            "ambiguous_candidates": {"resume": ["PRIVATE PHRASE"], "job_description": []},
            "comparison": {
                "resume_skills": {"both": ["python"], "deterministic_only": [], "llm_only": []},
                "job_skills": {"both": [], "deterministic_only": [], "llm_only": []},
                "requirement_class_disagreements": [], "evidence_section_disagreements": [],
            },
        }
        summary = shadow_session_summary(report)
        self.assertNotIn("PRIVATE PHRASE", repr(summary))
        self.assertNotIn("evidence_excerpt", repr(summary))


class RoleScenarioFixtureTests(SimpleTestCase):
    def test_full_stack_python_developer_fixture_keeps_frameworks_and_unknown_markup(self):
        cv = validate_cv_response(json.dumps(cv_response()), CV_TEXT)
        jd = validate_jd_response(json.dumps(jd_response()), JD_TEXT)

        cv_ids = {item["canonical_skill_id"] for item in cv["skills"]}
        jd_ids = {item["canonical_skill_id"] for item in jd["requirements"]}
        self.assertTrue({"python", "django", "flask", "fastapi", "html", "css"}.issubset(cv_ids | jd_ids))
        self.assertTrue(any(item["phrase"] == "HTMX" for item in cv["review_candidates"]))
        self.assertTrue(any(item["phrase"] == "GraphQL" for item in jd["review_candidates"]))

    def test_ml_engineer_fixture_preserves_math_dsa_ml_and_basic_exposure(self):
        resume_text = (
            "Skills\nPython, SQL, scikit-learn\n"
            "Projects\nBuilt an ML classification model with Python and scikit-learn.\n"
        )
        job_text_value = (
            "Solid proficiency in Python and core data structures/algorithms.\n"
            "Working knowledge of SQL.\n"
            "Strong grasp of statistics, probability, linear algebra and core ML concepts.\n"
            "Hands-on familiarity with scikit-learn and at least one deep learning framework.\n"
            "Basic exposure to Docker and cloud platforms.\n"
        )
        cv_skills = []
        for phrase in ("Python", "SQL", "scikit-learn"):
            cv_skills.append(source_record(
                resume_text, phrase, "Skills", canonical_skill_id={
                    "Python": "python", "SQL": "sql", "scikit-learn": "scikit-learn",
                }[phrase], skill_category="technical",
                evidence_category="skills_list", evidence_type="listed_only",
            ))
        cv_json = json.dumps({"skills": cv_skills, "ambiguous_candidates": [], "unrecognized_candidates": []})
        job_rows = []
        skill_ids = {
            "Python": "python", "core data structures/algorithms": "data-structures-algorithms",
            "SQL": "sql", "statistics": "statistics", "probability": "probability",
            "linear algebra": "linear-algebra", "ML": "machine-learning",
            "scikit-learn": "scikit-learn", "deep learning": "deep-learning",
            "Docker": "docker", "cloud platforms": "cloud-computing",
        }
        for phrase, skill_id in skill_ids.items():
            class_name = "Contextual/Uncertain" if phrase in {"Docker", "cloud platforms"} else "Required"
            job_rows.append(source_record(
                job_text_value, phrase, "", canonical_skill_id=skill_id,
                skill_category="technical",
                requirement_class=class_name,
            ))
        jd_json = json.dumps({
            "requirements": job_rows, "other_criteria": [],
            "ambiguous_candidates": [], "unrecognized_candidates": [],
        })

        cv = validate_cv_response(cv_json, resume_text)
        jd = validate_jd_response(jd_json, job_text_value)
        classes = {item["canonical_skill_id"]: item["requirement_class"] for item in jd["requirements"]}

        self.assertEqual({item["canonical_skill_id"] for item in cv["skills"]}, {"python", "sql", "scikit-learn"})
        self.assertEqual(classes["machine-learning"], "Required")
        self.assertEqual(classes["data-structures-algorithms"], "Required")
        self.assertEqual(classes["docker"], "Contextual/Uncertain")
        self.assertEqual(classes["cloud-computing"], "Contextual/Uncertain")
        self.assertEqual(jd["validation_failures"], [])


class GeminiExtractionSchemaTests(SimpleTestCase):
    def test_gemini_provider_uses_pipeline_specific_response_schema(self):
        schema = {"type": "object", "properties": {"skills": {"type": "array"}}}

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps({
                    "status": "completed",
                    "steps": [{"type": "model_output", "content": [{"type": "text", "text": "{}"}]}],
                }).encode("utf-8")

        with patch("webapp.ai.providers.gemini.urlopen", return_value=Response()) as open_url:
            GeminiProvider("test-only-key", "test-model").generate("prompt", "instruction", schema)

        request = open_url.call_args.args[0]
        sent = json.loads(request.data.decode("utf-8"))
        self.assertEqual(sent["response_format"]["schema"], schema)
        self.assertEqual(sent["store"], False)


class ShadowConsentViewTests(TestCase):
    def setUp(self):
        self.data = {"job_title": "Developer", "job_description_text": job_text()}
        self.files = {"resume_file": SimpleUploadedFile("resume.docx", make_docx(resume_text()))}

    @override_settings(GEMINI_API_KEY="", LLM_EXTRACTION_ENABLED=True)
    def test_form_discloses_and_requires_explicit_document_text_consent(self):
        response = self.client.get(reverse("webapp:new_assessment"))
        self.assertContains(response, "redacted resume and job-description text will be sent to Google Gemini")
        self.assertContains(response, "I consent to sending the redacted document text")

    @override_settings(GEMINI_API_KEY="", LLM_EXTRACTION_ENABLED=True, LLM_EXTRACTION_SHADOW_MODE=True)
    @patch("webapp.views.analyze_submission_with_shadow")
    def test_without_consent_only_deterministic_workflow_runs(self, shadow_workflow):
        response = self.client.post(reverse("webapp:new_assessment"), {**self.data, **self.files})
        self.assertEqual(response.status_code, 302)
        shadow_workflow.assert_not_called()
        payload = self.client.session[SESSION_RESULT_KEY]
        self.assertIn("coverage", payload)
        self.assertNotIn(SHADOW_RESULT_KEY, self.client.session)

    @override_settings(GEMINI_API_KEY="", LLM_EXTRACTION_ENABLED=True, LLM_EXTRACTION_SHADOW_MODE=True)
    @patch("webapp.views.analyze_submission_with_shadow")
    def test_consent_stores_shadow_separately_without_overwriting_official_assessment(self, shadow_workflow):
        from assessment.explanations import explain_assessment
        from webapp.views import analyze_submission

        # Use a deterministic result from the ordinary workflow as the mocked pair.
        result, explanations = analyze_submission(
            SimpleUploadedFile("resume.docx", make_docx(resume_text())), job_text()
        )
        shadow = {
            "status": "completed", "errors": [],
            "cv": {"validation_failures": []}, "job_description": {"validation_failures": []},
            "ambiguous_candidates": {"resume": [], "job_description": []},
            "comparison": {
                "resume_skills": {"both": ["python"], "deterministic_only": [], "llm_only": []},
                "job_skills": {"both": ["python"], "deterministic_only": [], "llm_only": []},
                "requirement_class_disagreements": [], "evidence_section_disagreements": [],
            },
        }
        shadow_workflow.return_value = (result, explanations, shadow)
        files = {"resume_file": SimpleUploadedFile("resume.docx", make_docx(resume_text()))}

        response = self.client.post(
            reverse("webapp:new_assessment"),
            {**self.data, "llm_extraction_consent": "on", **files},
        )

        self.assertEqual(response.status_code, 302)
        shadow_workflow.assert_called_once()
        payload = self.client.session[SESSION_RESULT_KEY]
        self.assertEqual(payload["coverage"], {
            "status": result.coverage.status,
            "matched_count": result.coverage.matched_count,
            "required_count": result.coverage.required_count,
            "percentage": result.coverage.percentage,
            "unavailable_reason": result.coverage.unavailable_reason,
        })
        self.assertIn(SHADOW_RESULT_KEY, self.client.session)
        self.assertContains(self.client.get(reverse("webapp:results")), "LLM extraction shadow comparison")

    def test_validator_realigns_minor_offset_drift_and_rejects_ungrounded_ambiguous_terms(self):
        text = "Experience\nCollaborated with the Go team.\nBuilt a Python 3.11 service.\n"
        python_rec = source_record(
            text, "Python 3.11", "Experience", canonical_skill_id="python",
            skill_category="technical",
            evidence_category="experience", evidence_type="experience_context",
        )
        # Simulate minor LLM offset drift while excerpt and phrase remain verbatim.
        python_rec["start"] += 2
        python_rec["end"] += 2
        go_rec = source_record(
            text, "Go", "Experience", canonical_skill_id="go-language",
            skill_category="technical",
            evidence_category="experience", evidence_type="experience_context",
        )
        raw = {"skills": [python_rec, go_rec], "ambiguous_candidates": [], "unrecognized_candidates": []}
        validated = validate_cv_response(json.dumps(raw), text)

        self.assertEqual([item["canonical_skill_id"] for item in validated["skills"]], ["python"])
        self.assertEqual(text[validated["skills"][0]["start"]:validated["skills"][0]["end"]], "Python 3.11")
        self.assertEqual([item["phrase"] for item in validated["review_candidates"]], ["Go"])

    def test_shadow_comparison_normalizes_sections_and_evaluates_benchmark(self):
        from django.core.management import call_command
        from io import StringIO
        from webapp.ai.extraction.shadow import compare_shadow_results

        cv = "Work Experience\nBuilt Python APIs.\nTeamwork in agile sprints.\n"
        jd = "Required Skills\nPython\nTeamwork\n"
        det_job = extract_job_skills(jd)
        det_cv = extract_resume_skills(cv)
        llm_cv = validate_cv_response(json.dumps({
            "skills": [
                source_record(
                    cv, "Python", "Work Experience", canonical_skill_id="python",
                    skill_category="technical",
                    evidence_category="experience", evidence_type="experience_context",
                ),
                source_record(
                    cv, "Teamwork", "Work Experience", canonical_skill_id="teamwork",
                    skill_category="soft",
                    evidence_category="experience", evidence_type="experience_context",
                ),
            ],
            "ambiguous_candidates": [], "unrecognized_candidates": [],
        }), cv)
        llm_jd = validate_jd_response(json.dumps({
            "requirements": [
                source_record(
                    jd, "Python", "Required Skills", canonical_skill_id="python",
                    skill_category="technical", requirement_class="Required",
                ),
                source_record(
                    jd, "Teamwork", "Required Skills", canonical_skill_id="teamwork",
                    skill_category="soft", requirement_class="Required",
                ),
            ],
            "other_criteria": [], "ambiguous_candidates": [], "unrecognized_candidates": [],
        }), jd)

        diff = compare_shadow_results(det_job, det_cv, llm_jd, llm_cv)
        self.assertEqual(diff["evidence_section_disagreements"], [])
        self.assertEqual(diff["assessment_diff"]["shadow_required_coverage"]["percentage"], 100.0)
        self.assertEqual(diff["assessment_diff"]["shadow_soft_coverage"]["percentage"], 100.0)

        out = StringIO()
        call_command("evaluate_extraction", "--dataset", "benchmark", stdout=out)
        bench = json.loads(out.getvalue())
        self.assertEqual(bench["pair_count"], 2)
        self.assertGreaterEqual(bench["deterministic"]["cv_skills"]["f1"], 0.95)
        self.assertGreaterEqual(bench["deterministic"]["jd_skills"]["f1"], 0.95)

    def test_validator_rejects_conflicting_technical_vs_soft_category(self):
        text = "Skills\nDjango, Communication Skills\n"
        bad_soft = source_record(
            text, "Django", "Skills", canonical_skill_id="django",
            skill_category="soft",
            evidence_category="skills_list", evidence_type="listed_only",
        )
        bad_tech = source_record(
            text, "Communication Skills", "Skills", canonical_skill_id="communication",
            skill_category="technical",
            evidence_category="skills_list", evidence_type="listed_only",
        )
        raw = {"skills": [bad_soft, bad_tech], "ambiguous_candidates": [], "unrecognized_candidates": []}
        result = validate_cv_response(json.dumps(raw), text)

        self.assertEqual(result["skills"], [])
        self.assertEqual(
            [item["reason"] for item in result["validation_failures"]],
            ["conflicting_skill_category", "conflicting_skill_category"],
        )


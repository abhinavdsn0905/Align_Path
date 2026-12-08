"""Run the LLM extractor as an optional, non-authoritative shadow pipeline."""

from django.conf import settings

from webapp.ai.providers import (
    ProviderConfigurationError,
    create_provider,
    normalize_provider_error,
)

from .cv import extract_cv_with_llm
from .jd import extract_jd_with_llm
from .privacy import redact_personal_information
from .shadow import compare_shadow_results
from .validation import validate_cv_response, validate_jd_response


def run_shadow_pipeline(resume_text, job_text, deterministic_job, deterministic_resume, provider=None):
    """Extract redacted documents, validate records, and compare with Phase 3.

    This function never calls the Phase 4 matcher and never mutates its result.
    Provider failures are returned as short codes and no exception details are
    logged or copied into the result.
    """
    if not getattr(settings, "LLM_EXTRACTION_SHADOW_MODE", True):
        return _empty_result("disabled", "shadow_mode_required")
    if provider is None:
        try:
            provider = create_provider(purpose="extraction")
        except ProviderConfigurationError as exc:
            return _empty_result("unavailable", exc.code)

    redacted_resume = redact_personal_information(resume_text)
    redacted_job = redact_personal_information(job_text)
    cv_result, cv_failure = _extract_and_validate(
        extract_cv_with_llm, validate_cv_response, redacted_resume, provider
    )
    jd_result, jd_failure = _extract_and_validate(
        extract_jd_with_llm, validate_jd_response, redacted_job, provider
    )
    failures = []
    if cv_failure:
        failures.append({"source_document": "resume", "code": cv_failure})
    if jd_failure:
        failures.append({"source_document": "job_description", "code": jd_failure})
    if cv_result and cv_result["validation_failures"]:
        failures.append({"source_document": "resume", "code": "evidence_validation_failed"})
    if jd_result and jd_result["validation_failures"]:
        failures.append({"source_document": "job_description", "code": "evidence_validation_failed"})
    if cv_result is None and jd_result is None:
        status = "failed"
    elif failures:
        status = "partial"
    else:
        status = "completed"

    comparison = None
    if cv_result is not None and jd_result is not None:
        comparison = compare_shadow_results(
            deterministic_job,
            deterministic_resume,
            jd_result,
            cv_result,
        )
    return {
        "status": status,
        "errors": failures,
        "cv": cv_result,
        "job_description": jd_result,
        "comparison": comparison,
        "ambiguous_candidates": {
            "resume": _candidate_phrases(cv_result),
            "job_description": _candidate_phrases(jd_result),
        },
    }


def _extract_and_validate(extract_function, validate_function, text, provider):
    try:
        raw_response = extract_function(text, provider)
    except Exception as exc:
        return None, _provider_failure_code(exc)
    try:
        return validate_function(raw_response, text), None
    except (TypeError, ValueError):
        return None, "validation_error"


def _provider_failure_code(error):
    """Classify common failures without returning their potentially sensitive text."""
    return normalize_provider_error(error).code


def _candidate_phrases(result):
    if result is None:
        return []
    return [item["phrase"] for item in result["review_candidates"]]


def _empty_result(status, reason):
    return {
        "status": status,
        "errors": [{"source_document": "both", "code": reason}],
        "cv": None,
        "job_description": None,
        "comparison": None,
        "ambiguous_candidates": {"resume": [], "job_description": []},
    }


def shadow_session_summary(result):
    """Return a compact session-safe report without excerpts or source phrases."""
    comparison = result.get("comparison") or {}
    resume = comparison.get("resume_skills", {})
    job = comparison.get("job_skills", {})
    class_disagreements = comparison.get("requirement_class_disagreements", [])
    section_disagreements = comparison.get("evidence_section_disagreements", [])
    validation_failures = sum(
        len(document.get("validation_failures", []))
        for document in (result.get("cv"), result.get("job_description"))
        if document
    )
    candidates = result.get("ambiguous_candidates", {})
    errors = [
        f"{item['source_document']}:{item['code']}"
        for item in result.get("errors", [])
        if isinstance(item, dict) and isinstance(item.get("code"), str)
    ]
    other_criteria_counts = {}
    for item in (result.get("job_description") or {}).get("other_criteria", []):
        c_type = item.get("criterion_type", "other_criterion")
        other_criteria_counts[c_type] = other_criteria_counts.get(c_type, 0) + 1
    return {
        "status": result.get("status", "failed"),
        "errors": errors,
        "resume_skills": _session_skill_set(resume),
        "job_skills": _session_skill_set(job),
        "requirement_class_disagreement_count": len(class_disagreements),
        "requirement_class_disagreement_ids": [item["skill_id"] for item in class_disagreements],
        "evidence_section_disagreement_count": len(section_disagreements),
        "evidence_section_disagreement_ids": [item["skill_id"] for item in section_disagreements],
        "excerpt_validation_failure_count": validation_failures,
        "other_criteria_counts": other_criteria_counts,
        "ambiguous_candidate_counts": {
            "resume": len(candidates.get("resume", [])),
            "job_description": len(candidates.get("job_description", [])),
        },
    }


def _session_skill_set(values):
    return {
        "both": list(values.get("both", [])),
        "deterministic_only": list(values.get("deterministic_only", [])),
        "llm_only": list(values.get("llm_only", [])),
    }

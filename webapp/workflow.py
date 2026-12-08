"""Connect document extraction, skill extraction, and assessment services."""

from assessment import assess_candidate
from assessment.explanations import explain_assessment
from documents.services import extract_document_text
from skills import extract_job_skills, extract_non_skill_criteria, extract_resume_skills


def analyze_submission(resume_file, job_description_text="", job_description_file=None):
    """Return the existing official assessment and always close uploads."""
    resume_text, job_description_text = _extract_upload_texts(
        resume_file, job_description_text, job_description_file
    )
    result, explanations, _job_result, _resume_result = _assess_texts(
        resume_text, job_description_text
    )
    return result, explanations


def analyze_submission_with_shadow(
    resume_file, job_description_text="", job_description_file=None, provider=None
):
    """Run the official assessment plus an independent optional shadow pass."""
    resume_text, job_description_text = _extract_upload_texts(
        resume_file, job_description_text, job_description_file
    )
    result, explanations, job_result, resume_result = _assess_texts(
        resume_text, job_description_text
    )
    from .ai.extraction.service import run_shadow_pipeline

    shadow = run_shadow_pipeline(
        resume_text,
        job_description_text,
        job_result,
        resume_result,
        provider=provider,
    )
    return result, explanations, shadow


def extract_non_skill_criteria_for_submission(
    resume_file, job_description_text="", job_description_file=None
):
    """Extract non-skill JD criteria and supporting competencies without closing uploads."""
    resume_text = extract_document_text(resume_file)
    if job_description_file is not None:
        job_description_text = extract_document_text(job_description_file)
    return extract_non_skill_criteria(job_description_text, resume_text)


def _extract_upload_texts(resume_file, job_description_text, job_description_file):
    """Extract document text and close all temporary uploads in every case."""
    uploads = (resume_file, job_description_file)
    try:
        resume_text = extract_document_text(resume_file)
        if job_description_file is not None:
            job_description_text = extract_document_text(job_description_file)
        return resume_text, job_description_text
    finally:
        for upload in uploads:
            if upload is not None:
                upload.close()


def _assess_texts(resume_text, job_description_text):
    """Run only the established deterministic extraction and matcher."""
    job_result = extract_job_skills(job_description_text)
    resume_result = extract_resume_skills(resume_text)
    result = assess_candidate(job_result, resume_result)
    return result, explain_assessment(result), job_result, resume_result

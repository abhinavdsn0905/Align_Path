"""Small views around the standalone analysis services."""

from django.conf import settings
from django.shortcuts import redirect, render
from django.urls import reverse

from documents.services import DocumentProcessingError

from .ai.insights import generate_insights
from .forms import AssessmentForm
from .session_payloads import assessment_to_payload
from .workflow import (
    analyze_submission,
    analyze_submission_with_shadow,
    extract_non_skill_criteria_for_submission,
)


SESSION_RESULT_KEY = "current_assessment"
SESSION_RESULT_MAX_AGE_SECONDS = 15 * 60
SHADOW_RESULT_KEY = "llm_extraction_shadow"


def home(request):
    return render(request, "webapp/home.html")


def new_assessment(request):
    # A new attempt starts a clean slate, including when its form is invalid.
    request.session.pop(SESSION_RESULT_KEY, None)
    request.session.pop(SHADOW_RESULT_KEY, None)
    if request.method == "POST":
        form = AssessmentForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                workflow_args = {
                    "resume_file": form.cleaned_data["resume_file"],
                    "job_description_text": form.cleaned_data["job_description_text"],
                    "job_description_file": form.cleaned_data.get("job_description_file"),
                }
                non_skill_criteria = extract_non_skill_criteria_for_submission(**workflow_args)
                run_shadow = (
                    settings.LLM_EXTRACTION_ENABLED
                    and settings.LLM_EXTRACTION_SHADOW_MODE
                    and form.cleaned_data.get("llm_extraction_consent", False)
                )
                if run_shadow:
                    result, explanations, shadow = analyze_submission_with_shadow(**workflow_args)
                else:
                    result, explanations = analyze_submission(**workflow_args)
                    shadow = None
            except DocumentProcessingError as exc:
                for uploaded in request.FILES.values():
                    uploaded.close()
                field_name = "job_description_file" if form.cleaned_data.get("job_description_file") else "resume_file"
                form.add_error(field_name, str(exc))
            else:
                job_title = form.cleaned_data.get("job_title", "").strip()
                payload = assessment_to_payload(
                    result,
                    explanations,
                    job_title,
                    non_skill_criteria=non_skill_criteria,
                )
                # AI suggestions remain separate from authoritative assessment data.
                payload["ai_insights"] = generate_insights(result, job_title=job_title)
                request.session[SESSION_RESULT_KEY] = payload
                if shadow is not None:
                    from .ai.extraction.service import shadow_session_summary
                    request.session[SHADOW_RESULT_KEY] = shadow_session_summary(shadow)
                request.session.set_expiry(SESSION_RESULT_MAX_AGE_SECONDS)
                return redirect(reverse("webapp:results"))
        else:
            # Close any Django temporary files created during multipart parsing.
            for uploaded in request.FILES.values():
                uploaded.close()
    else:
        form = AssessmentForm()
    return render(
        request,
        "webapp/assessment_form.html",
        {
            "form": form,
            "max_upload_mib": settings.MAX_UPLOAD_SIZE_BYTES / (1024 * 1024),
            "job_description_limit": settings.MAX_JOB_DESCRIPTION_CHARS,
            "llm_extraction_enabled": settings.LLM_EXTRACTION_ENABLED,
        },
    )


def results(request):
    payload = request.session.get(SESSION_RESULT_KEY)
    if payload is None:
        return render(request, "webapp/expired.html", status=404)
    return render(
        request,
        "webapp/results.html",
        {"result": payload, "shadow": request.session.get(SHADOW_RESULT_KEY)},
    )

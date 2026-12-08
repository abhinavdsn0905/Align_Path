"""Validation for the guest assessment submission."""

from pathlib import PurePath

from django import forms
from django.conf import settings


SUPPORTED_EXTENSIONS = {".pdf", ".docx"}


class AssessmentForm(forms.Form):
    job_title = forms.CharField(
        required=False,
        max_length=120,
        label="Target job title (optional)",
        help_text="For display only; it does not affect skill extraction or matching.",
    )
    resume_file = forms.FileField(
        label="Resume (PDF or DOCX)",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.docx,application/pdf"}),
    )
    job_description_text = forms.CharField(
        required=False,
        label="Paste job description",
        widget=forms.Textarea(attrs={"rows": 10, "maxlength": settings.MAX_JOB_DESCRIPTION_CHARS}),
    )
    job_description_file = forms.FileField(
        required=False,
        label="Or upload job description (PDF or DOCX)",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.docx,application/pdf"}),
    )
    llm_extraction_consent = forms.BooleanField(required=False, label="")

    def clean_resume_file(self):
        return self._validate_document(self.cleaned_data["resume_file"], "Resume")

    def clean_job_description_file(self):
        file_object = self.cleaned_data.get("job_description_file")
        if file_object is not None:
            return self._validate_document(file_object, "Job description")
        return file_object

    def clean_job_description_text(self):
        text = self.cleaned_data.get("job_description_text", "")
        if len(text) > settings.MAX_JOB_DESCRIPTION_CHARS:
            raise forms.ValidationError(
                f"Job description must be no longer than {settings.MAX_JOB_DESCRIPTION_CHARS:,} characters."
            )
        return text

    @staticmethod
    def _validate_document(file_object, label):
        extension = PurePath(file_object.name).suffix.lower()
        if extension not in SUPPORTED_EXTENSIONS:
            raise forms.ValidationError(f"{label} must be a PDF (.pdf) or Word document (.docx).")
        if file_object.size == 0:
            raise forms.ValidationError(f"{label} file is empty.")
        if file_object.size > settings.MAX_UPLOAD_SIZE_BYTES:
            limit_mib = settings.MAX_UPLOAD_SIZE_BYTES / (1024 * 1024)
            raise forms.ValidationError(f"{label} file must be no larger than {limit_mib:g} MiB.")
        return file_object

    def clean(self):
        cleaned = super().clean()
        pasted_text = (cleaned.get("job_description_text") or "").strip()
        uploaded_job = cleaned.get("job_description_file")
        if bool(pasted_text) == bool(uploaded_job):
            self.add_error(
                "job_description_text",
                "Provide a job description by pasting text or uploading a document, but not both.",
            )
        cleaned["job_description_text"] = pasted_text
        return cleaned

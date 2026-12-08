# AI-Powered Job Readiness and Skill Gap Analysis Assistant

An academic capstone project for comparing resume evidence with skills identified
in a user-provided job description. The intended output is an explainable skill
alignment assessment; it is not a hiring prediction or a verification of a
candidate's competence.

## Current phase

Phase 5 provides a guest-facing Django web application for PDF/DOCX resume and
job-description uploads (or pasted job-description text), deterministic skill
alignment results, and evidence excerpts. The Gemini insights phase adds an
optional, separately labeled interpretation and gap-based 30/60-day roadmap.
The deterministic assessment remains authoritative. Files are processed
temporarily; no assessment models, accounts, or downloadable report are included.

The planned first workflow is guest-based, without mandatory registration. The
skill service classifies job-description mentions by requirement wording; a
standalone assessment service owns matched/missing classifications and the
unweighted coverage calculation. Later report recommendations must be traceable
to identified missing skills and evidence limitations.

## Requirements

- Python 3.10 or newer
- Django 5.2 (LTS)
- `python-dotenv` for loading local `.env` settings
- `pypdf` for PDF text extraction
- `docx2txt` for Word DOCX text extraction
- Python standard-library `urllib` for the Gemini Developer API REST request

## Setup on Windows PowerShell

From the project directory:

```powershell
python -m venv .venv
if (Test-Path .\.venv\Scripts\Activate.ps1) {
    . .\.venv\Scripts\Activate.ps1
} else {
    . .\.venv\bin\Activate.ps1
}
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m django --version
python manage.py check
python manage.py migrate
python manage.py test documents skills.tests assessment webapp -v 2
python manage.py runserver
```

Open the local address printed by Django's development server. The landing page
links to a guest assessment form. Upload a PDF/DOCX resume and either paste a
job description or upload it as a PDF/DOCX. The optional job title is displayed
in the result page only; it does not affect the analysis.

Python distributions can put the environment's activation script in either
`.venv\Scripts` or `.venv\bin`. The conditional above handles both. If
PowerShell blocks activation, use the Python executable inside `.venv` directly,
for example:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py check
```

For an environment created with a Python distribution that uses `bin`, replace
`Scripts` in those direct-execution paths with `bin`.

## Environment configuration

Copy `.env.example` to `.env` for local development. The `.env` file is ignored
by Git. `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, and `DJANGO_ALLOWED_HOSTS` are read
by `config/settings.py`. `MAX_UPLOAD_SIZE_BYTES` defaults to 10 MiB and
`MAX_JOB_DESCRIPTION_CHARS` defaults to 25,000 characters. Replace the example secret before deployment, set
`DJANGO_DEBUG=False`, and configure the allowed host names for that environment.
`GEMINI_API_KEY` is optional; obtain one from Google AI Studio and set it only in
the ignored root `.env` file or the deployment environment. Never paste the key
into source code, templates, browser JavaScript, or logs. The example file uses
a placeholder. `GEMINI_MODEL` defaults to `gemini-3.8-flash` and
`GEMINI_TIMEOUT_SECONDS` defaults to 25. The AI section falls back to a
deterministic gap-based explanation and plan when the key is absent or the
provider request/response fails. Never commit real secrets.

## Project layout

```text
config/              Django settings, URL routing, ASGI and WSGI entry points
documents/           Reusable in-memory document extraction service and tests
skills/              Skill vocabulary, normalization, extraction, and tests
assessment/          Canonical-ID comparison, coverage, explanations, and tests
webapp/              Guest form, workflow, session payloads, templates, CSS, JS and tests
manage.py            Django command-line entry point
requirements.txt     Python package dependencies
.env.example         Safe template for local environment variables
.gitignore           Excludes secrets, local databases and generated files
```

`documents.services.extract_document_text()` accepts a Django uploaded file
(or another seekable binary file object) and returns extracted text. It does
not save the file. Empty uploads, unsupported extensions, invalid files,
password-protected PDFs, and files with no extractable text produce clear
document-processing errors. Scanned PDFs need OCR; OCR is not included in this
phase.

## Skill extraction

The service consumes text from documents.services.extract_document_text():

    from skills import extract_job_skills, extract_resume_skills

    job_result = extract_job_skills(job_description_text)
    resume_result = extract_resume_skills(resume_text)

    # Every occurrence remains available with its source context.
    mentions = resume_result.mentions

    # This view groups recognized mentions by canonical skill ID.
    skills = resume_result.canonical_skills

The starter vocabulary is a small, curated JSON file at
skills/data/skill_vocabulary.json. It contains skills from several domains;
it is an extensible alias aid, not a job-title or role whitelist. Vocabulary
loading checks duplicate IDs, duplicate or conflicting aliases, and malformed
context rules. Ambiguous short terms such as R, Go, and C require programming
context or an explicit resume/JD skills list.

Skill aliases use case-insensitive, whole-phrase matching. Overlapping matches
keep the longest phrase. Unknown phrases found in explicit skills lists or
after a small set of skill-related wording cues are returned as review
candidates with source offsets and context. Candidates are not canonical skills
and must not be treated as confirmed abilities.

Job mentions receive a Required, Preferred, or Contextual/Uncertain label from
local wording and recognized section headings. Negated or conflicting cues
default to Contextual/Uncertain. Resume mentions retain a best-effort section
label such as Skills, Tools & Platforms, Training, Certifications, Projects,
Education, or Other / Unclassified, plus an indicator for list mentions versus
narrative context. Composite section headings are recognized; unrecognized
heading-like lines reset the section so evidence does not inherit an earlier
label. Those indicators describe resume text only; they do not prove experience
or competence.

The vocabulary includes common machine-learning and data concepts, including
Deep Learning, scikit-learn, PyTorch, TensorFlow, Statistics, Probability,
Linear Algebra, and Data Structures & Algorithms. Short `ML` and `DSA`
abbreviations require nearby disambiguating context. The broad `Communication`
alias is intentionally omitted to avoid matching academic degree names such as
Electronics & Communication; explicit phrases such as Communication Skills and
Written Communication remain recognizable.

The service is independent of Django views, database storage, document storage,
and LLMs. It does not calculate coverage or compare candidate and job skills.
Its curated vocabulary and phrase rules can miss unfamiliar wording, while
candidate extraction can preserve some non-skill phrases for human review.

## Candidate assessment

The standalone assessment service takes the two Phase 3 extraction results:

    from assessment import assess_candidate

    result = assess_candidate(job_result, resume_result)

It compares recognized canonical skill IDs only. Repeated mentions remain
attached to the result as source evidence, while each canonical ID appears once
in the grouped comparisons. At the grouped-skill level, Required takes
precedence over Preferred, which takes precedence over Contextual/Uncertain;
individual job mentions retain their original labels.

Required coverage is calculated without weights:
matched distinct Required IDs / distinct Required IDs * 100.
The result includes status, matched count, required count, percentage, and an
unavailable reason. If no recognized Required IDs exist, percentage is null
and coverage is unavailable rather than zero.

Preferred matches and gaps, contextual overlaps, additional recognized resume
skills, and unrecognized review candidates are kept separate. Review candidates
do not count as confirmed skills or affect coverage. "Missing" means not
detected in the extracted resume text. "Additional" means absent from the
recognized job skill IDs, so an unknown job phrase may conceal a possible
overlap. Deterministic explanations describe text overlap only; they do not
verify proficiency or predict hiring outcomes.

The assessment package does not depend on Django views, database persistence,
document storage, or LLM calls. Its tests cover matching categories,
precedence, duplicate IDs, unknown candidates, provenance, zero-required cases,
assessment invariants, and the Phase 3-to-Phase 4 integration path.

## Assessment methodology

- Job-description mentions are classified as **Required**, **Preferred**, or
  **Contextual/Uncertain**. Coverage uses identifiable required skills only;
  preferred skills are reported separately.
- Narrow qualification wording such as "working knowledge" can classify a
  skill as Required; "basic exposure" alone stays Contextual/Uncertain.
  Conflicts and negation remain uncertain unless the wording clearly expresses
  a preference.
- Resume evidence may be marked **Uncategorized** when a reliable section cannot
  be identified. A mention alone does not establish proficiency.
- Resume evidence distinguishes skills listed under Skills or Tools from
  mentions found in Projects, Professional Experience, Training, Education,
  Certifications, Summary, and Accomplishments. These labels describe where
  text appeared and do not verify experience or proficiency.
- Coverage is transparent and unweighted: distinct matched Required IDs divided
  by distinct Required IDs, multiplied by 100.
- If no identifiable required skills are found, coverage will be reported as
  unavailable rather than as a misleading score.
- An optional LLM may explain results, but the deterministic assessment engine
  remains authoritative for scores and classifications.

## Web workflow and privacy

The guest interface connects the completed Phase 2 document service, Phase 3
skill extraction service, and Phase 4 assessment service in that order. Those
services remain responsible for document parsing, vocabulary-based extraction,
and canonical-ID matching. The optional job title is used only in the display
payload.

The assessment form requires a resume and exactly one job-description source:
non-empty pasted text or a PDF/DOCX file. Each uploaded file is limited by
`MAX_UPLOAD_SIZE_BYTES` (10 MiB by default), while pasted text is limited by
`MAX_JOB_DESCRIPTION_CHARS` (25,000 by default). Scanned PDFs are not OCR
processed.

Uploads are never written to media storage or database records. Django may
temporarily spool larger multipart files under the ignored `.tmp_uploads/`
directory; the workflow closes the uploaded file handles in a `finally` block,
including after extraction errors. The server-side Django session stores only
structured assessment fields and evidence excerpts shortened to at most 240
characters. It expires after 15 minutes; refreshing results does not consume
them, and starting another assessment clears the previous result. Expired
session rows can be purged with `python manage.py clearsessions`.

Django templates autoescape user-provided excerpts. The results page begins
with coverage and matched/missing counts. Skill cards display each canonical
skill once and use expandable evidence details. Identical excerpts are
collapsed within the same section and evidence category; excerpts from separate
sections remain visible to preserve provenance. Source sections and evidence
indicators distinguish listed-only skills from mentions in Projects and other
sections, while raw character offsets and internal classification codes are
hidden. Unrecognized
phrases are collapsed by default and excluded from official results. If the job description has unrecognized phrase candidates, the page warns that the identifiable requirement set and coverage may be incomplete. “Missing”
means not detected in resume text. A detected match does not verify
proficiency, and coverage is not a hiring probability.

The form works without JavaScript. Current limitations include a small curated
skill vocabulary, best-effort section and requirement classification, and no
OCR for scanned documents. Results are not persisted as assessment history;
there is no authentication or PDF export.

When Gemini is configured, the form explains that a bounded structured summary
of recognized skill categories and resume evidence-section labels is sent to
Google for the existing insights feature. That request excludes original
resume/job text, excerpts, unknown phrases, and the optional job title. The
Interactions request is stateless (`store: false`).
The server session separately retains bounded assessment data and AI insights
for at most 15 minutes.

AI-generated insights appear in their own results section. A local validator
checks the response structure, allowed skill IDs, text lengths, roadmap skill
IDs, and unsupported resources or hiring/proficiency claims. Invalid or
unavailable output falls back to deterministic suggestions tied to actual gaps.
AI suggestions do not change official score or categories. Recommendations are
guidance, not proof of competence or a hiring prediction. The system does not
generate courses, certifications, or resource URLs. Since excerpts are not sent,
AI cannot tailor advice to the precise wording of an existing project.

Google's model catalog and quota/pricing can change. Free-tier availability is
limited by Google's current model-specific quotas and terms; review the current
Google AI Studio pricing and data-use details before using real candidate data.
The live API probe for this implementation could not complete in the current
restricted network environment (`URLError`); mocked provider tests and response
validation pass, but the external Gemini connection has not yet been confirmed.

## Experimental LLM extraction shadow mode

The separate CV/JD extraction experiment is disabled by default. To enable its
consent option in local development, set `LLM_EXTRACTION_ENABLED=True` in `.env`;
`LLM_EXTRACTION_SHADOW_MODE=True` remains the default and cannot promote LLM
results into official results. Users must separately check the consent box
before document text is sent to Gemini. The deterministic workflow works when
the box is left unchecked.

Before the extraction request, common labeled contact lines, email addresses,
phone numbers and URLs are redacted. Pattern-based redaction can miss names or
other personal information, so the UI warns users about that limitation. The
provider receives one request for the resume and one for the job description;
the integration does not retry failures. Full text and excerpts are not logged
or saved as shadow results. The session stores only skill IDs, disagreement
summaries, counts and sanitized error codes beside the unchanged official
assessment.

Python validates response structure, vocabulary IDs, offsets, excerpts and
literal section headings against the redacted source text. Invalid records are
quarantined; unknown phrases remain review candidates. The result page labels
the shadow comparison separately and it never changes official categories or
coverage. HTML and CSS are currently unrecognized by the curated canonical
vocabulary and therefore remain review candidates in shadow extraction.

The synthetic extraction tests do not establish model quality. Use
[`webapp/ai/extraction/EVALUATION_TEMPLATE.md`](webapp/ai/extraction/EVALUATION_TEMPLATE.md)
with a manually annotated dataset before considering any promotion beyond
shadow mode. No live Gemini extraction request has been made for this phase.

"""Form, workflow, session privacy, and rendering tests for Phase 5."""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from documents.services import InvalidDocumentError
from .helpers import make_docx, make_pdf
from webapp.forms import AssessmentForm
from webapp.session_payloads import MAX_STORED_EXCERPT_CHARS
from webapp.views import SESSION_RESULT_KEY, SESSION_RESULT_MAX_AGE_SECONDS


def resume_text():
    return (
        "AWS\nSkills\nPython, JavaScript, Excel, React, Docker\n"
        "Projects\nBuilt a Python analytics app using JavaScript.\n"
        "Proficient with Terraform\n"
    )


def job_text():
    return (
        "Required Skills\nPython and SQL are required.\n"
        "Preferred Skills\nReact preferred, and Tableau preferred.\n"
        "Skills\nDocker and Figma are useful.\n"
        "Experience with Terraform\n"
    )


def valid_form_data(**overrides):
    data = {
        "job_title": "Data Analyst",
        "job_description_text": job_text(),
    }
    data.update(overrides)
    files = {
        "resume_file": SimpleUploadedFile("resume.docx", make_docx(resume_text()), "application/docx")
    }
    return data, files


class AssessmentFormTests(SimpleTestCase):
    def test_accepts_pasted_job_description(self):
        data, files = valid_form_data()
        form = AssessmentForm(data, files)
        self.assertTrue(form.is_valid(), form.errors)

    def test_requires_exactly_one_job_description_source(self):
        data, files = valid_form_data(job_description_text="")
        self.assertFalse(AssessmentForm(data, files).is_valid())

        data, files = valid_form_data()
        files["job_description_file"] = SimpleUploadedFile("job.pdf", make_pdf(job_text()))
        self.assertFalse(AssessmentForm(data, files).is_valid())

    def test_accepts_uploaded_job_description_without_pasted_text(self):
        data, files = valid_form_data(job_description_text="")
        files["job_description_file"] = SimpleUploadedFile("job.pdf", make_pdf(job_text()))
        form = AssessmentForm(data, files)
        self.assertTrue(form.is_valid(), form.errors)

    def test_rejects_unsupported_extension_and_empty_file(self):
        data, files = valid_form_data()
        files["resume_file"] = SimpleUploadedFile("resume.txt", b"text")
        self.assertFalse(AssessmentForm(data, files).is_valid())
        data, files = valid_form_data()
        files["resume_file"] = SimpleUploadedFile("resume.pdf", b"")
        self.assertFalse(AssessmentForm(data, files).is_valid())

    @override_settings(MAX_UPLOAD_SIZE_BYTES=10)
    def test_rejects_upload_over_configured_limit(self):
        data, files = valid_form_data()
        files["resume_file"] = SimpleUploadedFile("resume.pdf", b"x" * 11)
        form = AssessmentForm(data, files)
        self.assertFalse(form.is_valid())
        self.assertIn("no larger", str(form.errors["resume_file"]))

        data, files = valid_form_data(job_description_text="")
        files["job_description_file"] = SimpleUploadedFile("job.pdf", b"x" * 11)
        form = AssessmentForm(data, files)
        self.assertFalse(form.is_valid())
        self.assertIn("no larger", str(form.errors["job_description_file"]))

    @override_settings(MAX_JOB_DESCRIPTION_CHARS=12)
    def test_rejects_job_description_over_configured_character_limit(self):
        data, files = valid_form_data(job_description_text="x" * 13)
        self.assertFalse(AssessmentForm(data, files).is_valid())

    def test_optional_title_is_not_required(self):
        data, files = valid_form_data(job_title="")
        self.assertTrue(AssessmentForm(data, files).is_valid())


class AssessmentWorkflowTests(TestCase):
    def post_valid(self, data=None, files=None):
        if data is None or files is None:
            data, files = valid_form_data()
        return self.client.post(reverse("webapp:new_assessment"), {**data, **files})

    def test_home_and_form_render(self):
        self.assertEqual(self.client.get(reverse("webapp:home")).status_code, 200)
        response = self.client.get(reverse("webapp:new_assessment"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "multipart/form-data")
        self.assertContains(response, "Choose one source")

    def test_pdf_resume_and_pasted_job_complete_post_to_results_workflow(self):
        response = self.post_valid(
            {"job_title": "Analyst", "job_description_text": job_text()},
            {"resume_file": SimpleUploadedFile("resume.pdf", make_pdf(resume_text()))},
        )
        self.assertRedirects(response, reverse("webapp:results"))
        result_response = self.client.get(reverse("webapp:results"))
        self.assertEqual(result_response.status_code, 200)
        self.assertContains(result_response, "Required skills")
        self.assertContains(result_response, "Preferred skills")
        self.assertContains(result_response, "React")
        self.assertContains(result_response, "Tableau")
        self.assertContains(result_response, "Contextual skills")
        self.assertContains(result_response, "Additional resume skills")
        self.assertContains(result_response, "Unrecognized phrases for review")
        self.assertContains(result_response, "1 of 2 distinct required skills detected")
        self.assertContains(result_response, "Not detected in resume text")
        self.assertContains(result_response, "Projects")
        self.assertContains(result_response, "Built a Python analytics app")
        self.assertContains(result_response, "Uncategorized")
        self.assertContains(result_response, "Detected in resume text")
        self.assertContains(result_response, "Contextual/Uncertain")
        self.assertContains(result_response, "Terraform")
        self.assertContains(result_response, "does not verify proficiency")
        self.assertEqual(
            result_response.content.decode().count('<span class="skill-name">Python</span>'),
            1,
        )
        self.assertNotContains(result_response, "text position")
        self.assertContains(result_response, '<details class="review-disclosure">', html=False)
        self.assertNotContains(result_response, '<details class="review-disclosure" open', html=False)

    def test_docx_resume_and_pdf_job_description_are_supported(self):
        data, files = valid_form_data(job_description_text="")
        files["job_description_file"] = SimpleUploadedFile("job.pdf", make_pdf(job_text()))
        response = self.post_valid(data, files)
        self.assertRedirects(response, reverse("webapp:results"))
        self.assertEqual(self.client.get(reverse("webapp:results")).status_code, 200)

    def test_docx_job_description_is_supported(self):
        data, files = valid_form_data(job_description_text="")
        files["job_description_file"] = SimpleUploadedFile("job.docx", make_docx(job_text()))
        response = self.post_valid(data, files)
        self.assertRedirects(response, reverse("webapp:results"))

    def test_repeated_skill_shows_once_and_identical_evidence_is_collapsed(self):
        data = {"job_title": "Developer", "job_description_text": "Required Skills\nPython\n"}
        files = {"resume_file": SimpleUploadedFile(
            "resume.docx", make_docx("Skills\nPython, Python\n"), "application/docx"
        )}
        self.assertRedirects(self.post_valid(data, files), reverse("webapp:results"))
        response = self.client.get(reverse("webapp:results"))
        html = response.content.decode()
        self.assertEqual(html.count('<span class="skill-name">Python</span>'), 1)
        self.assertEqual(html.count("<blockquote>Python, Python</blockquote>"), 1)

    def test_evidence_labels_listed_skills_and_project_mentions_separately(self):
        data = {
            "job_title": "Developer",
            "job_description_text": "Required Skills\nSQL is required.\n",
        }
        resume = (
            "Skills\nFlask, JavaScript\n\n"
            "Projects\nBuilt a Flask API with JavaScript.\n"
            "Experience\nUsed JavaScript to maintain a web application.\n"
        )
        files = {"resume_file": SimpleUploadedFile("resume.docx", make_docx(resume))}

        self.assertRedirects(self.post_valid(data, files), reverse("webapp:results"))
        response = self.client.get(reverse("webapp:results"))

        self.assertContains(response, "Skills · Listed Only")
        self.assertContains(response, "Projects · Project Context")
        self.assertContains(response, "Professional Experience · Experience Context")
        self.assertContains(response, "Built a Flask API with JavaScript")

    def test_duplicate_excerpts_keep_distinct_section_provenance(self):
        data = {
            "job_title": "Developer",
            "job_description_text": "Required Skills\nSQL is required.\n",
        }
        resume = (
            "Projects\nUsed GitHub to manage the project.\n"
            "Experience\nUsed GitHub to manage the project.\n"
        )
        files = {"resume_file": SimpleUploadedFile("resume.docx", make_docx(resume))}

        self.assertRedirects(self.post_valid(data, files), reverse("webapp:results"))
        response = self.client.get(reverse("webapp:results"))
        html = response.content.decode()

        self.assertIn("Projects · Project Context", html)
        self.assertIn("Professional Experience · Experience Context", html)
        self.assertEqual(html.count("<blockquote>Used GitHub to manage the project</blockquote>"), 2)

    def test_missing_excerpt_has_an_explicit_display_fallback(self):
        session = self.client.session
        session[SESSION_RESULT_KEY] = {
            "job_title": "Developer",
            "coverage": {"status": "unavailable", "matched_count": 0, "required_count": 0,
                         "percentage": None, "unavailable_reason": "No requirements"},
            "explanations": [],
            "required": {"matched": [], "missing": []},
            "preferred": {"matched": [], "missing": []},
            "contextual": {"overlapping": [], "not_detected": []},
            "additional": [{"canonical_name": "Flask", "resume_mentions": [{
                "surface_text": "Flask", "section": "Skills", "evidence_type": "Listed Only",
                "context": "",
            }]}],
            "review_candidates": {"job_mentions": [], "resume_mentions": []},
        }
        session.save()

        response = self.client.get(reverse("webapp:results"))

        self.assertContains(response, "No surrounding excerpt was available for this detected mention.")

    def test_invalid_resume_document_has_user_facing_error_and_no_result(self):
        data, files = valid_form_data()
        files["resume_file"] = SimpleUploadedFile("broken.pdf", b"not a PDF")
        response = self.post_valid(data, files)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not a valid PDF")
        self.assertNotIn(SESSION_RESULT_KEY, self.client.session)

    def test_invalid_job_document_has_user_facing_error_and_no_result(self):
        data, files = valid_form_data(job_description_text="")
        files["job_description_file"] = SimpleUploadedFile("broken.docx", b"bad zip")
        response = self.post_valid(data, files)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not a valid DOCX")
        self.assertNotIn(SESSION_RESULT_KEY, self.client.session)

    def test_results_can_be_refreshed_without_consuming_session_value(self):
        self.post_valid()
        first = self.client.get(reverse("webapp:results"))
        second = self.client.get(reverse("webapp:results"))
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertIn(SESSION_RESULT_KEY, self.client.session)
        self.assertEqual(self.client.session.get_expiry_age(), SESSION_RESULT_MAX_AGE_SECONDS)

    def test_missing_result_renders_friendly_expired_page(self):
        response = self.client.get(reverse("webapp:results"))
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "This result is no longer available", status_code=404)

    def test_expired_session_result_is_not_rendered(self):
        session = self.client.session
        session[SESSION_RESULT_KEY] = {"job_title": "Expired"}
        session.set_expiry(-1)
        session.save()
        response = self.client.get(reverse("webapp:results"))
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "This result is no longer available", status_code=404)

    def test_new_assessment_clears_previous_result_even_before_valid_submission(self):
        self.post_valid()
        self.assertIn(SESSION_RESULT_KEY, self.client.session)
        response = self.client.post(reverse("webapp:new_assessment"), {})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(SESSION_RESULT_KEY, self.client.session)

    def test_session_stores_only_bounded_assessment_not_source_documents(self):
        raw_resume = resume_text()
        raw_job = job_text()
        self.post_valid(
            {"job_title": "Data Analyst", "job_description_text": raw_job},
            {"resume_file": SimpleUploadedFile("private_resume.docx", make_docx(raw_resume))},
        )
        payload = self.client.session[SESSION_RESULT_KEY]
        serialized = repr(payload)
        self.assertNotIn(raw_resume, serialized)
        self.assertNotIn(raw_job, serialized)
        self.assertNotIn("private_resume.docx", serialized)
        self.assertNotIn("resume_file", payload)
        self.assertNotIn("job_description_text", payload)

        def check_context_lengths(value):
            if isinstance(value, dict):
                if "context" in value:
                    self.assertLessEqual(len(value["context"]), MAX_STORED_EXCERPT_CHARS)
                for child in value.values():
                    check_context_lengths(child)
            elif isinstance(value, list):
                for child in value:
                    check_context_lengths(child)

        check_context_lengths(payload)

    def test_excerpts_use_template_autoescaping(self):
        session = self.client.session
        session[SESSION_RESULT_KEY] = {
            "job_title": "<img src=x onerror=alert(1)>",
            "coverage": {"status": "unavailable", "matched_count": 0, "required_count": 0,
                         "percentage": None, "unavailable_reason": "No requirements"},
            "explanations": ["Example <script>alert(1)</script>"],
            "required": {"matched": [], "missing": [{
                "canonical_name": "Python", "requirement_class": "Required", "job_mentions": [],
                "resume_mentions": [{"surface_text": "Python", "section": "Projects", "evidence_type": "narrative",
                    "start": 1, "end": 7, "context": "<script>alert('resume')</script>"}],
            }]},
            "preferred": {"matched": [], "missing": []},
            "contextual": {"overlapping": [], "not_detected": []},
            "additional": [], "review_candidates": {"job_mentions": [], "resume_mentions": []},
        }
        session.save()
        response = self.client.get(reverse("webapp:results"))
        self.assertContains(response, "Coverage")
        self.assertContains(response, "Cannot calculate")
        self.assertContains(response, "&lt;script&gt;alert(&#x27;resume&#x27;)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert('resume')</script>")
        self.assertContains(response, "&lt;img src=x onerror=alert(1)&gt;")

    def test_unknown_job_candidates_disclose_possible_coverage_incompleteness(self):
        self.post_valid(
            {"job_title": "Developer", "job_description_text":
             "Required Skills\nPython is required. Experience with LLM APIs is required.\n"},
            {"resume_file": SimpleUploadedFile(
                "resume.docx", make_docx("Skills\nPython\n")
            )},
        )

        response = self.client.get(reverse("webapp:results"))

        self.assertContains(response, "The job description contains 1 unrecognized phrase")
        self.assertContains(response, "coverage may be incomplete")
        self.assertContains(response, "1 of 1 distinct required skills detected")

    def test_workflow_closes_both_uploads_if_job_extraction_fails(self):
        from webapp.workflow import analyze_submission

        resume = SimpleUploadedFile("resume.pdf", make_pdf(resume_text()))
        job = SimpleUploadedFile("job.pdf", b"bad PDF")
        with self.assertRaises(InvalidDocumentError):
            analyze_submission(resume, job_description_file=job)
        self.assertTrue(resume.closed)
        self.assertTrue(job.closed)

    def test_real_world_resume_renders_additional_excerpts_training_and_non_skill_criteria(self):
        real_resume = (
            "SKILLS\n"
            "Python, HTML, CSS, JavaScript, C, C++, SQL, MySQL, scikit-learn, Data Structures and Algorithms\n"
            "TOOLS & PLATFORMS\n"
            "Git, GitHub, AWS\n"
            "TRAINING\n"
            "MERN Stack Web Development\n"
            "React, Node.js, MongoDB\n"
            "CERTIFICATES\n"
            "AWS Cloud Practitioner\n"
            "PROJECTS\n"
            "Built a Django REST API and applied Machine Learning models.\n"
            "HIGHLIGHTS\n"
            "Time management and problem-solving in team projects.\n"
        )
        real_jd = (
            "Required Qualifications\n"
            "Solid proficiency in Python and Django.\n"
            "Strong problem-solving skills and attention to detail.\n"
            "Bachelor's degree in Computer Science.\n"
            "2+ years of software development experience.\n"
        )
        response = self.post_valid(
            {"job_title": "Python Full Stack Developer", "job_description_text": real_jd},
            {"resume_file": SimpleUploadedFile("real_resume.docx", make_docx(real_resume))},
        )
        self.assertRedirects(response, reverse("webapp:results"))
        results_page = self.client.get(reverse("webapp:results"))
        html = results_page.content.decode()

        self.assertContains(results_page, "2 of 2 distinct required skills detected")
        self.assertContains(results_page, "1 of 2 required soft skills detected")
        self.assertContains(results_page, "Print / Save PDF")
        self.assertContains(results_page, "Soft Skills")
        self.assertContains(results_page, "Other Job Requirements")
        self.assertContains(results_page, "Bachelor&#x27;s degree in Computer Science")
        self.assertContains(results_page, "2+ years of software development experience")
        self.assertContains(results_page, "Problem Solving")
        self.assertContains(results_page, "Attention to Detail")
        self.assertContains(results_page, "Time Management")
        self.assertNotIn("No surrounding excerpt was available for this detected mention.", html)
        self.assertNotIn("2/0", html)

    def test_full_stack_real_resume_regression_profile_and_grounded_excerpts(self):
        real_resume = (
            "Candidate Name\n"
            "candidate@example.test | GitHub\n"
            "SKILLS\n"
            "Languages: Python, C++, JavaScript\n"
            "Web Technologies: HTML, CSS\n"
            "Frameworks: Django\n"
            "Tools: Git\n"
            "TRAINING\n"
            "AI & ML Workshop\n"
            "Data Structures & Algorithms\n"
            "PROJECTS\n"
            "ML-Based Route Optimization\n"
            "Built Python and Django services with HTML and CSS.\n"
            "HIGHLIGHTS\n"
            "Problem solving in competitive programming.\n"
            "Coding Profiles\n"
            "GitHub\n"
        )
        real_jd = (
            "Required Qualifications\n"
            "Python, Django, SQL, and REST API.\n"
            "Communication skills, Problem Solving, and Attention to Detail.\n"
            "Good understanding of web development concepts.\n"
            "Bachelor's degree in Computer Science.\n"
            "1+ years of software development experience.\n"
            "Industry Cloud Developer Certificate.\n"
            "Must be authorized to work locally.\n"
        )
        response = self.post_valid(
            {"job_title": "Full Stack Python Developer", "job_description_text": real_jd},
            {"resume_file": SimpleUploadedFile("real_resume.docx", make_docx(real_resume))},
        )
        self.assertRedirects(response, reverse("webapp:results"))
        results_page = self.client.get(reverse("webapp:results"))
        html = results_page.content.decode()

        self.assertContains(results_page, "2 of 4 distinct required skills detected")
        self.assertContains(results_page, "1 of 3 required soft skills detected")
        self.assertContains(results_page, "Broad technical requirement (excluded from official coverage)")
        self.assertContains(results_page, "ML-Based Route Optimization")
        self.assertContains(results_page, "Languages: Python, C++, JavaScript")
        self.assertContains(results_page, "Technical · ")
        self.assertContains(results_page, "Soft · ")
        self.assertNotIn("Other / Unclassified", html)
        self.assertNotIn("2/0", html)
        # Verify "be" inside "Must be authorized to work locally" is not misclassified as B.E. education.
        education_block = html.split("Education · 1")[1].split("Experience · 1")[0]
        self.assertNotIn("Must be authorized to work locally", education_block)
        # Verify Django and Python are in Technical Skills matched, not Additional Technical Skills
        additional_block = html.split('id="sec-additional"')[1].split('id="sec-criteria"')[0]
        self.assertNotIn('<span class="skill-name">Python</span>', additional_block)
        self.assertNotIn('<span class="skill-name">Django</span>', additional_block)


from django.test import SimpleTestCase

from skills import extract_job_skills, extract_resume_skills

from assessment.matching import assess_candidate


class ExtractionToAssessmentIntegrationTests(SimpleTestCase):
    def test_phase_three_results_flow_into_required_coverage_and_evidence(self):
        job_text = (
            "Required Skills\n"
            "Python, SQL\n\n"
            "Preferred Qualifications\n"
            "Docker\n\n"
            "Responsibilities\n"
            "Use AWS for cloud services.\n"
            "Experience with Rust.\n"
        )
        resume_text = (
            "Skills\n"
            "Python, Py, Figma\n\n"
            "Projects\n"
            "Built Docker services for a class project.\n"
        )

        job_result = extract_job_skills(job_text)
        resume_result = extract_resume_skills(resume_text)
        assessment = assess_candidate(job_result, resume_result)

        self.assertEqual(assessment.coverage.status, "calculated")
        self.assertEqual(assessment.coverage.matched_count, 1)
        self.assertEqual(assessment.coverage.required_count, 2)
        self.assertEqual(assessment.coverage.percentage, 50.0)
        self.assertEqual([item.skill_id for item in assessment.required.matched], ["python"])
        self.assertEqual([item.skill_id for item in assessment.required.missing], ["sql"])
        self.assertEqual([item.skill_id for item in assessment.preferred.matched], ["docker"])
        self.assertEqual(
            [item.skill_id for item in assessment.contextual.not_detected],
            ["aws", "cloud-computing"],
        )
        self.assertEqual([item.skill_id for item in assessment.additional], ["figma"])

        rust_candidates = [
            mention
            for mention in assessment.review_candidates.job_mentions
            if mention.surface_text == "Rust"
        ]
        self.assertEqual(len(rust_candidates), 1)
        self.assertEqual(rust_candidates[0].status, "candidate")
        self.assertIsNone(rust_candidates[0].skill_id)
        self.assertEqual(assessment.job_mentions, job_result.mentions)
        self.assertEqual(assessment.resume_mentions, resume_result.mentions)
        self.assertTrue(assessment.required.matched[0].resume_mentions[0].context)

    def test_repeated_required_skill_aliases_count_once_in_coverage(self):
        job_result = extract_job_skills(
            "Required Qualifications & Skills\nPython\nPy\nPython\n"
        )
        resume_result = extract_resume_skills("Skills\nPython\n")

        assessment = assess_candidate(job_result, resume_result)

        self.assertEqual(assessment.coverage.matched_count, 1)
        self.assertEqual(assessment.coverage.required_count, 1)
        self.assertEqual(assessment.coverage.percentage, 100.0)
        self.assertEqual(len(assessment.required.matched), 1)
        self.assertEqual(len(assessment.required.matched[0].job_mentions), 3)

    def test_generic_job_description_wording_still_classifies_without_special_headings(self):
        result = extract_job_skills(
            "Python is required. Docker is preferred. SQL is required."
        )
        classes = {item.skill_id: item.requirement_class for item in result.mentions}

        self.assertEqual(classes["python"], "Required")
        self.assertEqual(classes["docker"], "Preferred")
        self.assertEqual(classes["sql"], "Required")

    def test_ml_engineer_regression_uses_requirement_wording_and_basic_exposure(self):
        # Kept separate from the full-stack case; this is a synthetic fixture
        # based on the reported ML Engineer JD wording, not the user's resume.
        job_text = (
            "Solid proficiency in Python and core data structures/algorithms.\n"
            "Working knowledge of SQL.\n"
            "Strong grasp of statistics, probability, linear algebra and core ML concepts.\n"
            "Hands-on familiarity with scikit-learn and at least one deep learning framework.\n"
            "Basic exposure to Docker and cloud platforms.\n"
        )
        resume_text = (
            "Skills\nPython, SQL, scikit-learn\n"
            "Projects\nBuilt a classification model with Python and scikit-learn.\n"
        )

        job = extract_job_skills(job_text)
        resume = extract_resume_skills(resume_text)
        result = assess_candidate(job, resume)

        required = {item.skill_id: item for item in result.required.matched + result.required.missing}
        self.assertTrue({
            "python", "data-structures-algorithms", "sql", "statistics",
            "probability", "linear-algebra", "machine-learning", "scikit-learn",
            "deep-learning",
        }.issubset(required))
        self.assertEqual(required["python"].requirement_class, "Required")
        self.assertEqual(required["sql"].requirement_class, "Required")
        self.assertEqual(
            {item.skill_id for item in result.contextual.not_detected},
            {"docker", "cloud-computing"},
        )
        self.assertEqual(result.coverage.required_count, len(required))
        self.assertEqual(result.coverage.matched_count, 3)
        self.assertAlmostEqual(result.coverage.percentage, 3 / len(required) * 100)

    def test_python_full_stack_regression_preserves_frameworks_and_unknown_denominator(self):
        # This separate synthetic fixture reflects the reported 1-of-3 result.
        # It is not a replay of the unavailable original resume document.
        job_text = (
            "Required Qualifications\n"
            "Solid proficiency in Python and strong communication skills.\n"
            "Working knowledge of Flask.\n"
            "Responsibilities\n"
            "Django is used in the application stack.\n"
            "FastAPI supports one service.\n"
            "Required Skills\n"
            "Experience with LLM APIs is required.\n"
        )
        resume_text = (
            "Skills\nPython, Django, JavaScript, React\n"
            "Projects\nBuilt a Django site using JavaScript and React.\n"
        )

        job = extract_job_skills(job_text)
        resume = extract_resume_skills(resume_text)
        result = assess_candidate(job, resume)

        recognized_required_ids = {
            item.skill_id
            for item in result.required.matched + result.required.missing
        }
        self.assertEqual(
            recognized_required_ids,
            {"python", "flask"},
        )
        self.assertEqual(
            [item.skill_id for item in result.required.matched],
            ["python"],
        )
        self.assertEqual(
            {item.skill_id for item in result.required.missing},
            {"flask"},
        )
        self.assertEqual(result.coverage.status, "calculated")
        self.assertEqual(result.coverage.matched_count, 1)
        self.assertEqual(result.coverage.required_count, 2)
        self.assertAlmostEqual(result.coverage.percentage, 50.0)
        self.assertEqual(
            [item.skill_id for item in result.soft.required.missing],
            ["communication"],
        )
        self.assertEqual(result.soft.coverage.status, "calculated")
        self.assertEqual(result.soft.coverage.matched_count, 0)
        self.assertEqual(result.soft.coverage.required_count, 1)
        self.assertEqual(result.soft.coverage.percentage, 0.0)

        django_job = [item for item in job.mentions if item.skill_id == "django"]
        fastapi_job = [item for item in job.mentions if item.skill_id == "fastapi"]
        self.assertEqual(len(django_job), 1)
        self.assertEqual(len(fastapi_job), 1)
        self.assertEqual(django_job[0].status, "recognized")
        self.assertEqual(fastapi_job[0].status, "recognized")
        django_contextual = {
            item.skill_id: item
            for item in result.contextual.overlapping
        }
        self.assertIn("django", django_contextual)
        self.assertTrue(django_contextual["django"].resume_mentions)
        self.assertIn(
            "LLM APIs",
            {item.surface_text for item in result.review_candidates.job_mentions},
        )
        self.assertNotIn("LLM APIs", {item.canonical_name for item in result.required.missing})

        django_resume = [item for item in resume.mentions if item.skill_id == "django"]
        self.assertTrue(django_resume)
        self.assertTrue(all(item.context for item in django_resume))

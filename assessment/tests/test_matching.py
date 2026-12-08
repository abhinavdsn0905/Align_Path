from django.test import SimpleTestCase

from skills.types import ExtractionResult, SkillMention

from assessment.explanations import explain_assessment
from assessment.matching import assess_candidate


def make_mention(
    surface,
    skill_id=None,
    canonical_name=None,
    requirement_class=None,
    *,
    status="recognized",
    start=0,
    end=None,
    section="Uncategorized",
    evidence_type=None,
    classification_reason=None,
):
    """Create a small source mention for focused assessment tests."""
    return SkillMention(
        surface_text=surface,
        start=start,
        end=end if end is not None else start + len(surface),
        context=f"Example context containing {surface}.",
        status=status,
        extraction_method="alias" if status == "recognized" else "context_cue",
        section=section,
        skill_id=skill_id,
        canonical_name=canonical_name,
        matched_alias=surface if status == "recognized" else None,
        requirement_class=requirement_class,
        classification_reason=classification_reason,
        review_reason=None if status == "recognized" else "not_in_vocabulary",
        evidence_type=evidence_type,
    )


def extraction_result(*mentions):
    return ExtractionResult(mentions=tuple(mentions))


class AssessmentMatchingTests(SimpleTestCase):
    def test_categories_matched_missing_contextual_and_additional_are_separate(self):
        job = extraction_result(
            make_mention("Python", "python", "Python", "Required"),
            make_mention("SQL", "sql", "SQL", "Required", start=20),
            make_mention("Docker", "docker", "Docker", "Preferred", start=40),
            make_mention("Power BI", "power-bi", "Power BI", "Preferred", start=50),
            make_mention("AWS", "aws", "AWS", "Contextual/Uncertain", start=60),
            make_mention("Tableau", "tableau", "Tableau", "Contextual/Uncertain", start=70),
        )
        resume = extraction_result(
            make_mention("Python", "python", "Python", start=5, section="Skills"),
            make_mention("Docker", "docker", "Docker", start=30, section="Projects"),
            make_mention("Figma", "figma", "Figma", start=50, section="Skills"),
            make_mention("AWS", "aws", "AWS", start=60, section="Experience"),
        )

        result = assess_candidate(job, resume)

        self.assertEqual([item.skill_id for item in result.required.matched], ["python"])
        self.assertEqual([item.skill_id for item in result.required.missing], ["sql"])
        self.assertEqual([item.skill_id for item in result.preferred.matched], ["docker"])
        self.assertEqual([item.skill_id for item in result.preferred.missing], ["power-bi"])
        self.assertEqual([item.skill_id for item in result.contextual.overlapping], ["aws"])
        self.assertEqual([item.skill_id for item in result.contextual.not_detected], ["tableau"])
        self.assertEqual([item.skill_id for item in result.additional], ["figma"])

    def test_aliases_and_repeated_mentions_count_once_by_canonical_id(self):
        job = extraction_result(
            make_mention("Python", "python", "Python", "Required"),
            make_mention("Python 3", "python", "Python", "Required", start=20),
        )
        resume = extraction_result(
            make_mention("Py", "python", "Python", start=10),
            make_mention("Python", "python", "Python", start=30),
            make_mention("Python 3", "python", "Python", start=50),
        )

        result = assess_candidate(job, resume)

        self.assertEqual(result.coverage.matched_count, 1)
        self.assertEqual(result.coverage.required_count, 1)
        self.assertEqual(result.coverage.percentage, 100.0)
        self.assertEqual(len(result.required.matched), 1)
        self.assertEqual(len(result.required.matched[0].job_mentions), 2)
        self.assertEqual(len(result.required.matched[0].resume_mentions), 3)

    def test_matching_uses_ids_not_names_or_surface_text(self):
        job = extraction_result(make_mention("JS", "javascript", "JavaScript", "Required"))
        resume = extraction_result(make_mention("JavaScript", "different-id", "JavaScript"))

        result = assess_candidate(job, resume)

        self.assertEqual(result.required.matched, ())
        self.assertEqual(len(result.required.missing), 1)
        self.assertEqual([item.skill_id for item in result.additional], ["different-id"])

    def test_group_precedence_is_required_then_preferred_then_contextual(self):
        job = extraction_result(
            make_mention(
                "Python", "python", "Python", "Contextual/Uncertain",
                classification_reason="no_clear_requirement_cue",
            ),
            make_mention(
                "Py", "python", "Python", "Preferred", start=20,
                classification_reason="explicit_preferred_cue",
            ),
            make_mention(
                "Python 3", "python", "Python", "Required", start=40,
                classification_reason="explicit_required_cue",
            ),
            make_mention("SQL", "sql", "SQL", "Preferred", start=60),
            make_mention("Docker", "docker", "Docker", "Contextual/Uncertain", start=80),
        )

        result = assess_candidate(job, extraction_result())

        self.assertEqual([item.skill_id for item in result.required.missing], ["python"])
        self.assertEqual([item.skill_id for item in result.preferred.missing], ["sql"])
        self.assertEqual([item.skill_id for item in result.contextual.not_detected], ["docker"])
        self.assertEqual(
            [item.requirement_class for item in result.required.missing[0].job_mentions],
            ["Contextual/Uncertain", "Preferred", "Required"],
        )

    def test_conflicting_individual_occurrence_stays_uncertain(self):
        job = extraction_result(
            make_mention(
                "Python", "python", "Python", "Contextual/Uncertain",
                classification_reason="conflicting_requirement_cues",
            )
        )

        result = assess_candidate(job, extraction_result())

        self.assertEqual(result.coverage.status, "unavailable")
        self.assertEqual(result.coverage.required_count, 0)
        self.assertEqual(result.contextual.not_detected[0].skill_id, "python")
        self.assertEqual(
            result.contextual.not_detected[0].job_mentions[0].classification_reason,
            "conflicting_requirement_cues",
        )

    def test_unknown_candidates_are_review_only_and_never_count(self):
        job_candidate = make_mention("Rust", status="candidate", requirement_class="Required")
        resume_candidate = make_mention("Rust", status="candidate")
        resume_python = make_mention("Python", "python", "Python")

        result = assess_candidate(
            extraction_result(job_candidate),
            extraction_result(resume_candidate, resume_python),
        )

        self.assertEqual(result.coverage.status, "unavailable")
        self.assertEqual(result.required.matched, ())
        self.assertEqual(result.review_candidates.job_mentions, (job_candidate,))
        self.assertEqual(result.review_candidates.resume_mentions, (resume_candidate,))
        self.assertEqual([item.skill_id for item in result.additional], ["python"])

    def test_required_skill_with_no_resume_match_has_calculated_zero_percent(self):
        job = extraction_result(make_mention("SQL", "sql", "SQL", "Required"))

        result = assess_candidate(job, extraction_result())

        self.assertEqual(result.coverage.status, "calculated")
        self.assertEqual(result.coverage.matched_count, 0)
        self.assertEqual(result.coverage.required_count, 1)
        self.assertEqual(result.coverage.percentage, 0.0)
        self.assertIsNone(result.coverage.unavailable_reason)

    def test_zero_required_skills_has_explicit_unavailable_coverage(self):
        job = extraction_result(
            make_mention("Docker", "docker", "Docker", "Preferred"),
            make_mention("AWS", "aws", "AWS", "Contextual/Uncertain", start=20),
        )

        result = assess_candidate(job, extraction_result())

        self.assertEqual(result.coverage.status, "unavailable")
        self.assertEqual(result.coverage.matched_count, 0)
        self.assertEqual(result.coverage.required_count, 0)
        self.assertIsNone(result.coverage.percentage)
        self.assertTrue(result.coverage.unavailable_reason)

    def test_empty_inputs_produce_a_valid_empty_assessment(self):
        result = assess_candidate(extraction_result(), extraction_result())

        self.assertEqual(result.job_mentions, ())
        self.assertEqual(result.resume_mentions, ())
        self.assertEqual(result.coverage.status, "unavailable")
        self.assertEqual(result.required.matched, ())
        self.assertEqual(result.additional, ())
        self.assertEqual(result.review_candidates.job_mentions, ())

    def test_all_original_mentions_and_evidence_provenance_are_preserved(self):
        job_mentions = (
            make_mention(
                "Python", "python", "Python", "Required", start=12,
                section="Required", classification_reason="explicit_required_cue",
            ),
            make_mention(
                "Py", "python", "Python", "Preferred", start=70,
                section="Preferred", classification_reason="explicit_preferred_cue",
            ),
        )
        resume_mentions = (
            make_mention(
                "Python", "python", "Python", start=25,
                section="Projects", evidence_type="context_only",
            ),
            make_mention(
                "Py", "python", "Python", start=80,
                section="Uncategorized", evidence_type="uncategorized",
            ),
        )

        result = assess_candidate(
            extraction_result(*job_mentions),
            extraction_result(*resume_mentions),
        )
        comparison = result.required.matched[0]

        self.assertEqual(result.job_mentions, job_mentions)
        self.assertEqual(result.resume_mentions, resume_mentions)
        self.assertEqual(comparison.job_mentions, job_mentions)
        self.assertEqual(comparison.resume_mentions, resume_mentions)
        self.assertEqual(comparison.resume_mentions[0].start, 25)
        self.assertEqual(comparison.resume_mentions[0].section, "Projects")
        self.assertEqual(comparison.resume_mentions[0].context, "Example context containing Python.")
        self.assertEqual(comparison.resume_mentions[0].evidence_type, "context_only")
        self.assertEqual(comparison.resume_mentions[1].section, "Uncategorized")

    def test_assessment_invariants_hold_for_distinct_skill_ids(self):
        job = extraction_result(
            make_mention("Python", "python", "Python", "Required"),
            make_mention("Py", "python", "Python", "Required", start=20),
            make_mention("SQL", "sql", "SQL", "Required", start=40),
            make_mention("Docker", "docker", "Docker", "Preferred", start=60),
        )
        resume = extraction_result(
            make_mention("Python", "python", "Python"),
            make_mention("Figma", "figma", "Figma", start=30),
        )

        result = assess_candidate(job, resume)
        matched_ids = {item.skill_id for item in result.required.matched}
        missing_ids = {item.skill_id for item in result.required.missing}
        all_job_required_ids = matched_ids | missing_ids

        self.assertFalse(matched_ids & missing_ids)
        self.assertEqual(len(all_job_required_ids), 2)
        self.assertEqual(result.coverage.matched_count, len(matched_ids))
        self.assertEqual(result.coverage.required_count, len(all_job_required_ids))
        self.assertEqual(
            result.coverage.percentage,
            len(matched_ids) / len(all_job_required_ids) * 100,
        )
        self.assertEqual(
            len(result.required.matched) + len(result.required.missing),
            len(all_job_required_ids),
        )

    def test_explanations_are_deterministic_and_non_predictive(self):
        job = extraction_result(make_mention("Python", "python", "Python", "Required"))
        result = assess_candidate(
            job,
            extraction_result(make_mention("Python", "python", "Python")),
        )

        first = explain_assessment(result)
        explanation = " ".join(first).casefold()

        self.assertEqual(first, explain_assessment(result))
        self.assertIn("1 of 1 distinct skills", explanation)
        self.assertIn("do not verify proficiency", explanation)
        self.assertIn("do not predict hiring outcomes", explanation)

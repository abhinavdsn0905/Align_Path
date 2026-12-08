"""Compare extracted canonical skill IDs without assigning weights."""

from skills.types import ExtractionResult

from .types import (
    AdditionalSkill,
    AssessmentResult,
    ContextualResults,
    Coverage,
    RequirementResults,
    ReviewCandidates,
    SkillComparison,
    SkillGroupAssessment,
)


_REQUIREMENT_PRIORITY = {
    "Contextual/Uncertain": 1,
    "Preferred": 2,
    "Required": 3,
}
_UNCERTAIN = "Contextual/Uncertain"


def assess_candidate(job_result, resume_result):
    """Compare Phase 3 extraction results separately for technical and soft skills.

    Repeated occurrences are retained as evidence while each canonical skill ID
    appears once in its category comparison and coverage calculation. Review
    candidates have no canonical ID and never enter official matching.
    """
    if not isinstance(job_result, ExtractionResult):
        raise TypeError("job_result must be a Phase 3 ExtractionResult.")
    if not isinstance(resume_result, ExtractionResult):
        raise TypeError("resume_result must be a Phase 3 ExtractionResult.")

    job_mentions = tuple(job_result.mentions)
    resume_mentions = tuple(resume_result.mentions)

    technical_group = _assess_skill_group(job_mentions, resume_mentions, "technical")
    soft_group = _assess_skill_group(job_mentions, resume_mentions, "soft")

    candidates = ReviewCandidates(
        job_mentions=tuple(
            mention for mention in job_mentions if mention.status == "candidate"
        ),
        resume_mentions=tuple(
            mention for mention in resume_mentions if mention.status == "candidate"
        ),
    )

    result = AssessmentResult(
        job_mentions=job_mentions,
        resume_mentions=resume_mentions,
        required=technical_group.required,
        preferred=technical_group.preferred,
        contextual=technical_group.contextual,
        additional=technical_group.additional,
        review_candidates=candidates,
        coverage=technical_group.coverage,
        soft=soft_group,
    )
    _check_group_invariants(
        technical_group,
        [m for m in job_mentions if (getattr(m, "skill_type", "technical") or "technical") != "soft"],
        "technical",
    )
    _check_group_invariants(
        soft_group,
        [m for m in job_mentions if getattr(m, "skill_type", "technical") == "soft"],
        "soft",
    )
    return result


def _assess_skill_group(job_mentions, resume_mentions, target_type):
    """Assess one category ('technical' or 'soft') independently."""
    def matches_type(mention):
        m_type = getattr(mention, "skill_type", "technical") or "technical"
        return m_type == "soft" if target_type == "soft" else m_type != "soft"

    job_groups = _group_recognized_mentions([m for m in job_mentions if matches_type(m)])
    resume_groups = _group_recognized_mentions([m for m in resume_mentions if matches_type(m)])

    matched_required = []
    missing_required = []
    matched_preferred = []
    missing_preferred = []
    contextual_overlapping = []
    contextual_not_detected = []

    for skill_id in sorted(job_groups):
        occurrences = tuple(job_groups[skill_id])
        requirement_class = _group_requirement_class(occurrences)
        resume_occurrences = tuple(resume_groups.get(skill_id, ()))
        comparison = SkillComparison(
            skill_id=skill_id,
            canonical_name=_canonical_name(skill_id, occurrences),
            requirement_class=requirement_class,
            job_mentions=occurrences,
            resume_mentions=resume_occurrences,
            skill_type=target_type,
        )
        detected = bool(resume_occurrences)

        if requirement_class == "Required":
            (matched_required if detected else missing_required).append(comparison)
        elif requirement_class == "Preferred":
            (matched_preferred if detected else missing_preferred).append(comparison)
        elif detected:
            contextual_overlapping.append(comparison)
        else:
            contextual_not_detected.append(comparison)

    recognized_job_ids = set(job_groups)
    additional = tuple(
        AdditionalSkill(
            skill_id=skill_id,
            canonical_name=_canonical_name(skill_id, tuple(resume_groups[skill_id])),
            resume_mentions=tuple(resume_groups[skill_id]),
            skill_type=target_type,
        )
        for skill_id in sorted(set(resume_groups) - recognized_job_ids)
    )

    required = RequirementResults(
        matched=tuple(matched_required),
        missing=tuple(missing_required),
    )
    preferred = RequirementResults(
        matched=tuple(matched_preferred),
        missing=tuple(missing_preferred),
    )
    contextual = ContextualResults(
        overlapping=tuple(contextual_overlapping),
        not_detected=tuple(contextual_not_detected),
    )
    coverage = _calculate_coverage(required, target_type)
    return SkillGroupAssessment(
        required=required,
        preferred=preferred,
        contextual=contextual,
        additional=additional,
        coverage=coverage,
    )


def _group_recognized_mentions(mentions):
    """Group only confirmed mentions that carry a canonical ID."""
    groups = {}
    for mention in mentions:
        if mention.status == "recognized" and mention.skill_id:
            groups.setdefault(mention.skill_id, []).append(mention)
    return groups


def _group_requirement_class(job_mentions):
    """Apply Required > Preferred > Contextual at the grouped-skill level."""
    classes = [
        mention.requirement_class
        if mention.requirement_class in _REQUIREMENT_PRIORITY
        else _UNCERTAIN
        for mention in job_mentions
    ]
    return max(classes, key=lambda item: _REQUIREMENT_PRIORITY[item])


def _canonical_name(skill_id, mentions):
    for mention in mentions:
        if mention.canonical_name:
            return mention.canonical_name
    return skill_id


def _calculate_coverage(required, target_type="technical"):
    required_count = len(required.matched) + len(required.missing)
    matched_count = len(required.matched)
    if required_count == 0:
        label = "soft" if target_type == "soft" else "technical"
        return Coverage(
            status="unavailable",
            matched_count=0,
            required_count=0,
            percentage=None,
            unavailable_reason=(
                f"No recognized Required {label} canonical skill IDs were found in the job description."
            ),
        )

    return Coverage(
        status="calculated",
        matched_count=matched_count,
        required_count=required_count,
        percentage=matched_count / required_count * 100,
    )


def _check_group_invariants(group, job_mentions, label):
    """Fail clearly if a future code change breaks a category partition."""
    required_ids = {item.skill_id for item in group.required.matched + group.required.missing}
    preferred_ids = {item.skill_id for item in group.preferred.matched + group.preferred.missing}
    contextual_ids = {
        item.skill_id
        for item in group.contextual.overlapping + group.contextual.not_detected
    }
    category_ids = [required_ids, preferred_ids, contextual_ids]
    if any(category_ids[left] & category_ids[right] for left in range(3) for right in range(left + 1, 3)):
        raise ValueError(f"A {label} job skill must belong to exactly one grouped requirement category.")

    recognized_job_ids = {
        mention.skill_id
        for mention in job_mentions
        if mention.status == "recognized" and mention.skill_id
    }
    if set.union(*category_ids) != recognized_job_ids:
        raise ValueError(f"Every recognized {label} job skill must appear in exactly one result category.")

    additional_ids = {item.skill_id for item in group.additional}
    if additional_ids & recognized_job_ids:
        raise ValueError(f"An Additional {label} skill cannot also be a recognized job skill.")

    matched_req_ids = {item.skill_id for item in group.required.matched}
    missing_req_ids = {item.skill_id for item in group.required.missing}
    if matched_req_ids & missing_req_ids:
        raise ValueError(f"A required {label} skill cannot be both matched and missing.")

    required_count = len(matched_req_ids) + len(missing_req_ids)
    if group.coverage.required_count != required_count:
        raise ValueError(f"Coverage denominator does not match distinct Required {label} skill IDs.")
    if group.coverage.matched_count != len(matched_req_ids):
        raise ValueError(f"Coverage numerator does not match matched Required {label} skill IDs.")

    if required_count == 0:
        if group.coverage.status != "unavailable" or group.coverage.percentage is not None:
            raise ValueError(f"Coverage must be unavailable when there are no Required {label} skills.")
    else:
        expected = len(matched_req_ids) / required_count * 100
        if group.coverage.status != "calculated" or group.coverage.percentage != expected:
            raise ValueError(f"Coverage percentage does not match its {label} counts.")

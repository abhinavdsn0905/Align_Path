"""Result structures for the deterministic matching service."""

from dataclasses import dataclass, field
from typing import Optional, Tuple

from skills.types import SkillMention


@dataclass(frozen=True)
class SkillComparison:
    """One unique job skill and its source mentions in both documents."""

    skill_id: str
    canonical_name: str
    requirement_class: str
    job_mentions: Tuple[SkillMention, ...]
    resume_mentions: Tuple[SkillMention, ...]
    skill_type: str = "technical"


@dataclass(frozen=True)
class RequirementResults:
    """Matched and not-detected skills in one job requirement category."""

    matched: Tuple[SkillComparison, ...] = ()
    missing: Tuple[SkillComparison, ...] = ()


@dataclass(frozen=True)
class ContextualResults:
    """Contextual job skills, kept outside required and preferred coverage."""

    overlapping: Tuple[SkillComparison, ...] = ()
    not_detected: Tuple[SkillComparison, ...] = ()


@dataclass(frozen=True)
class AdditionalSkill:
    """A recognized resume skill absent from recognized job-description skills."""

    skill_id: str
    canonical_name: str
    resume_mentions: Tuple[SkillMention, ...]
    skill_type: str = "technical"


@dataclass(frozen=True)
class ReviewCandidates:
    """Unrecognized phrases retained for review and excluded from matching."""

    job_mentions: Tuple[SkillMention, ...] = ()
    resume_mentions: Tuple[SkillMention, ...] = ()


@dataclass(frozen=True)
class Coverage:
    """Required-skill coverage and its explicit calculation status."""

    status: str
    matched_count: int
    required_count: int
    percentage: Optional[float]
    unavailable_reason: Optional[str] = None


@dataclass(frozen=True)
class SkillGroupAssessment:
    """Assessment partition and coverage for one skill category (technical or soft)."""

    required: RequirementResults = field(default_factory=RequirementResults)
    preferred: RequirementResults = field(default_factory=RequirementResults)
    contextual: ContextualResults = field(default_factory=ContextualResults)
    additional: Tuple[AdditionalSkill, ...] = ()
    coverage: Coverage = field(
        default_factory=lambda: Coverage(
            status="unavailable",
            matched_count=0,
            required_count=0,
            percentage=None,
            unavailable_reason="No recognized Required canonical skill IDs were found in the job description.",
        )
    )


@dataclass(frozen=True)
class AssessmentResult:
    """Complete comparison with separate technical and soft skill assessments."""

    job_mentions: Tuple[SkillMention, ...]
    resume_mentions: Tuple[SkillMention, ...]
    required: RequirementResults
    preferred: RequirementResults
    contextual: ContextualResults
    additional: Tuple[AdditionalSkill, ...]
    review_candidates: ReviewCandidates
    coverage: Coverage
    soft: SkillGroupAssessment = field(default_factory=SkillGroupAssessment)

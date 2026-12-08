"""Convert validated shadow LLM extractions into isolated ExtractionResult objects."""

from assessment import assess_candidate
from skills.types import ExtractionResult, SkillMention
from skills.vocabulary import load_vocabulary


CATEGORY_TO_SECTION = {
    "skills_list": "Skills",
    "projects": "Projects",
    "experience": "Professional Experience",
    "training": "Training",
    "education": "Education",
    "certifications": "Certifications",
    "summary": "Summary",
    "accomplishments": "Accomplishments",
    "uncategorized": "Uncategorized",
    "other": "Other / Unclassified",
}


def canonical_section_for_category(category):
    """Map an LLM evidence_category value onto the deterministic section taxonomy."""
    return CATEGORY_TO_SECTION.get(category or "", "Uncategorized")


def llm_cv_to_extraction_result(validated_cv, vocabulary=None):
    """Build an isolated ExtractionResult from validated CV records."""
    vocabulary = vocabulary or load_vocabulary()
    names_by_id = {d.skill_id: d.canonical_name for d in vocabulary.definitions}
    types_by_id = {d.skill_id: d.skill_type for d in vocabulary.definitions}
    mentions = []
    for item in validated_cv.get("skills", []):
        skill_id = item.get("canonical_skill_id") or None
        section = canonical_section_for_category(item.get("evidence_category"))
        skill_type = types_by_id.get(skill_id, item.get("skill_category", "technical"))
        mentions.append(
            SkillMention(
                surface_text=item["phrase"],
                start=item["start"],
                end=item["end"],
                context=item["evidence_excerpt"],
                status="recognized" if skill_id else "candidate",
                extraction_method="llm_shadow",
                section=section,
                section_heading=item.get("section_heading") or None,
                skill_id=skill_id,
                canonical_name=names_by_id.get(skill_id, skill_id) if skill_id else None,
                evidence_type=item.get("evidence_type"),
                skill_type=skill_type,
            )
        )
    for item in validated_cv.get("review_candidates", []):
        mentions.append(
            SkillMention(
                surface_text=item["phrase"],
                start=item["start"],
                end=item["end"],
                context=item["evidence_excerpt"],
                status="candidate",
                extraction_method="llm_shadow",
                section="Other / Unclassified" if item.get("section_heading") else "Uncategorized",
                section_heading=item.get("section_heading") or None,
                review_reason=item.get("review_type") or "unrecognized",
                skill_type=item.get("skill_category", "technical"),
            )
        )
    mentions.sort(key=lambda m: (m.start, m.end, m.status))
    return ExtractionResult(mentions=tuple(mentions))


def llm_jd_to_extraction_result(validated_jd, vocabulary=None):
    """Build an isolated ExtractionResult from validated JD skill requirements."""
    vocabulary = vocabulary or load_vocabulary()
    names_by_id = {d.skill_id: d.canonical_name for d in vocabulary.definitions}
    types_by_id = {d.skill_id: d.skill_type for d in vocabulary.definitions}
    mentions = []
    for item in validated_jd.get("requirements", []):
        skill_id = item.get("canonical_skill_id") or None
        req_class = item.get("requirement_class") or "Contextual/Uncertain"
        skill_type = types_by_id.get(skill_id, item.get("skill_category", "technical"))
        mentions.append(
            SkillMention(
                surface_text=item["phrase"],
                start=item["start"],
                end=item["end"],
                context=item["evidence_excerpt"],
                status="recognized" if skill_id else "candidate",
                extraction_method="llm_shadow",
                section=req_class,
                section_heading=item.get("section_heading") or None,
                skill_id=skill_id,
                canonical_name=names_by_id.get(skill_id, skill_id) if skill_id else None,
                requirement_class=req_class,
                skill_type=skill_type,
            )
        )
    for item in validated_jd.get("review_candidates", []):
        mentions.append(
            SkillMention(
                surface_text=item["phrase"],
                start=item["start"],
                end=item["end"],
                context=item["evidence_excerpt"],
                status="candidate",
                extraction_method="llm_shadow",
                section="Contextual/Uncertain",
                section_heading=item.get("section_heading") or None,
                requirement_class="Contextual/Uncertain",
                review_reason=item.get("review_type") or "unrecognized",
                skill_type=item.get("skill_category", "technical"),
            )
        )
    mentions.sort(key=lambda m: (m.start, m.end, m.status))
    return ExtractionResult(mentions=tuple(mentions))


def _coverage_dict(coverage):
    return {
        "status": coverage.status,
        "matched_count": coverage.matched_count,
        "required_count": coverage.required_count,
        "percentage": coverage.percentage,
    }


def shadow_assessment_diff(deterministic_job, deterministic_resume, llm_job, llm_resume, vocabulary=None):
    """Compare official deterministic matching with shadow-LLM matching read-only."""
    official = assess_candidate(deterministic_job, deterministic_resume)
    shadow_job = llm_jd_to_extraction_result(llm_job, vocabulary=vocabulary)
    shadow_resume = llm_cv_to_extraction_result(llm_resume, vocabulary=vocabulary)
    shadow = assess_candidate(shadow_job, shadow_resume)
    return {
        "official_required_coverage": _coverage_dict(official.coverage),
        "shadow_required_coverage": _coverage_dict(shadow.coverage),
        "official_soft_coverage": _coverage_dict(official.soft.coverage),
        "shadow_soft_coverage": _coverage_dict(shadow.soft.coverage),
    }

"""Convert assessment dataclasses to small JSON-safe session values."""

from dataclasses import asdict


MAX_STORED_EXCERPT_CHARS = 240


def _bounded_mention(mention):
    data = asdict(mention)
    excerpt = data.get("context") or ""
    if len(excerpt) > MAX_STORED_EXCERPT_CHARS:
        excerpt = excerpt[: MAX_STORED_EXCERPT_CHARS - 1].rstrip() + "…"
    data["context"] = excerpt
    if data.get("evidence_type"):
        data["evidence_type"] = data["evidence_type"].replace("_", " ").title()
    return data


def _comparison(item):
    return {
        "skill_id": item.skill_id,
        "canonical_name": item.canonical_name,
        "requirement_class": item.requirement_class,
        "skill_type": getattr(item, "skill_type", "technical"),
        "job_mentions": _unique_mentions(item.job_mentions),
        "resume_mentions": _unique_mentions(item.resume_mentions),
    }


def _unique_mentions(mentions):
    """Keep one display excerpt when repeated detections share the same context."""
    selected = []
    seen = set()
    for mention in mentions:
        key = (
            mention.section,
            mention.evidence_type,
            mention.context,
        )
        if key in seen:
            continue
        seen.add(key)
        selected.append(_bounded_mention(mention))
    return selected


def _requirement_group(group):
    return {
        "matched": [_comparison(item) for item in group.matched],
        "missing": [_comparison(item) for item in group.missing],
    }


def _additional_list(items):
    return [
        {
            "skill_id": item.skill_id,
            "canonical_name": item.canonical_name,
            "skill_type": getattr(item, "skill_type", "technical"),
            "resume_mentions": _unique_mentions(item.resume_mentions),
        }
        for item in items
    ]


def _non_skill_criteria_payload(criteria):
    if criteria is None:
        return None
    return {
        "education_requirements": [
            {
                "text": item.text,
                "section": item.section,
                "section_heading": item.section_heading,
                "requirement_class": item.requirement_class,
            }
            for item in criteria.education_requirements
        ],
        "experience_requirements": [
            {
                "text": item.text,
                "section": item.section,
                "section_heading": item.section_heading,
                "requirement_class": item.requirement_class,
            }
            for item in criteria.experience_requirements
        ],
        "certification_requirements": [
            {
                "text": item.text,
                "section": item.section,
                "section_heading": item.section_heading,
                "requirement_class": item.requirement_class,
            }
            for item in criteria.certification_requirements
        ],
        "eligibility_requirements": [
            {
                "text": item.text,
                "section": item.section,
                "section_heading": item.section_heading,
                "requirement_class": item.requirement_class,
            }
            for item in criteria.eligibility_requirements
        ],
    }


def assessment_to_payload(result, explanations, job_title="", non_skill_criteria=None):
    """Store only bounded extracted evidence and deterministic results, never source documents."""
    soft = result.soft
    review_job = _unique_mentions(result.review_candidates.job_mentions)
    review_resume = _unique_mentions(result.review_candidates.resume_mentions)
    tech_req_matched = len(result.required.matched)
    tech_req_missing = len(result.required.missing)
    tech_pref_matched = len(result.preferred.matched)
    tech_pref_missing = len(result.preferred.missing)
    soft_req_matched = len(soft.required.matched)
    soft_req_missing = len(soft.required.missing)
    soft_pref_matched = len(soft.preferred.matched)
    soft_pref_missing = len(soft.preferred.missing)

    payload = {
        "job_title": job_title,
        "coverage": asdict(result.coverage),
        "soft_coverage": asdict(soft.coverage),
        "explanations": list(explanations),
        "counts": {
            "technical_required_matched": tech_req_matched,
            "technical_required_missing": tech_req_missing,
            "technical_required_total": tech_req_matched + tech_req_missing,
            "technical_preferred_matched": tech_pref_matched,
            "technical_preferred_missing": tech_pref_missing,
            "technical_preferred_total": tech_pref_matched + tech_pref_missing,
            "soft_required_matched": soft_req_matched,
            "soft_required_missing": soft_req_missing,
            "soft_required_total": soft_req_matched + soft_req_missing,
            "soft_preferred_matched": soft_pref_matched,
            "soft_preferred_missing": soft_pref_missing,
            "soft_preferred_total": soft_pref_matched + soft_pref_missing,
            "additional_technical_total": len(result.additional),
            "additional_soft_total": len(soft.additional),
            "review_total": len(review_job) + len(review_resume),
        },
        "soft_skill_ids": sorted(
            {
                item.skill_id
                for item in (
                    *soft.required.matched,
                    *soft.required.missing,
                    *soft.preferred.matched,
                    *soft.preferred.missing,
                    *soft.contextual.overlapping,
                    *soft.contextual.not_detected,
                    *soft.additional,
                )
            }
        ),
        "required": _requirement_group(result.required),
        "preferred": _requirement_group(result.preferred),
        "contextual": {
            "overlapping": [_comparison(item) for item in result.contextual.overlapping],
            "not_detected": [_comparison(item) for item in result.contextual.not_detected],
        },
        "additional": _additional_list(result.additional),
        "soft": {
            "coverage": asdict(soft.coverage),
            "required": _requirement_group(soft.required),
            "preferred": _requirement_group(soft.preferred),
            "contextual": {
                "overlapping": [_comparison(item) for item in soft.contextual.overlapping],
                "not_detected": [_comparison(item) for item in soft.contextual.not_detected],
            },
            "additional": _additional_list(soft.additional),
        },
        "review_candidates": {
            "job_mentions": review_job,
            "resume_mentions": review_resume,
        },
    }
    if non_skill_criteria is not None:
        payload["non_skill_criteria"] = _non_skill_criteria_payload(non_skill_criteria)
    return payload

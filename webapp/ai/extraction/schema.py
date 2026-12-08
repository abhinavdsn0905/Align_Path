"""JSON response schemas and allowed labels for shadow extraction."""


SKILL_CATEGORIES = ("technical", "soft")
EVIDENCE_CATEGORIES = (
    "skills_list", "projects", "experience", "training", "education",
    "certifications", "summary", "accomplishments", "uncategorized", "other",
)
EVIDENCE_TYPES = (
    "listed_only", "project_context", "experience_context", "training_context",
    "education_mention", "certification_mention", "summary_mention",
    "accomplishment_mention", "uncategorized", "other_section_mention",
)
REQUIREMENT_CLASSES = ("Required", "Preferred", "Contextual/Uncertain")
CRITERION_TYPES = (
    "education_requirement", "experience_requirement",
    "certification_requirement", "eligibility_requirement",
    "other_criterion",
)


def _field(field_type):
    return {"type": field_type}


def _record(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


PROVENANCE_FIELDS = {
    "phrase": _field("string"),
    "start": _field("integer"),
    "end": _field("integer"),
    "evidence_excerpt": _field("string"),
    "excerpt_start": _field("integer"),
    "excerpt_end": _field("integer"),
    "section_heading": _field("string"),
}

CV_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "skills": {
            "type": "array",
            "items": _record({
                **PROVENANCE_FIELDS,
                "canonical_skill_id": _field("string"),
                "skill_category": {"type": "string", "enum": list(SKILL_CATEGORIES)},
                "evidence_category": {"type": "string", "enum": list(EVIDENCE_CATEGORIES)},
                "evidence_type": {"type": "string", "enum": list(EVIDENCE_TYPES)},
            }),
        },
        "ambiguous_candidates": {"type": "array", "items": _record(PROVENANCE_FIELDS)},
        "unrecognized_candidates": {"type": "array", "items": _record(PROVENANCE_FIELDS)},
    },
    "required": ["skills", "ambiguous_candidates", "unrecognized_candidates"],
    "additionalProperties": False,
}

JD_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "requirements": {
            "type": "array",
            "items": _record({
                **PROVENANCE_FIELDS,
                "canonical_skill_id": _field("string"),
                "skill_category": {"type": "string", "enum": list(SKILL_CATEGORIES)},
                "requirement_class": {"type": "string", "enum": list(REQUIREMENT_CLASSES)},
            }),
        },
        "other_criteria": {
            "type": "array",
            "items": _record({
                **PROVENANCE_FIELDS,
                "criterion_type": {"type": "string", "enum": list(CRITERION_TYPES)},
            }),
        },
        "ambiguous_candidates": {"type": "array", "items": _record(PROVENANCE_FIELDS)},
        "unrecognized_candidates": {"type": "array", "items": _record(PROVENANCE_FIELDS)},
    },
    "required": ["requirements", "other_criteria", "ambiguous_candidates", "unrecognized_candidates"],
    "additionalProperties": False,
}

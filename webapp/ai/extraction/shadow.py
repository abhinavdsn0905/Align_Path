"""Compare LLM extraction with deterministic output without changing it."""

from .adapter import canonical_section_for_category, shadow_assessment_diff


_CLASS_PRIORITY = {"Contextual/Uncertain": 1, "Preferred": 2, "Required": 3}


def compare_shadow_results(deterministic_job, deterministic_resume, llm_job, llm_resume, vocabulary=None):
    """Return disagreement details; inputs and official results are read-only."""
    resume_comparison = _skill_set_comparison(
        {item.skill_id for item in deterministic_resume.canonical_skills},
        {item["canonical_skill_id"] for item in llm_resume["skills"]},
    )
    job_comparison = _skill_set_comparison(
        {item.skill_id for item in deterministic_job.canonical_skills},
        {item["canonical_skill_id"] for item in llm_job["requirements"]},
    )

    deterministic_classes = _grouped_job_classes(deterministic_job.mentions)
    llm_classes = _grouped_llm_classes(llm_job["requirements"])
    class_disagreements = [
        {"skill_id": skill_id, "deterministic": deterministic_classes[skill_id], "llm": llm_classes[skill_id]}
        for skill_id in sorted(set(deterministic_classes) & set(llm_classes))
        if deterministic_classes[skill_id] != llm_classes[skill_id]
    ]

    section_disagreements = []
    for document_type, deterministic, llm_records in (
        ("resume", deterministic_resume.mentions, llm_resume["skills"]),
        ("job_description", deterministic_job.mentions, llm_job["requirements"]),
    ):
        deterministic_sections = _sections_by_skill(deterministic, document_type)
        llm_sections = _sections_by_skill(llm_records, document_type)
        for skill_id in sorted(set(deterministic_sections) & set(llm_sections)):
            if deterministic_sections[skill_id] != llm_sections[skill_id]:
                section_disagreements.append({
                    "document": document_type,
                    "skill_id": skill_id,
                    "deterministic_sections": sorted(deterministic_sections[skill_id]),
                    "llm_sections": sorted(llm_sections[skill_id]),
                })

    return {
        "resume_skills": resume_comparison,
        "job_skills": job_comparison,
        "requirement_class_disagreements": class_disagreements,
        "evidence_section_disagreements": section_disagreements,
        "assessment_diff": shadow_assessment_diff(
            deterministic_job, deterministic_resume, llm_job, llm_resume, vocabulary=vocabulary
        ),
    }


def _skill_set_comparison(deterministic_ids, llm_ids):
    return {
        "both": sorted(deterministic_ids & llm_ids),
        "deterministic_only": sorted(deterministic_ids - llm_ids),
        "llm_only": sorted(llm_ids - deterministic_ids),
    }


def _grouped_job_classes(mentions):
    grouped = {}
    for mention in mentions:
        if mention.status != "recognized" or not mention.skill_id:
            continue
        requirement = mention.requirement_class or "Contextual/Uncertain"
        grouped[mention.skill_id] = max(
            grouped.get(mention.skill_id, requirement), requirement,
            key=lambda label: _CLASS_PRIORITY.get(label, 1),
        )
    return grouped


def _grouped_llm_classes(records):
    grouped = {}
    for item in records:
        skill_id = item["canonical_skill_id"]
        if not skill_id:
            continue
        requirement = item["requirement_class"]
        grouped[skill_id] = max(
            grouped.get(skill_id, requirement), requirement,
            key=lambda label: _CLASS_PRIORITY[label],
        )
    return grouped


def _sections_by_skill(records, document_type):
    grouped = {}
    for item in records:
        if getattr(item, "status", "recognized") != "recognized":
            continue
        skill_id = getattr(item, "skill_id", None) or item.get("canonical_skill_id")
        if not skill_id:
            continue
        if hasattr(item, "section"):
            section = "Skills" if item.section == "Tools & Platforms" else item.section
        elif document_type == "resume":
            section = canonical_section_for_category(item.get("evidence_category"))
        else:
            section = item.get("requirement_class") or "Contextual/Uncertain"
        grouped.setdefault(skill_id, set()).add(section)
    return grouped

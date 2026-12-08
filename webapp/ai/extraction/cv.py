"""Prompt the configured provider for contextual CV technical and soft skill evidence."""

import json

from skills.vocabulary import load_vocabulary

from .schema import CV_RESPONSE_SCHEMA


CV_SYSTEM_INSTRUCTION = """Extract technical and soft skill mentions from the supplied CV text only.
Use context to classify each mention as skill_category 'technical' (languages,
frameworks, libraries, databases, cloud, dev tools, ML/AI, technical methods) or
'soft' (communication, teamwork, leadership, problem solving, time management,
attention to detail, critical thinking, adaptability). For example, 'Developed
REST APIs using Django' yields technical skills; 'Worked collaboratively with a
development team' indicates soft skill teamwork.
Return every individual occurrence, including repeated mentions. Preserve exact
source phrases, offsets and excerpts. Classify evidence by its actual source
section (skills_list vs projects, experience, training, education,
certifications, summary, accomplishments); a Skills list is not proof of
proficiency. Map to approved_skills canonical_skill_id only when clearly
supported; for valid out-of-vocabulary skills, use canonical_skill_id '' while
preserving skill_category and provenance. Place ambiguous short terms (C, R, Go,
ML, DSA) lacking clear technical context into ambiguous_candidates. Do not
classify degree titles or employment eligibility as skills. Ignore redaction
markers. Return only JSON matching the requested schema."""


def extract_cv_with_llm(text, provider, vocabulary=None):
    vocabulary = vocabulary or load_vocabulary()
    prompt = _prompt(text, vocabulary)
    return provider.generate(prompt, CV_SYSTEM_INSTRUCTION, CV_RESPONSE_SCHEMA)


def _prompt(text, vocabulary):
    approved_skills = [
        {
            "canonical_skill_id": item.skill_id,
            "canonical_name": item.canonical_name,
            "skill_category": item.skill_type,
            "aliases": list(item.aliases),
        }
        for item in vocabulary.definitions
    ]
    return json.dumps(
        {
            "task": "Extract CV technical and soft skill occurrences and their source evidence.",
            "offset_rules": (
                "Offsets are zero-based Python string indices into document_text; "
                "end positions are exclusive. excerpt offsets refer to the same text."
            ),
            "evidence_labels": (
                "Use evidence_category skills_list, projects, experience, training, education, "
                "certifications, summary, accomplishments, uncategorized or other. Use the "
                "matching evidence_type from the response schema."
            ),
            "approved_skills": approved_skills,
            "document_text": text,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )

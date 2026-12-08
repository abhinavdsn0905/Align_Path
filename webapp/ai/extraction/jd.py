"""Prompt the configured provider for contextual JD skills and non-skill criteria."""

import json

from skills.vocabulary import load_vocabulary

from .schema import JD_RESPONSE_SCHEMA


JD_SYSTEM_INSTRUCTION = """Extract technical skills, soft skills, and non-skill job criteria from the
supplied job-description text. For each skill requirement, classify
skill_category as 'technical' (languages, frameworks, tools, databases, cloud,
ML, engineering methods) or 'soft' (communication, teamwork, problem solving,
time management, leadership, attention to detail, critical thinking).
Classify requirement_class as Required, Preferred, or Contextual/Uncertain; when
wording is unclear or advisory, choose Contextual/Uncertain. Do not treat every
technical mention as required.
Record education degrees, years of experience, required certifications, and
work eligibility conditions separately under other_criteria (never as skills).
Preserve exact source phrases, excerpts, offsets, and literal section headings.
Do not expand broad umbrella requirements (such as 'web development concepts' or
'software fundamentals') into unmentioned specific frameworks or tools; place such
broad phrases in unrecognized_candidates so they stay out of official coverage.
Map to approved_skills canonical_skill_id only when clearly supported; use '' for
valid unmapped skills so they are retained for review. Place ambiguous terms
(C, R, Go, ML, DSA) lacking context in ambiguous_candidates. Ignore redaction
markers. Return only JSON matching the requested schema."""


def extract_jd_with_llm(text, provider, vocabulary=None):
    vocabulary = vocabulary or load_vocabulary()
    prompt = _prompt(text, vocabulary)
    return provider.generate(prompt, JD_SYSTEM_INSTRUCTION, JD_RESPONSE_SCHEMA)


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
            "task": "Extract JD technical/soft skill requirements and non-skill criteria.",
            "offset_rules": (
                "Offsets are zero-based Python string indices into document_text; "
                "end positions are exclusive. excerpt offsets refer to the same text."
            ),
            "approved_skills": approved_skills,
            "document_text": text,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )

"""Extract non-skill JD requirements (education, experience, certifications, eligibility)."""

import re
from dataclasses import dataclass
from typing import Tuple

from .extraction import _classify_requirement
from .sections import is_advice_only_at, section_at, section_heading_at, section_spans


_EDUCATION_PATTERN = re.compile(
    r"\b(?:"
    r"bachelor(?:'s)?(?:\s+degree)?|"
    r"master(?:'s)?(?:\s+degree)?|"
    r"doctorate|ph\.?\s?d\.?|"
    r"b\.?\s?tech|b\.\s?e\.?|m\.?\s?tech|m\.?\s?sc|b\.?\s?sc|b\.?\s?ca|m\.?\s?ca|"
    r"associate(?:'s)?\s+degree|"
    r"(?:university|college|cs|engineering)\s+degree|"
    r"degree\s+in\s+[A-Za-z0-9 &/-]{2,50}|"
    r"diploma\s+in\s+[A-Za-z0-9 &/-]{2,50}"
    r")\b",
    re.IGNORECASE,
)

_EXPERIENCE_PATTERN = re.compile(
    r"\b(?:"
    r"\d+\s*\+?\s*(?:to|-|–)?\s*\d*\s*years?\s+(?:of\s+)?"
    r"(?:[A-Za-z0-9+#/-]+\s+){0,3}experience\b[^.\n]{0,60}|"
    r"prior\s+(?:[A-Za-z0-9+#/-]+\s+){0,2}experience\s+(?:in|with)\s+[^.\n]{2,60}|"
    r"entry[\s-]level|fresher(?:s)?"
    r")",
    re.IGNORECASE,
)

_CERTIFICATION_PATTERN = re.compile(
    r"\b(?:certified|certification|certificate|license|licensed)\b",
    re.IGNORECASE,
)

_ELIGIBILITY_PATTERN = re.compile(
    r"\b(?:work\s+authorization|authorized\s+to\s+work|security\s+clearance|"
    r"visa\s+sponsorship|background\s+check|relocate|relocation|on-?site|hybrid|"
    r"eligible\s+to\s+work|valid\s+driver'?s\s+license)\b",
    re.IGNORECASE,
)

_SENTENCE_SPLIT = re.compile(r"[^.!?\n]+")


@dataclass(frozen=True)
class NonSkillCriterion:
    criterion_type: str
    text: str
    section: str
    section_heading: str | None
    requirement_class: str


@dataclass(frozen=True)
class NonSkillCriteriaSummary:
    education_requirements: Tuple[NonSkillCriterion, ...] = ()
    experience_requirements: Tuple[NonSkillCriterion, ...] = ()
    certification_requirements: Tuple[NonSkillCriterion, ...] = ()
    eligibility_requirements: Tuple[NonSkillCriterion, ...] = ()


def extract_non_skill_criteria(job_text, resume_text=""):
    """Extract education, experience, certifications, and eligibility criteria separately."""
    if not isinstance(job_text, str) or not isinstance(resume_text, str):
        raise TypeError("Criteria extraction expects text strings.")

    job_sections = section_spans(job_text, "job")
    education_items = []
    experience_items = []
    certification_items = []
    eligibility_items = []
    seen = set()

    for match in _SENTENCE_SPLIT.finditer(job_text):
        snippet = match.group(0).strip()
        if not snippet:
            continue
        start = match.start()
        end = match.end()
        section = section_at(job_sections, start)
        heading = section_heading_at(job_sections, start)
        req_class, _ = _classify_requirement(
            job_text,
            start,
            end,
            section,
            [(start, end)],
            advice_only=is_advice_only_at(job_sections, start),
        )
        checks = (
            ("education_requirement", _EDUCATION_PATTERN, education_items),
            ("experience_requirement", _EXPERIENCE_PATTERN, experience_items),
            ("certification_requirement", _CERTIFICATION_PATTERN, certification_items),
            ("eligibility_requirement", _ELIGIBILITY_PATTERN, eligibility_items),
        )
        for c_type, pattern, bucket in checks:
            if pattern.search(snippet):
                key = (c_type, snippet.casefold())
                if key not in seen:
                    seen.add(key)
                    bucket.append(
                        NonSkillCriterion(
                            criterion_type=c_type,
                            text=snippet[:240],
                            section=section,
                            section_heading=heading,
                            requirement_class=req_class,
                        )
                    )

    return NonSkillCriteriaSummary(
        education_requirements=tuple(education_items),
        experience_requirements=tuple(experience_items),
        certification_requirements=tuple(certification_items),
        eligibility_requirements=tuple(eligibility_items),
    )

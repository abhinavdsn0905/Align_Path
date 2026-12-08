"""Best-effort heading detection that never assumes a section is present."""

import re
from dataclasses import dataclass

from .normalization import normalize_alias_key


RESUME_HEADINGS = {
    "skills": "Skills",
    "technical skills": "Skills",
    "core skills": "Skills",
    "key skills": "Skills",
    "skill summary": "Skills",
    "skills summary": "Skills",
    "technical proficiencies": "Skills",
    "core technical skills": "Skills",
    "skills and competencies": "Skills",
    "skills and tools": "Skills",
    "core skills and technologies": "Skills",
    "areas of expertise": "Skills",
    "technical expertise": "Skills",
    "technical competencies": "Skills",
    "software skills": "Skills",
    "programming languages": "Skills",
    "coding languages": "Skills",
    "technical languages": "Skills",
    "languages and technologies": "Skills",
    "languages and tools": "Skills",
    "languages and frameworks": "Skills",
    "skills and languages": "Skills",
    "frameworks and libraries": "Skills",
    "libraries and frameworks": "Skills",
    "web technologies": "Skills",
    "frontend technologies": "Skills",
    "backend technologies": "Skills",
    "databases": "Skills",
    "core subjects": "Skills",
    "tech stack": "Tools & Platforms",
    "technical stack": "Tools & Platforms",
    "tools": "Tools & Platforms",
    "tools and platforms": "Tools & Platforms",
    "tools and technologies": "Tools & Platforms",
    "developer tools": "Tools & Platforms",
    "development tools": "Tools & Platforms",
    "version control": "Tools & Platforms",
    "tools and software": "Tools & Platforms",
    "platforms and tools": "Tools & Platforms",
    "technologies": "Tools & Platforms",
    "core competencies": "Skills",
    "work experience": "Professional Experience",
    "professional experience": "Professional Experience",
    "relevant experience": "Professional Experience",
    "internship experience": "Professional Experience",
    "internship": "Professional Experience",
    "internships": "Professional Experience",
    "work and internship experience": "Professional Experience",
    "professional background": "Professional Experience",
    "employment": "Professional Experience",
    "employment history": "Professional Experience",
    "work history": "Professional Experience",
    "career history": "Professional Experience",
    "experience": "Professional Experience",
    "projects": "Projects",
    "selected projects": "Projects",
    "academic projects": "Projects",
    "personal projects": "Projects",
    "key projects": "Projects",
    "major projects": "Projects",
    "notable projects": "Projects",
    "project experience": "Projects",
    "project work": "Projects",
    "training": "Training",
    "professional training": "Training",
    "technical training": "Training",
    "industrial training": "Training",
    "summer training": "Training",
    "hands on training": "Training",
    "hands-on training": "Training",
    "courses and training": "Training",
    "coursework": "Training",
    "relevant coursework": "Training",
    "online courses": "Training",
    "workshops": "Training",
    "training and workshops": "Training",
    "professional development": "Training",
    "education": "Education",
    "education and training": "Education",
    "education and qualifications": "Education",
    "educational qualifications": "Education",
    "academic background": "Education",
    "certifications": "Certifications",
    "certificates": "Certifications",
    "professional certificates": "Certifications",
    "technical certificates": "Certifications",
    "professional certifications": "Certifications",
    "licenses and certifications": "Certifications",
    "certifications and licenses": "Certifications",
    "certificates and certifications": "Certifications",
    "summary": "Summary",
    "professional summary": "Summary",
    "career summary": "Summary",
    "executive summary": "Summary",
    "about me": "Summary",
    "objective": "Summary",
    "career objective": "Summary",
    "profile": "Summary",
    "accomplishments": "Accomplishments",
    "achievements": "Accomplishments",
    "highlights": "Accomplishments",
    "profiles": "Profiles & Links",
    "coding profiles": "Profiles & Links",
    "online profiles": "Profiles & Links",
    "developer profiles": "Profiles & Links",
    "social links": "Profiles & Links",
    "important links": "Profiles & Links",
    "links": "Profiles & Links",
    "portfolio": "Profiles & Links",
    "contact": "Header / Contact",
    "contact details": "Header / Contact",
    "contact information": "Header / Contact",
    "spoken languages": "Uncategorized",
    "languages known": "Uncategorized",
    "foreign languages": "Uncategorized",
    "awards": "Uncategorized",
    "publications": "Uncategorized",
    "volunteer experience": "Uncategorized",
    "interests": "Uncategorized",
    "hobbies": "Uncategorized",
    "hobbies and interests": "Uncategorized",
    "personal details": "Uncategorized",
    "declaration": "Uncategorized",
    "references": "Uncategorized",
}

JOB_HEADINGS = {
    "required": "Required",
    "requirements": "Required",
    "core requirements": "Required",
    "technical requirements": "Required",
    "required skills": "Required",
    "essential skills": "Required",
    "essential qualifications": "Required",
    "required qualifications": "Required",
    "required qualifications and skills": "Required",
    "qualifications and skills": "Required",
    "required skills and qualifications": "Required",
    "minimum qualifications and skills": "Required",
    "minimum qualifications": "Required",
    "what you will need": "Required",
    "what you'll need": "Required",
    "must have": "Required",
    "must-have skills": "Required",
    "must have skills": "Required",
    "preferred": "Preferred",
    "preferred skills": "Preferred",
    "preferred qualifications": "Preferred",
    "desired skills": "Preferred",
    "desired qualifications": "Preferred",
    "preferred and good-to-have skills": "Preferred",
    "preferred and good to have skills": "Preferred",
    "good-to-have skills": "Preferred",
    "good to have skills": "Preferred",
    "good to have": "Preferred",
    "preferred and desirable skills": "Preferred",
    "nice to have": "Preferred",
    "bonus points": "Preferred",
    "bonus skills": "Preferred",
    "qualifications": "Contextual/Uncertain",
    "skills": "Contextual/Uncertain",
    "technical skills": "Contextual/Uncertain",
    "responsibilities": "Contextual/Uncertain",
    "key responsibilities": "Contextual/Uncertain",
    "key duties and responsibilities": "Contextual/Uncertain",
    "what you will do": "Contextual/Uncertain",
    "what you'll do": "Contextual/Uncertain",
    "role overview": "Contextual/Uncertain",
    "about the role": "Contextual/Uncertain",
    "eligibility": "Contextual/Uncertain",
    "eligibility criteria": "Contextual/Uncertain",
    "about the company": "Contextual/Uncertain",
    "company overview": "Contextual/Uncertain",
    "job overview": "Contextual/Uncertain",
    "benefits": "Contextual/Uncertain",
    "what we offer": "Contextual/Uncertain",
    "what hiring managers actually look for in freshers": "Contextual/Uncertain",
    "what hiring managers look for in freshers": "Contextual/Uncertain",
    "what employers look for in freshers": "Contextual/Uncertain",
    "programming and data": "Contextual/Uncertain",
    "ml and deep learning foundations": "Contextual/Uncertain",
    "software engineering basics": "Contextual/Uncertain",
}

JOB_ADVICE_HEADINGS = {
    "what hiring managers actually look for in freshers",
    "what hiring managers look for in freshers",
    "what employers look for in freshers",
}


@dataclass(frozen=True)
class SectionSpan:
    """A source-text range associated with the most recently seen heading."""

    start: int
    end: int
    label: str
    skill_list: bool = False
    advice_only: bool = False
    source_heading: str = ""


def section_spans(text, document_type, known_skill_phrases=()):
    """Return line ranges labelled from common resume or job headings."""
    heading_map = RESUME_HEADINGS if document_type == "resume" else JOB_HEADINGS
    current_label = "Uncategorized"
    current_is_skill_list = False
    current_advice_only = False
    current_source_heading = ""
    spans = []
    offset = 0
    raw_lines = text.splitlines(keepends=True)

    for idx, line in enumerate(raw_lines):
        line_end = offset + len(line)
        heading = _normalize_heading(line)
        inferred_label = heading_map.get(heading)
        inline_heading = False
        if inferred_label is None and document_type == "resume":
            next_nonempty = _next_nonempty_line(raw_lines, idx + 1)
            inferred_label, inline_heading = _match_resume_heading_with_qualifier(
                line,
                heading_map,
                current_label,
                known_skill_phrases=known_skill_phrases,
                next_line=next_nonempty,
            )
        if inferred_label is not None:
            current_label = inferred_label
            heading_for_list = _inline_prefix_key(line) if inline_heading else heading
            current_is_skill_list = (
                inferred_label in {"Skills", "Tools & Platforms"}
                or _is_skill_list_heading(heading_for_list, document_type)
            )
            current_advice_only = heading in JOB_ADVICE_HEADINGS
            current_source_heading = _literal_heading(line)
            spans.append(
                SectionSpan(
                    offset, line_end, current_label, inline_heading and current_is_skill_list,
                    current_advice_only, current_source_heading,
                )
            )
        elif _is_unrecognized_heading(
            line,
            document_type,
            current_label,
            current_is_skill_list,
            known_skill_phrases,
        ):
            # Unknown but heading-like lines start a new unclassified section;
            # later evidence must not inherit a previous known section.
            current_label = "Other / Unclassified" if document_type == "resume" else "Contextual/Uncertain"
            current_is_skill_list = False
            current_advice_only = False
            current_source_heading = _literal_heading(line)
            spans.append(
                SectionSpan(
                    offset, line_end, current_label, current_is_skill_list,
                    current_advice_only, current_source_heading,
                )
            )
        elif line.strip():
            spans.append(
                SectionSpan(
                    offset, line_end, current_label, current_is_skill_list,
                    current_advice_only, current_source_heading,
                )
            )
        offset = line_end

    # splitlines() omits a final empty line; all actual mention positions are
    # still covered by the ranges above.
    return tuple(spans)


def section_at(spans, position):
    """Find the label for a character position, defaulting to Uncategorized."""
    for span in spans:
        if span.start <= position < span.end:
            return span.label
    return "Uncategorized"


def section_heading_at(spans, position):
    """Return the literal heading associated with a source-text position."""
    for span in spans:
        if span.start <= position < span.end:
            return span.source_heading or None
    return None


def is_skill_list_at(spans, position):
    """Return whether a mention appears under an explicit skills heading."""
    for span in spans:
        if span.start <= position < span.end:
            return span.skill_list
    return False


def is_advice_only_at(spans, position):
    """Return whether a job mention is in a hiring-advice section."""
    for span in spans:
        if span.start <= position < span.end:
            return span.advice_only
    return False


def line_spans(text):
    """Yield (start, end, content) while preserving original text offsets."""
    offset = 0
    for line in text.splitlines(keepends=True):
        end = offset + len(line)
        yield offset, end, line.rstrip("\r\n")
        offset = end


def _literal_heading(line):
    """Keep the heading's original spelling and punctuation for provenance."""
    return line.rstrip("\r\n").strip()


def _normalize_heading(line):
    heading = line.strip()
    heading = re.sub(r"^[\s>#\u2022\u00b7\-=*|_◆▪➤●○✓▶►]+", "", heading)
    heading = re.sub(r"[\s\-=*|_]+$", "", heading)
    heading = re.sub(r"^\d+[.)]\s*", "", heading)
    heading = heading.rstrip(":：").strip()
    heading = heading.replace("\u2019", "'")
    heading = re.sub(r"\s*[&/]\s*", " and ", heading)
    return normalize_alias_key(heading)


def _inline_prefix_key(line):
    prefix = re.split(r"\s*[:：\-–|]\s*", line.strip(), maxsplit=1)[0]
    return _normalize_heading(prefix)


_INLINE_PROJECT_DETAIL_PREFIXES = {
    "tech stack",
    "technologies used",
    "tools used",
    "environment",
    "key technologies",
}

_INLINE_SKILL_SUBGROUP_PREFIXES = {
    "languages",
    "programming languages",
    "frameworks",
    "libraries",
    "frameworks and libraries",
    "libraries and frameworks",
    "web",
    "web technologies",
    "frontend",
    "backend",
    "databases",
    "database",
    "tools",
    "developer tools",
    "version control",
    "platforms",
    "cloud",
    "concepts",
    "core concepts",
    "technical skills",
    "other tools",
}


def _next_nonempty_line(raw_lines, start_idx):
    for candidate in raw_lines[start_idx:]:
        if candidate.strip():
            return candidate
    return ""


def _looks_like_technical_language_list(text_sample, known_skill_phrases):
    """Distinguish 'Languages: Python, C++' from 'Languages: English, Hindi'."""
    if not text_sample or not known_skill_phrases:
        return False
    safe_phrases = {p for p in known_skill_phrases if len(p) > 1 or p in {"c++", "c#"}}
    return _contains_known_skill_phrase(text_sample, safe_phrases)


def _match_resume_heading_with_qualifier(
    original_line,
    heading_map,
    current_label,
    known_skill_phrases=(),
    next_line="",
):
    """Handle headings with parenthetical dates, inline colons/dashes, or composite words."""
    stripped = original_line.strip()
    if not stripped or stripped.startswith(("-", "*", ">", "\u2022", "\u00b7")):
        return None, False

    # Inside Projects or Professional Experience, keep inline "Tech Stack: ..." or
    # "Tools Used: ..." lines attached to the enclosing project/role section.
    if current_label in {"Projects", "Professional Experience"}:
        inline_key = _inline_prefix_key(stripped)
        if inline_key in _INLINE_PROJECT_DETAIL_PREFIXES:
            return None, False

    # Bare "Languages" heading: classify as Skills only when technical skills appear in it.
    if _normalize_heading(stripped) == "languages":
        if current_label in {"Skills", "Tools & Platforms"} or _looks_like_technical_language_list(
            next_line, known_skill_phrases
        ):
            return "Skills", False
        return "Uncategorized", False

    # Strip trailing parenthetical qualifiers such as "Training (2024)" or "Certificates (Online)".
    without_parens = re.sub(r"\s*\([^)]{1,40}\)\s*[:：]?\s*$", "", stripped).strip()
    if without_parens and without_parens != stripped:
        norm_no_parens = _normalize_heading(without_parens)
        if norm_no_parens in heading_map:
            return heading_map[norm_no_parens], False

    # Inline prefix such as "Skills: Python, SQL", "Languages: C++, Python", or "Training: MERN Stack".
    match = re.match(r"^\s*([A-Za-z][A-Za-z &/]{1,40})\s*(?:[:：]|[-–|]\s+)(.+)$", stripped)
    if match:
        prefix_key = _normalize_heading(match.group(1))
        tail = match.group(2)
        if prefix_key == "languages":
            if current_label in {"Skills", "Tools & Platforms"} or _looks_like_technical_language_list(
                tail, known_skill_phrases
            ):
                return "Skills", True
            return "Uncategorized", False
        if current_label in {"Skills", "Tools & Platforms"} and prefix_key in _INLINE_SKILL_SUBGROUP_PREFIXES:
            return current_label, True
        if prefix_key in heading_map:
            return heading_map[prefix_key], True

    inferred = _infer_resume_heading(_normalize_heading(stripped), original_line, current_label)
    return inferred, False


def _infer_resume_heading(heading, original_line, current_label="Uncategorized"):
    """Classify common composite resume headings without hijacking narrative bullets."""
    if not _looks_like_heading(original_line):
        return None
    words = set(heading.split())
    # Avoid switching out of Experience/Projects when a narrative line merely mentions
    # "training" or "project" in passing unless it ends with a section noun or colon.
    if current_label in {"Professional Experience", "Projects"} and not original_line.strip().endswith((":", "：")):
        last_word = heading.split()[-1] if heading.split() else ""
        if last_word not in {
            "training", "courses", "workshops", "certifications", "certificates",
            "projects", "skills", "education",
        }:
            return None
    if "training" in words or "course" in words or "courses" in words or "workshop" in words or "workshops" in words:
        return "Training"
    if "tools" in words and ("platforms" in words or "technologies" in words):
        return "Tools & Platforms"
    if "certification" in words or "certifications" in words or "certificate" in words or "certificates" in words:
        return "Certifications"
    if "project" in words or "projects" in words:
        return "Projects"
    return None


def _looks_like_heading(line, known_skill_phrases=()):
    """Recognize short title-like headings but leave ordinary sentence lines alone."""
    value = line.strip()
    if not value or value.startswith(("-", "*", ">", "\u2022", "\u00b7")):
        return False
    has_colon = value.rstrip().endswith((":", "："))
    value = re.sub(r"\s*[:：]\s*$", "", value)
    if normalize_alias_key(value) in known_skill_phrases:
        return False
    words = value.split()
    if not words or len(words) > 10:
        return False
    if any(mark in value for mark in ".!?;,|"):
        return False
    section_terms = {
        "training", "course", "courses", "workshop", "project", "projects",
        "platforms", "technologies", "certification", "certifications",
    }
    if len(words) <= 8 and words[-1].casefold() in section_terms and words[0][:1].isupper():
        return True
    if has_colon:
        return len(words) >= 2
    return len(words) >= 2 and all(
        word.isupper()
        or word[:1].isupper()
        or word.casefold() in {
            "and", "of", "for", "to", "the", "training", "course", "courses",
            "workshop", "tools", "platforms", "technologies", "projects",
            "certifications", "certification", "skills",
        }
        for word in words
    )


_OTHER_SECTION_TERMS = {
    "interest", "interests", "hobby", "hobbies", "personal",
    "declaration", "references", "extracurricular", "volunteer",
    "activities", "strengths",
}


def _is_unrecognized_heading(line, document_type, current_label, skill_list, known_skill_phrases):
    """Avoid treating plain skill/course/project names as section headings."""
    if skill_list or not _looks_like_heading(line, known_skill_phrases):
        return False
    if document_type == "job":
        # In job skill lists, unknown title-like phrases can be real requirements.
        # Recognize an unknown heading by its structural wording or explicit colon.
        if line.strip().endswith((":", "：")):
            return True
        normalized = _normalize_heading(line)
        clearly_structural = normalized.startswith((
            "about ", "key ", "what ", "who ", "our ", "the role ",
        )) or any(
            term in normalized
            for term in ("responsibilities", "qualifications", "benefits", "overview")
        )
        if clearly_structural:
            return True
        return not _contains_known_skill_phrase(line, known_skill_phrases)
    if current_label == "Uncategorized" and not line.strip().endswith((":", "：")):
        # Avoid labeling a top-of-resume candidate name or header line as "Other / Unclassified"
        # before any actual section heading has been encountered.
        return False
    if current_label in {
        "Projects", "Training", "Certifications", "Education",
        "Professional Experience", "Accomplishments", "Summary",
    }:
        if current_label in {"Projects", "Professional Experience"}:
            # Explicit bio/non-project headings (e.g. "Personal Interests:") still reset
            # out of Projects/Experience, whereas project/role subheadings stay inside.
            words = set(_normalize_heading(line).split())
            if words & _OTHER_SECTION_TERMS:
                return True
            return False
        if not line.strip().endswith((":", "：")):
            return False
    return True


def _contains_known_skill_phrase(line, known_skill_phrases):
    """Protect title-cased skill lists from being mistaken for headings."""
    normalized_line = normalize_alias_key(line)
    for phrase in known_skill_phrases:
        parts = phrase.split()
        if not parts:
            continue
        pattern = r"(?<!\w)" + r"\s+".join(re.escape(part) for part in parts) + r"(?!\w)"
        if re.search(pattern, normalized_line):
            return True
    return False


def _is_skill_list_heading(heading, document_type):
    if document_type == "resume":
        return heading in {
            "skills",
            "technical skills",
            "core skills",
            "key skills",
            "skill summary",
            "skills summary",
            "technical proficiencies",
            "core technical skills",
            "core competencies",
            "skills and competencies",
            "skills and tools",
            "core skills and technologies",
            "areas of expertise",
            "technical expertise",
            "technical competencies",
            "software skills",
            "programming languages",
            "coding languages",
            "technical languages",
            "languages and technologies",
            "languages and tools",
            "languages and frameworks",
            "skills and languages",
            "frameworks and libraries",
            "libraries and frameworks",
            "web technologies",
            "frontend technologies",
            "backend technologies",
            "databases",
            "core subjects",
            "tech stack",
            "technical stack",
            "tools",
            "tools and platforms",
            "tools and technologies",
            "developer tools",
            "development tools",
            "version control",
            "tools and software",
            "platforms and tools",
            "technologies",
        }
    return heading in {
        "skills",
        "required skills",
        "essential skills",
        "must-have skills",
        "must have skills",
        "required qualifications and skills",
        "qualifications and skills",
        "required skills and qualifications",
        "preferred skills",
        "desired skills",
        "preferred and good-to-have skills",
        "preferred and good to have skills",
        "good-to-have skills",
        "good to have skills",
        "bonus skills",
        "technical skills",
    }

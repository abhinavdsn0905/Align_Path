"""Role-independent skill extraction from job descriptions and resumes."""

import re
from dataclasses import dataclass

from .normalization import normalize_alias_key
from .sections import (
    is_advice_only_at,
    is_skill_list_at,
    line_spans,
    section_at,
    section_heading_at,
    section_spans,
)
from .types import ExtractionResult, SkillMention
from .vocabulary import load_vocabulary


_CANDIDATE_CUE = re.compile(
    r"\b(?:experience|experienced|proficiency|proficient|knowledge|understanding|"
    r"grasp|familiarity|familiar|expertise|expert|skills?|skilled)\s+(?:with|in|of|using)\s+"
    r"(?P<phrase>[A-Za-z0-9][A-Za-z0-9+#./& \t-]{0,69})",
    re.IGNORECASE,
)
_BROAD_CONCEPT_PATTERN = re.compile(
    r"\b(?:concepts?|fundamentals?|principles?|basics?|foundations?|methodologies|paradigms?)\b",
    re.IGNORECASE,
)
_BROAD_TECHNICAL_DOMAIN_PATTERN = re.compile(
    r"\b(?:web|software|backend|frontend|full[\s-]*stack|programming|database|cloud|"
    r"system|systems|api|apis|development|engineering|computing|architecture|ui|ux|network|security)\b",
    re.IGNORECASE,
)
_NON_SKILL_CRITERION_PATTERN = re.compile(
    r"\b(?:degree|bachelor|master|phd|diploma|cgpa|gpa|grade|eligibility|authorized|relocation|shift|years?\s+of\s+experience)\b",
    re.IGNORECASE,
)
_SKILL_NOUN_CUE = re.compile(
    r"\b(?:strong|excellent|solid|good|proven)\s+"
    r"(?P<phrase>[A-Za-z0-9][A-Za-z0-9+#./& \t-]{1,50}?)\s+"
    r"(?:skills?|abilities)\b",
    re.IGNORECASE,
)
_CANDIDATE_SPLIT = re.compile(
    r"[,;|]|\b(?:and|or)\b",
    re.IGNORECASE,
)
_CANDIDATE_PREDICATE = re.compile(
    r"\s+\b(?:is|are|was|were|will|can|should|could|may|must|would|has|have|had)\b",
    re.IGNORECASE,
)
_REQUIRED_CUE = re.compile(
    r"\b(?:required|mandatory|essential|compulsory|prerequisite|"
    r"must[\s-]+have|must\s+(?:know|be\s+able\s+to)|"
    r"need(?:ed)?\s+to|minimum)\b",
    re.IGNORECASE,
)
_QUALIFICATION_CUE = re.compile(
    r"\b(?:solid\s+)?proficiency\s+(?:in|with)\b|"
    r"\b(?:working|strong|solid|deep)\s+knowledge\s+(?:of|in)\b|"
    r"\b(?:strong|solid|good)\s+(?:grasp|understanding)\s+(?:of|in)\b|"
    r"\bhands[ -]on\s+(?:familiarity|experience)\s+(?:with|in|of|using)\b",
    re.IGNORECASE,
)
_BASIC_EXPOSURE_CUE = re.compile(r"\bbasic\s+exposure\s+to\b", re.IGNORECASE)
_NEGATED_REQUIRED = re.compile(
    r"\b(?:not|never)\s+(?:strictly\s+)?(?:required|mandatory|essential)\b|"
    r"\bnot\s+a\s+requirement\b|\bno\s+requirement\s+(?:for|to)\b|"
    r"\bneed\s+not\b|\bnot\s+(?:necessary|needed|compulsory)\b|\boptional\b",
    re.IGNORECASE,
)
_PREFERRED_CUE = re.compile(
    r"\b(?:preferred|preferably|bonus|desirable|advantageous|ideally|a\s+plus)\b|"
    r"\b(?:nice|good)[\s-]+to[\s-]+have\b",
    re.IGNORECASE,
)
_CLAUSE_SPLIT = re.compile(
    r"[,;]|\b(?:and|but|however|whereas|while)\b",
    re.IGNORECASE,
)
_SENTENCE_BOUNDARY = re.compile(r"[.!?;\n]")
_BULLET_PREFIX = re.compile(r"^\s*(?:[>*\u2022\u00b7\-]+|\d+[.)])\s*")
_LEADING_FILLER = re.compile(r"^(?:(?:a|an|the|strong|proven|hands-on)\s+)+", re.IGNORECASE)
_TRAILING_FILLER = re.compile(r"\s+(?:and|or|with|in|of|to|for)$", re.IGNORECASE)


@dataclass(frozen=True)
class _AliasHit:
    """Internal match data before converting it to a public result."""

    start: int
    end: int
    surface: str
    skill_id: str
    canonical_name: str
    alias_text: str
    status: str
    skill_type: str = "technical"
    review_reason: str = ""


@dataclass(frozen=True)
class _CandidateHit:
    start: int
    end: int
    surface: str
    method: str


def extract_job_skills(text, vocabulary=None):
    """Find known skills and review candidates in a supplied job description."""
    return _extract_skills(text, "job", vocabulary)


def extract_resume_skills(text, vocabulary=None):
    """Find known skills and review candidates in supplied resume text."""
    return _extract_skills(text, "resume", vocabulary)


def _extract_skills(text, document_type, vocabulary):
    if not isinstance(text, str):
        raise TypeError("Skill extraction expects document text as a string.")
    if not text.strip():
        return ExtractionResult(mentions=())

    vocabulary = vocabulary or load_vocabulary()
    sections = section_spans(
        text,
        document_type,
        known_skill_phrases={alias.normalized for alias in vocabulary.aliases},
    )
    alias_hits = _find_alias_hits(text, sections, vocabulary)
    candidate_hits = _find_candidate_hits(text, document_type, sections, alias_hits)

    all_ranges = [(hit.start, hit.end) for hit in alias_hits]
    all_ranges.extend((hit.start, hit.end) for hit in candidate_hits)
    mentions = []

    for hit in alias_hits:
        section = section_at(sections, hit.start)
        section_heading = section_heading_at(sections, hit.start)
        context = _context_for(text, hit.start, hit.end)
        requirement_class = None
        reason = None
        if document_type == "job":
            requirement_class, reason = _classify_requirement(
                text,
                hit.start,
                hit.end,
                section,
                all_ranges,
                advice_only=is_advice_only_at(sections, hit.start),
            )

        mentions.append(
            SkillMention(
                surface_text=hit.surface,
                start=hit.start,
                end=hit.end,
                context=context,
                status=hit.status,
                extraction_method="alias",
                section=section,
                section_heading=section_heading,
                skill_id=hit.skill_id if hit.status == "recognized" else None,
                canonical_name=hit.canonical_name if hit.status == "recognized" else None,
                matched_alias=hit.alias_text,
                requirement_class=requirement_class,
                classification_reason=reason,
                review_reason=hit.review_reason or None,
                evidence_type=_resume_evidence_type(document_type, section),
                skill_type=hit.skill_type,
            )
        )

    for hit in candidate_hits:
        section = section_at(sections, hit.start)
        section_heading = section_heading_at(sections, hit.start)
        requirement_class = None
        reason = None
        if document_type == "job":
            requirement_class, reason = _classify_requirement(
                text,
                hit.start,
                hit.end,
                section,
                all_ranges,
                advice_only=is_advice_only_at(sections, hit.start),
            )
        review_reason = _classify_candidate_review_reason(hit.surface, context_text=_context_for(text, hit.start, hit.end))
        mentions.append(
            SkillMention(
                surface_text=hit.surface,
                start=hit.start,
                end=hit.end,
                context=_context_for(text, hit.start, hit.end),
                status="candidate",
                extraction_method=hit.method,
                section=section,
                section_heading=section_heading,
                requirement_class=requirement_class,
                classification_reason=reason,
                review_reason=review_reason,
                evidence_type=_resume_evidence_type(document_type, section),
            )
        )

    mentions.sort(key=lambda item: (item.start, item.end, item.status))
    return ExtractionResult(mentions=tuple(mentions))


def _find_alias_hits(text, sections, vocabulary):
    possible_hits = []
    for alias in vocabulary.aliases:
        pattern = _alias_pattern(alias.text)
        for match in pattern.finditer(text):
            if alias.text == "ML" and _is_measurement_ml(text, match.start(), match.end()):
                continue
            section = section_at(sections, match.start())
            nearby_text = _context_for(text, match.start(), match.end(), limit=160)
            has_context = _has_required_context(nearby_text, alias.required_context)
            listed_as_skill = is_skill_list_at(sections, match.start())

            if alias.required_context and not has_context and not listed_as_skill:
                possible_hits.append(
                    _AliasHit(
                        start=match.start(),
                        end=match.end(),
                        surface=match.group(0),
                        skill_id=alias.skill_id,
                        canonical_name=alias.canonical_name,
                        alias_text=alias.text,
                        status="candidate",
                        skill_type=alias.skill_type,
                        review_reason="ambiguous_alias",
                    )
                )
            else:
                possible_hits.append(
                    _AliasHit(
                        start=match.start(),
                        end=match.end(),
                        surface=match.group(0),
                        skill_id=alias.skill_id,
                        canonical_name=alias.canonical_name,
                        alias_text=alias.text,
                        status="recognized",
                        skill_type=alias.skill_type,
                    )
                )

    return _keep_longest_non_overlapping(possible_hits)


def _is_measurement_ml(text, start, end):
    """Avoid matching milliliter measurements such as '500 ml' as Machine Learning."""
    preceding = text[max(0, start - 16):start]
    if re.search(r"\d\s*$", preceding):
        return True
    following = text[end:min(len(text), end + 24)]
    if text[start:end].islower() and re.match(
        r"^\s*(?:of\s+)?(?:water|solution|liquid|fluid|dose|dosage|bottle)\b",
        following,
        re.IGNORECASE,
    ):
        return True
    return False


def _classify_candidate_review_reason(surface, context_text=""):
    """Interpret out-of-vocabulary candidate phrases contextually without inventing skills."""
    if _NON_SKILL_CRITERION_PATTERN.search(surface):
        return "non_skill_criterion"
    if _BROAD_CONCEPT_PATTERN.search(surface) and (
        _BROAD_TECHNICAL_DOMAIN_PATTERN.search(surface)
        or _BROAD_TECHNICAL_DOMAIN_PATTERN.search(context_text)
    ):
        return "broad_technical_requirement"
    return "not_in_vocabulary"


def _alias_pattern(alias_text):
    """Build a case-insensitive whole-phrase expression for a vocabulary alias."""
    phrase = r"\s+".join(re.escape(part) for part in alias_text.split())
    return re.compile(r"(?<!\w)" + phrase + r"(?!\w)", re.IGNORECASE)


def _keep_longest_non_overlapping(hits):
    """Prefer the longest alias when two valid matches overlap in the text."""
    selected = []
    by_length = sorted(
        hits,
        key=lambda item: (-(item.end - item.start), item.start, item.skill_id, item.alias_text),
    )
    for hit in by_length:
        overlaps = any(hit.start < prior.end and prior.start < hit.end for prior in selected)
        if not overlaps:
            selected.append(hit)
    return sorted(selected, key=lambda item: (item.start, item.end))


def _find_candidate_hits(text, document_type, sections, alias_hits):
    candidates = []

    for match in _CANDIDATE_CUE.finditer(text):
        phrase_start = match.start("phrase")
        phrase_end = match.end("phrase")
        predicate = _CANDIDATE_PREDICATE.search(text, phrase_start, phrase_end)
        if predicate:
            phrase_end = predicate.start()
        candidates.extend(
            _candidate_pieces(
                text,
                phrase_start,
                phrase_end,
                "context_cue",
            )
        )

    for match in _SKILL_NOUN_CUE.finditer(text):
        candidates.extend(
            _candidate_pieces(
                text,
                match.start("phrase"),
                match.end("phrase"),
                "context_cue",
            )
        )

    for line_start, _line_end, line in line_spans(text):
        if is_skill_list_at(sections, line_start):
            cleaned_line = _BULLET_PREFIX.sub("", line)
            prefix_length = len(line) - len(line.lstrip())
            bullet_length = len(line.lstrip()) - len(cleaned_line)
            item_start = line_start + prefix_length + bullet_length
            inline_heading = re.match(r"^[A-Za-z &/]{2,35}:\s*", cleaned_line)
            if inline_heading:
                item_start += inline_heading.end()
                cleaned_line = cleaned_line[inline_heading.end():]
            candidates.extend(
                _candidate_pieces(
                    text,
                    item_start,
                    item_start + len(cleaned_line),
                    "skills_list_item",
                )
            )

    filtered = []
    seen_ranges = set()
    for candidate in candidates:
        key = (candidate.start, candidate.end)
        if key in seen_ranges or _overlaps_any(candidate.start, candidate.end, alias_hits):
            continue
        seen_ranges.add(key)
        filtered.append(candidate)

    return sorted(filtered, key=lambda item: (item.start, item.end))


def _candidate_pieces(text, start, end, method):
    """Split a short cue/list phrase into review candidates without confirming it."""
    phrase = text[start:end]
    candidates = []
    piece_start = 0

    for separator in _CANDIDATE_SPLIT.finditer(phrase):
        candidates.extend(
            _make_candidate(text, start + piece_start, start + separator.start(), method)
        )
        piece_start = separator.end()
    candidates.extend(_make_candidate(text, start + piece_start, end, method))
    return candidates


def _make_candidate(text, start, end, method):
    while start < end and (text[start].isspace() or text[start] in ":\u2022\u00b7-*"):
        start += 1
    while end > start and (text[end - 1].isspace() or text[end - 1] in ".!?"):
        end -= 1
    if start >= end:
        return []

    while True:
        leading = _LEADING_FILLER.match(text[start:end])
        if not leading:
            break
        start += leading.end()
    while True:
        trailing = _TRAILING_FILLER.search(text[start:end])
        if not trailing:
            break
        end = start + trailing.start()
    while end > start and (text[end - 1].isspace() or text[end - 1] in ".!?"):
        end -= 1

    surface = text[start:end].strip()
    if not surface or len(surface) > 70 or len(surface.split()) > 6:
        return []

    return [_CandidateHit(start, end, text[start:end], method)]


def _overlaps_any(start, end, ranges):
    for item in ranges:
        if start < item.end and item.start < end:
            return True
    return False


def _has_required_context(context, clues):
    context_key = normalize_alias_key(context)
    for clue in clues:
        clue_key = normalize_alias_key(clue)
        if clue_key and clue_key in context_key:
            return True
    return False


def _context_for(text, start, end, limit=240):
    """Return a bounded sentence-like excerpt guaranteed to contain text[start:end]."""
    left_boundary = 0
    for match in _SENTENCE_BOUNDARY.finditer(text, 0, start):
        left_boundary = match.end()
    right_match = _SENTENCE_BOUNDARY.search(text, end)
    right_boundary = right_match.start() if right_match else len(text)

    while left_boundary < start and text[left_boundary].isspace():
        left_boundary += 1
    while right_boundary > end and text[right_boundary - 1].isspace():
        right_boundary -= 1

    if right_boundary - left_boundary <= limit:
        return text[left_boundary:right_boundary]

    half_padding = max(0, (limit - (end - start)) // 2)
    window_start = max(left_boundary, start - half_padding)
    window_end = min(right_boundary, window_start + limit)
    if window_end - window_start < limit:
        window_start = max(left_boundary, window_end - limit)
    return text[window_start:window_end].strip()


def _resume_evidence_type(document_type, section):
    if document_type != "resume":
        return None
    evidence_types = {
        "Skills": "listed_only",
        "Tools & Platforms": "listed_only",
        "Professional Experience": "experience_context",
        "Projects": "project_context",
        "Training": "training_context",
        "Education": "education_mention",
        "Certifications": "certification_mention",
        "Summary": "summary_mention",
        "Accomplishments": "accomplishment_mention",
    }
    if section in evidence_types:
        return evidence_types[section]
    if section in {"Uncategorized", "Other / Unclassified"}:
        return "uncategorized"
    return "other_section_mention"


def _classify_requirement(text, start, end, section, all_ranges, advice_only=False):
    """Classify a job mention from nearby wording; conflicts stay uncertain."""
    if advice_only:
        return "Contextual/Uncertain", "hiring_advice_not_a_formal_requirement"
    sentence_start = 0
    for boundary in _SENTENCE_BOUNDARY.finditer(text, 0, start):
        sentence_start = boundary.end()
    boundary = _SENTENCE_BOUNDARY.search(text, end)
    sentence_end = boundary.start() if boundary else len(text)
    sentence = text[sentence_start:sentence_end]
    relative_start = start - sentence_start
    relative_end = end - sentence_start
    clauses = _clause_ranges(sentence)
    clause_start, clause_end = next(
        (
            (left, right)
            for left, right in clauses
            if left <= relative_start < right or left < relative_end <= right
        ),
        (0, len(sentence)),
    )
    local_clause = sentence[clause_start:clause_end]

    local_negative = list(_NEGATED_REQUIRED.finditer(local_clause))
    local_formal_required = [
        match
        for match in _REQUIRED_CUE.finditer(local_clause)
        if not _overlaps_match(match, local_negative)
    ]
    local_qualification = list(_QUALIFICATION_CUE.finditer(local_clause))
    if local_negative:
        local_qualification = []
    local_preferred = list(_PREFERRED_CUE.finditer(local_clause))
    if local_preferred and not local_formal_required:
        local_qualification = []
    local_required = local_formal_required + local_qualification

    global_negative = list(_NEGATED_REQUIRED.finditer(sentence))
    global_formal_required = [
        match
        for match in _REQUIRED_CUE.finditer(sentence)
        if not _overlaps_match(match, global_negative)
    ]
    global_preferred = list(_PREFERRED_CUE.finditer(sentence))
    global_qualification_all = list(_QUALIFICATION_CUE.finditer(sentence))
    global_qualification = global_qualification_all
    if global_negative:
        global_qualification = []
    if global_preferred and not global_formal_required:
        global_qualification = []
    global_required = global_formal_required + global_qualification

    global_classes = set()
    if global_required:
        global_classes.add("Required")
    if global_preferred:
        global_classes.add("Preferred")
    mentions_in_sentence = sum(
        1 for mention_start, mention_end in all_ranges
        if sentence_start <= mention_start < sentence_end
    )

    local_classes = set()
    if local_required:
        local_classes.add("Required")
    if local_preferred:
        local_classes.add("Preferred")

    if global_qualification_all and global_preferred and not global_formal_required and mentions_in_sentence == 1:
        return "Preferred", "preferred_qualification_wording"

    # Conflicting labels for one skill stay uncertain. A negated requirement
    # followed by a preference is the clear exception: it means Preferred.
    if len(global_classes) > 1 and mentions_in_sentence == 1:
        if local_negative and global_preferred and not global_required:
            return "Preferred", "negated_required_but_preferred"
        return "Contextual/Uncertain", "conflicting_requirement_cues"

    if len(local_classes) == 1:
        chosen = next(iter(local_classes))
        heading_class = section if section in {"Required", "Preferred"} else None
        if chosen == "Required" and local_qualification and not local_formal_required and heading_class == "Preferred":
            return "Preferred", "preferred_section_heading"
        if heading_class and heading_class != chosen:
            return "Contextual/Uncertain", "conflicting_heading_and_wording"
        reason = "explicit_qualification_cue" if local_qualification and not local_formal_required else "explicit_" + chosen.casefold() + "_cue"
        return chosen, reason
    if len(local_classes) > 1:
        return "Contextual/Uncertain", "conflicting_requirement_cues"

    # In wording such as \"Python is not required but preferred\", the second
    # clause refers to the only skill in that sentence. With multiple skills,
    # avoid guessing which one the preference applies to.
    if local_negative:
        if global_preferred and mentions_in_sentence == 1:
            return "Preferred", "negated_required_but_preferred"
        return "Contextual/Uncertain", "negated_requirement"

    if len(global_classes) == 1:
        chosen = next(iter(global_classes))
        heading_class = section if section in {"Required", "Preferred"} else None
        if chosen == "Required" and global_qualification and not global_formal_required and heading_class == "Preferred":
            return "Preferred", "preferred_section_heading"
        if heading_class and heading_class != chosen:
            return "Contextual/Uncertain", "conflicting_heading_and_wording"
        reason = "sentence_level_qualification_cue" if global_qualification and not global_formal_required else "sentence_level_" + chosen.casefold() + "_cue"
        return chosen, reason
    if len(global_classes) > 1:
        return "Contextual/Uncertain", "conflicting_requirement_cues"

    # "Basic exposure" describes an introductory level but is not, by itself,
    # a clear statement that a skill is required. A preferred section remains
    # Preferred; explicit formal requirement wording is handled above.
    if _BASIC_EXPOSURE_CUE.search(local_clause) or _BASIC_EXPOSURE_CUE.search(sentence):
        if section == "Preferred":
            return "Preferred", "preferred_section_heading"
        return "Contextual/Uncertain", "basic_exposure_not_a_requirement_cue"

    if section == "Required":
        return "Required", "required_section_heading"
    if section == "Preferred":
        return "Preferred", "preferred_section_heading"
    return "Contextual/Uncertain", "no_clear_requirement_cue"


def _clause_ranges(sentence):
    ranges = []
    start = 0
    for match in _CLAUSE_SPLIT.finditer(sentence):
        if start < match.start():
            ranges.append((start, match.start()))
        start = match.end()
    if start < len(sentence):
        ranges.append((start, len(sentence)))
    return ranges or [(0, len(sentence))]


def _overlaps_match(match, others):
    return any(match.start() < other.end() and other.start() < match.end() for other in others)

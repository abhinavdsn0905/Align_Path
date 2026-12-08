"""Validate model records against source text and the curated vocabulary."""

import json
import re

from skills.normalization import normalize_alias_key, resolve_skill
from skills.sections import _literal_heading, _looks_like_heading, _normalize_heading, section_heading_at, section_spans
from skills.vocabulary import load_vocabulary

from .schema import (
    CRITERION_TYPES,
    EVIDENCE_CATEGORIES,
    EVIDENCE_TYPES,
    REQUIREMENT_CLASSES,
    SKILL_CATEGORIES,
)


MAX_RECORDS = 250
MAX_PHRASE_CHARS = 120
MAX_EXCERPT_CHARS = 600

_CV_FIELDS = {
    "phrase", "start", "end", "evidence_excerpt", "excerpt_start", "excerpt_end",
    "section_heading", "canonical_skill_id", "skill_category",
    "evidence_category", "evidence_type",
}
_JD_FIELDS = {
    "phrase", "start", "end", "evidence_excerpt", "excerpt_start", "excerpt_end",
    "section_heading", "canonical_skill_id", "skill_category", "requirement_class",
}
_SOURCE_FIELDS = {
    "phrase", "start", "end", "evidence_excerpt", "excerpt_start", "excerpt_end",
    "section_heading",
}

_EVIDENCE_TYPE_BY_CATEGORY = {
    "skills_list": "listed_only",
    "projects": "project_context",
    "experience": "experience_context",
    "training": "training_context",
    "education": "education_mention",
    "certifications": "certification_mention",
    "summary": "summary_mention",
    "accomplishments": "accomplishment_mention",
    "uncategorized": "uncategorized",
    "other": "other_section_mention",
}


def validate_cv_response(raw_text, source_text, vocabulary=None):
    """Return valid recognized CV skills and quarantined review candidates."""
    data = _load_response(raw_text, {"skills", "ambiguous_candidates", "unrecognized_candidates"})
    vocabulary = vocabulary or load_vocabulary()
    skill_types_by_id = {skill.skill_id: skill.skill_type for skill in vocabulary.definitions}
    known_phrases = {alias.normalized for alias in vocabulary.aliases}
    spans = section_spans(source_text, "resume", known_skill_phrases=known_phrases)
    failures = []
    valid_skills = []
    candidates = []
    indexed_records = []

    for index, record in enumerate(_bounded_list(data["skills"], "skills")):
        clean, error = _validate_source_record(record, source_text, _CV_FIELDS, spans, source_text)
        if error:
            failures.append(_failure("skill", index, error))
            continue
        skill_category = record.get("skill_category")
        if skill_category not in SKILL_CATEGORIES:
            failures.append(_failure("skill", index, "invalid_skill_category"))
            continue
        if record["evidence_category"] not in EVIDENCE_CATEGORIES:
            failures.append(_failure("skill", index, "invalid_evidence_category"))
            continue
        if record["evidence_type"] not in EVIDENCE_TYPES or (
            record["evidence_type"] != _EVIDENCE_TYPE_BY_CATEGORY[record["evidence_category"]]
        ):
            failures.append(_failure("skill", index, "conflicting_evidence_labels"))
            continue

        mapped_id, map_error = _map_skill(
            clean,
            record["canonical_skill_id"],
            skill_category,
            skill_types_by_id,
            vocabulary,
            is_skill_list=(record["evidence_category"] == "skills_list"),
        )
        if map_error:
            if map_error == "ambiguous_alias_missing_context":
                clean.update({
                    "candidate_id": f"resume:{clean['start']}:{clean['end']}",
                    "source_document": "resume",
                    "skill_category": skill_category,
                    "status": "review",
                    "review_type": "ambiguous_candidates",
                })
                indexed_records.append(("ambiguous_candidates", index, clean))
                continue
            failures.append(_failure("skill", index, map_error))
            continue
        clean.update({
            "candidate_id": f"resume:{clean['start']}:{clean['end']}",
            "source_document": "resume",
            "canonical_skill_id": mapped_id or "",
            "skill_category": skill_category,
            "evidence_category": record["evidence_category"],
            "evidence_type": record["evidence_type"],
            "status": "recognized" if mapped_id else "review",
        })
        indexed_records.append(("skill", index, clean))

    for key in ("ambiguous_candidates", "unrecognized_candidates"):
        for index, record in enumerate(_bounded_list(data[key], key)):
            clean, error = _validate_source_record(record, source_text, _SOURCE_FIELDS, spans, source_text)
            if error:
                failures.append(_failure(key, index, error))
                continue
            clean.update({
                "candidate_id": f"resume:{clean['start']}:{clean['end']}",
                "source_document": "resume",
                "status": "review",
                "review_type": key,
            })
            indexed_records.append((key, index, clean))

    nonduplicate = _remove_duplicate_spans(indexed_records, failures)
    for failure in failures:
        failure["source_document"] = "resume"
    for record_type, _index, clean in nonduplicate:
        if record_type == "skill" and clean["status"] == "recognized":
            valid_skills.append(clean)
        else:
            candidates.append(clean)
    return {
        "skills": valid_skills,
        "review_candidates": candidates,
        "validation_failures": failures,
    }


def validate_jd_response(raw_text, source_text, vocabulary=None):
    """Return valid JD skill requirements, other criteria, and review candidates."""
    required_keys = {"requirements", "other_criteria", "ambiguous_candidates", "unrecognized_candidates"}
    data = _load_response(raw_text, required_keys)
    vocabulary = vocabulary or load_vocabulary()
    skill_types_by_id = {skill.skill_id: skill.skill_type for skill in vocabulary.definitions}
    known_phrases = {alias.normalized for alias in vocabulary.aliases}
    spans = section_spans(source_text, "job", known_skill_phrases=known_phrases)
    failures = []
    requirements = []
    other_criteria = []
    candidates = []
    indexed_records = []

    for index, record in enumerate(_bounded_list(data["requirements"], "requirements")):
        clean, error = _validate_source_record(record, source_text, _JD_FIELDS, spans, source_text)
        if error:
            failures.append(_failure("requirement", index, error))
            continue
        skill_category = record.get("skill_category")
        if skill_category not in SKILL_CATEGORIES:
            failures.append(_failure("requirement", index, "invalid_skill_category"))
            continue
        if record["requirement_class"] not in REQUIREMENT_CLASSES:
            failures.append(_failure("requirement", index, "invalid_requirement_class"))
            continue
        mapped_id, map_error = _map_skill(
            clean,
            record["canonical_skill_id"],
            skill_category,
            skill_types_by_id,
            vocabulary,
            is_skill_list=False,
        )
        if map_error:
            if map_error == "ambiguous_alias_missing_context":
                clean.update({
                    "candidate_id": f"job_description:{clean['start']}:{clean['end']}",
                    "source_document": "job_description",
                    "skill_category": skill_category,
                    "status": "review",
                    "review_type": "ambiguous_candidates",
                })
                indexed_records.append(("ambiguous_candidates", index, clean))
                continue
            failures.append(_failure("requirement", index, map_error))
            continue
        clean.update({
            "candidate_id": f"job_description:{clean['start']}:{clean['end']}",
            "source_document": "job_description",
            "canonical_skill_id": mapped_id or "",
            "skill_category": skill_category,
            "requirement_class": record["requirement_class"],
            "status": "recognized" if mapped_id else "review",
        })
        indexed_records.append(("requirement", index, clean))

    for index, record in enumerate(_bounded_list(data["other_criteria"], "other_criteria")):
        clean, error = _validate_source_record(
            record, source_text, _SOURCE_FIELDS | {"criterion_type"}, spans, source_text
        )
        if error:
            failures.append(_failure("other_criterion", index, error))
            continue
        if record["criterion_type"] not in CRITERION_TYPES:
            failures.append(_failure("other_criterion", index, "invalid_criterion_type"))
            continue
        clean.update({
            "candidate_id": f"job_description:{clean['start']}:{clean['end']}",
            "source_document": "job_description",
            "criterion_type": record["criterion_type"],
        })
        indexed_records.append(("other_criterion", index, clean))

    for key in ("ambiguous_candidates", "unrecognized_candidates"):
        for index, record in enumerate(_bounded_list(data[key], key)):
            clean, error = _validate_source_record(record, source_text, _SOURCE_FIELDS, spans, source_text)
            if error:
                failures.append(_failure(key, index, error))
                continue
            clean.update({
                "candidate_id": f"job_description:{clean['start']}:{clean['end']}",
                "source_document": "job_description",
                "status": "review",
                "review_type": key,
            })
            indexed_records.append((key, index, clean))

    nonduplicate = _remove_duplicate_spans(indexed_records, failures)
    for failure in failures:
        failure["source_document"] = "job_description"
    for record_type, _index, clean in nonduplicate:
        if record_type == "requirement" and clean["status"] == "recognized":
            requirements.append(clean)
        elif record_type == "other_criterion":
            other_criteria.append(clean)
        else:
            candidates.append(clean)
    return {
        "requirements": requirements,
        "other_criteria": other_criteria,
        "review_candidates": candidates,
        "validation_failures": failures,
    }


def _load_response(raw_text, expected_keys):
    try:
        data = json.loads(raw_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("malformed_json") from exc
    if not isinstance(data, dict) or set(data) != expected_keys:
        raise ValueError("unexpected_response_structure")
    return data


def _bounded_list(value, field):
    if not isinstance(value, list) or len(value) > MAX_RECORDS:
        raise ValueError(f"invalid_{field}_list")
    return value


def _validate_source_record(record, source_text, expected_fields, spans, raw_source=""):
    if not isinstance(record, dict) or set(record) != expected_fields:
        return None, "unexpected_fields"
    phrase = record.get("phrase")
    excerpt = record.get("evidence_excerpt")
    heading = record.get("section_heading")
    positions = (record.get("start"), record.get("end"), record.get("excerpt_start"), record.get("excerpt_end"))
    if not isinstance(phrase, str) or not phrase.strip() or len(phrase) > MAX_PHRASE_CHARS:
        return None, "invalid_phrase"
    if not isinstance(excerpt, str) or not excerpt or len(excerpt) > MAX_EXCERPT_CHARS:
        return None, "invalid_evidence_excerpt"
    if not isinstance(heading, str) or len(heading) > 120:
        return None, "invalid_section_heading"
    if any(type(position) is not int for position in positions):
        return None, "invalid_offsets"
    start, end, excerpt_start, excerpt_end = positions

    anchored, anchor_error = _anchor_to_source(
        source_text, phrase, excerpt, start, end, excerpt_start, excerpt_end
    )
    if anchor_error:
        return None, anchor_error
    start, end, excerpt_start, excerpt_end = anchored

    if heading and not _heading_matches(heading, spans, start, raw_source):
        return None, "section_heading_mismatch"
    return {
        "phrase": phrase,
        "start": start,
        "end": end,
        "evidence_excerpt": excerpt,
        "excerpt_start": excerpt_start,
        "excerpt_end": excerpt_end,
        "section_heading": heading,
    }, None


def _anchor_to_source(source_text, phrase, excerpt, start, end, excerpt_start, excerpt_end):
    """Verify exact source provenance, re-aligning minor LLM offset drift when unambiguous."""
    text_len = len(source_text)
    exact_bounds = 0 <= excerpt_start <= start < end <= excerpt_end <= text_len
    if (
        exact_bounds
        and source_text[start:end] == phrase
        and source_text[excerpt_start:excerpt_end] == excerpt
        and phrase in excerpt
    ):
        return (start, end, excerpt_start, excerpt_end), None

    if phrase not in excerpt:
        return None, "excerpt_not_in_source"

    excerpt_occurrences = []
    search_from = 0
    while True:
        idx = source_text.find(excerpt, search_from)
        if idx == -1:
            break
        excerpt_occurrences.append(idx)
        search_from = idx + 1

    if not excerpt_occurrences:
        if exact_bounds and source_text[start:end] != phrase and source_text[excerpt_start:excerpt_end] != excerpt:
            if phrase not in source_text:
                return None, "phrase_not_at_source_offsets"
        return None, "excerpt_not_in_source"

    chosen_excerpt_start = min(excerpt_occurrences, key=lambda pos: abs(pos - excerpt_start))
    chosen_excerpt_end = chosen_excerpt_start + len(excerpt)

    phrase_offsets = []
    rel_from = 0
    while True:
        rel_idx = excerpt.find(phrase, rel_from)
        if rel_idx == -1:
            break
        phrase_offsets.append(chosen_excerpt_start + rel_idx)
        rel_from = rel_idx + 1
    if not phrase_offsets:
        return None, "phrase_not_at_source_offsets"

    chosen_start = min(phrase_offsets, key=lambda pos: abs(pos - start))
    chosen_end = chosen_start + len(phrase)
    return (chosen_start, chosen_end, chosen_excerpt_start, chosen_excerpt_end), None


def _heading_matches(heading, spans, position, source_text=""):
    expected_heading = section_heading_at(spans, position)
    cleaned = heading.rstrip(":：").strip()
    if expected_heading and expected_heading.rstrip(":：").strip() == cleaned:
        return True
    if not source_text:
        return False
    common_one_word_headings = {
        "education", "experience", "training", "certifications", "certificates",
        "eligibility", "skills", "projects", "summary", "responsibilities",
        "qualifications", "requirements", "tools",
    }
    tracked = None
    offset = 0
    for line in source_text.splitlines(keepends=True):
        if offset >= position:
            break
        normalized = _normalize_heading(line)
        if normalized in common_one_word_headings or _looks_like_heading(line):
            tracked = _literal_heading(line)
        offset += len(line)
    return bool(tracked and tracked.rstrip(":：").strip() == cleaned)


def _matching_aliases_in_phrase(phrase, vocabulary):
    """Find exact or whole-phrase vocabulary aliases present in the extracted phrase."""
    exact = resolve_skill(phrase, vocabulary)
    if exact is not None:
        return [exact]

    matches = []
    for alias in vocabulary.aliases:
        parts = alias.text.split()
        if not parts:
            continue
        pattern = r"(?<!\w)" + r"\s+".join(re.escape(part) for part in parts) + r"(?!\w)"
        if re.search(pattern, phrase, re.IGNORECASE):
            matches.append(alias)
    return matches


def _alias_context_satisfied(alias, excerpt, is_skill_list):
    if not alias.required_context or is_skill_list:
        return True
    excerpt_key = normalize_alias_key(excerpt)
    for clue in alias.required_context:
        clue_key = normalize_alias_key(clue)
        if clue_key and clue_key in excerpt_key:
            return True
    return False


def _map_skill(record, supplied_id, skill_category, skill_types_by_id, vocabulary, is_skill_list=False):
    """Validate canonical skill IDs and technical/soft category against the vocabulary."""
    if supplied_id and supplied_id not in skill_types_by_id:
        return None, "unapproved_canonical_id"

    phrase = record["phrase"]
    excerpt = record["evidence_excerpt"]
    candidates = _matching_aliases_in_phrase(phrase, vocabulary)

    if supplied_id:
        if skill_types_by_id[supplied_id] != skill_category:
            return None, "conflicting_skill_category"
        matching_for_id = [alias for alias in candidates if alias.skill_id == supplied_id]
        if not matching_for_id:
            return None, "canonical_id_not_supported_by_vocabulary_match"
        if any(_alias_context_satisfied(alias, excerpt, is_skill_list) for alias in matching_for_id):
            return supplied_id, None
        return None, "ambiguous_alias_missing_context"

    satisfied_ids = {
        alias.skill_id
        for alias in candidates
        if alias.skill_type == skill_category
        and _alias_context_satisfied(alias, excerpt, is_skill_list)
    }
    if len(satisfied_ids) == 1:
        return next(iter(satisfied_ids)), None
    return None, None


def _remove_duplicate_spans(indexed_records, failures):
    by_span = {}
    for record_type, index, record in indexed_records:
        by_span.setdefault((record["start"], record["end"]), []).append((record_type, index, record))
    output = []
    for occurrences in by_span.values():
        if len(occurrences) > 1:
            for record_type, index, _record in occurrences:
                failures.append(_failure(record_type, index, "duplicate_or_conflicting_span"))
            continue
        output.extend(occurrences)
    return output


def _failure(record_type, index, reason):
    return {"record_type": record_type, "record_index": index, "reason": reason}

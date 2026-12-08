"""Evaluation metrics and dataset benchmark runners for deterministic vs. shadow extraction."""

import csv
from pathlib import Path

from skills import extract_job_skills, extract_resume_skills
from skills.normalization import normalize_alias_key
from skills.vocabulary import load_vocabulary

from .adapter import canonical_section_for_category
from .cv import extract_cv_with_llm
from .jd import extract_jd_with_llm
from .privacy import redact_personal_information
from .validation import validate_cv_response, validate_jd_response


def compute_prf(tp, fp, fn):
    """Compute micro precision, recall, and F1 without dividing by zero."""
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def evaluate_annotated_pairs(pairs, provider=None, vocabulary=None):
    """Evaluate deterministic extraction (and optional shadow LLM) on annotated CV/JD pairs."""
    vocabulary = vocabulary or load_vocabulary()
    det_cv_counts = [0, 0, 0]
    det_jd_counts = [0, 0, 0]
    det_class_agree = [0, 0]
    det_section_agree = [0, 0]

    llm_cv_counts = [0, 0, 0]
    llm_jd_counts = [0, 0, 0]
    llm_class_agree = [0, 0]
    llm_section_agree = [0, 0]
    llm_excerpt_valid = [0, 0]  # valid_records, total_attempted_records
    llm_failures = 0

    for pair in pairs:
        cv_text = pair["cv_text"]
        jd_text = pair["jd_text"]
        gold_cv_skills = set(pair["gold_cv_skills"])
        gold_jd_skills = set(pair["gold_jd_skills"])
        gold_jd_classes = pair.get("gold_jd_classes", {})
        gold_cv_sections = pair.get("gold_cv_sections", {})

        det_cv = extract_resume_skills(cv_text, vocabulary=vocabulary)
        det_jd = extract_job_skills(jd_text, vocabulary=vocabulary)

        _accumulate_prf(det_cv_counts, {s.skill_id for s in det_cv.canonical_skills}, gold_cv_skills)
        _accumulate_prf(det_jd_counts, {s.skill_id for s in det_jd.canonical_skills}, gold_jd_skills)

        det_jd_class_map = _deterministic_job_class_map(det_jd.mentions)
        for skill_id, gold_cls in gold_jd_classes.items():
            if skill_id in det_jd_class_map:
                det_class_agree[1] += 1
                if det_jd_class_map[skill_id] == gold_cls:
                    det_class_agree[0] += 1

        det_cv_section_map = _deterministic_cv_section_map(det_cv.mentions)
        for skill_id, gold_sec in gold_cv_sections.items():
            if skill_id in det_cv_section_map:
                det_section_agree[1] += 1
                if gold_sec in det_cv_section_map[skill_id]:
                    det_section_agree[0] += 1

        if provider is not None:
            red_cv = redact_personal_information(cv_text)
            red_jd = redact_personal_information(jd_text)
            try:
                cv_raw = extract_cv_with_llm(red_cv, provider, vocabulary=vocabulary)
                cv_val = validate_cv_response(cv_raw, red_cv, vocabulary=vocabulary)
                jd_raw = extract_jd_with_llm(red_jd, provider, vocabulary=vocabulary)
                jd_val = validate_jd_response(jd_raw, red_jd, vocabulary=vocabulary)
            except Exception:
                llm_failures += 1
                continue

            cv_valid_n = len(cv_val["skills"]) + len(cv_val["review_candidates"])
            jd_valid_n = len(jd_val["requirements"]) + len(jd_val["other_criteria"]) + len(jd_val["review_candidates"])
            fail_n = len(cv_val["validation_failures"]) + len(jd_val["validation_failures"])
            llm_excerpt_valid[0] += cv_valid_n + jd_valid_n
            llm_excerpt_valid[1] += cv_valid_n + jd_valid_n + fail_n

            _accumulate_prf(llm_cv_counts, {r["canonical_skill_id"] for r in cv_val["skills"]}, gold_cv_skills)
            _accumulate_prf(llm_jd_counts, {r["canonical_skill_id"] for r in jd_val["requirements"]}, gold_jd_skills)

            llm_jd_class_map = _llm_job_class_map(jd_val["requirements"])
            for skill_id, gold_cls in gold_jd_classes.items():
                if skill_id in llm_jd_class_map:
                    llm_class_agree[1] += 1
                    if llm_jd_class_map[skill_id] == gold_cls:
                        llm_class_agree[0] += 1

            llm_cv_section_map = _llm_cv_section_map(cv_val["skills"])
            for skill_id, gold_sec in gold_cv_sections.items():
                if skill_id in llm_cv_section_map:
                    llm_section_agree[1] += 1
                    if gold_sec in llm_cv_section_map[skill_id]:
                        llm_section_agree[0] += 1

    report = {
        "pair_count": len(pairs),
        "deterministic": {
            "cv_skills": compute_prf(*det_cv_counts),
            "jd_skills": compute_prf(*det_jd_counts),
            "jd_class_agreement": _ratio(det_class_agree),
            "cv_section_accuracy": _ratio(det_section_agree),
        },
    }
    if provider is not None:
        total_records = llm_excerpt_valid[1]
        valid_records = llm_excerpt_valid[0]
        report["llm_shadow"] = {
            "cv_skills": compute_prf(*llm_cv_counts),
            "jd_skills": compute_prf(*llm_jd_counts),
            "jd_class_agreement": _ratio(llm_class_agree),
            "cv_section_accuracy": _ratio(llm_section_agree),
            "excerpt_validity_rate": round(valid_records / total_records, 4) if total_records else 0.0,
            "unsupported_extraction_rate": round((total_records - valid_records) / total_records, 4) if total_records else 0.0,
            "provider_or_validation_failures": llm_failures,
        }
    return report


def evaluate_csv_dataset(csv_path, document_type, text_column, gold_column="manual_skills", limit=None, vocabulary=None):
    """Evaluate skill extraction against pipe-delimited gold labels scoped to app vocabulary."""
    vocabulary = vocabulary or load_vocabulary()
    alias_to_id = {alias.normalized: alias.skill_id for alias in vocabulary.aliases}
    extractor = extract_resume_skills if document_type == "resume" else extract_job_skills

    counts = [0, 0, 0]
    annotated_rows = 0
    out_of_vocab_labels = set()

    with Path(csv_path).open(encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            raw_gold = (row.get(gold_column) or "").strip()
            if not raw_gold:
                continue
            annotated_rows += 1
            if limit is not None and annotated_rows > limit:
                annotated_rows -= 1
                break
            gold_ids = set()
            for label in raw_gold.split("|"):
                cleaned = label.strip()
                if not cleaned:
                    continue
                skill_id = alias_to_id.get(normalize_alias_key(cleaned))
                if skill_id:
                    gold_ids.add(skill_id)
                else:
                    out_of_vocab_labels.add(cleaned)

            extracted = extractor(row.get(text_column) or "", vocabulary=vocabulary)
            pred_ids = {s.skill_id for s in extracted.canonical_skills}
            _accumulate_prf(counts, pred_ids, gold_ids)

    return {
        "dataset": str(csv_path),
        "document_type": document_type,
        "annotated_rows_evaluated": annotated_rows,
        "scoped_to_app_vocabulary": True,
        "out_of_vocabulary_gold_label_count": len(out_of_vocab_labels),
        "metrics": compute_prf(*counts),
    }


def _accumulate_prf(counts, pred_ids, gold_ids):
    counts[0] += len(pred_ids & gold_ids)
    counts[1] += len(pred_ids - gold_ids)
    counts[2] += len(gold_ids - pred_ids)


def _ratio(pair):
    matched, total = pair
    return {"matched": matched, "total": total, "rate": round(matched / total, 4) if total else 0.0}


def _deterministic_job_class_map(mentions):
    priority = {"Contextual/Uncertain": 1, "Preferred": 2, "Required": 3}
    grouped = {}
    for m in mentions:
        if m.status == "recognized" and m.skill_id:
            cls = m.requirement_class or "Contextual/Uncertain"
            grouped[m.skill_id] = max(grouped.get(m.skill_id, cls), cls, key=lambda c: priority.get(c, 1))
    return grouped


def _llm_job_class_map(records):
    priority = {"Contextual/Uncertain": 1, "Preferred": 2, "Required": 3}
    grouped = {}
    for r in records:
        sid = r.get("canonical_skill_id")
        if sid:
            cls = r.get("requirement_class") or "Contextual/Uncertain"
            grouped[sid] = max(grouped.get(sid, cls), cls, key=lambda c: priority.get(c, 1))
    return grouped


def _deterministic_cv_section_map(mentions):
    grouped = {}
    for m in mentions:
        if m.status == "recognized" and m.skill_id:
            grouped.setdefault(m.skill_id, set()).add(m.section)
    return grouped


def _llm_cv_section_map(records):
    grouped = {}
    for r in records:
        sid = r.get("canonical_skill_id")
        if sid:
            grouped.setdefault(sid, set()).add(canonical_section_for_category(r.get("evidence_category")))
    return grouped

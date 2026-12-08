"""Generate validated AI suggestions without changing deterministic results."""

import json
import re

from .providers import ProviderConfigurationError, create_provider


SYSTEM_INSTRUCTION = """You write careful, plain-language career-development suggestions.
The supplied structured assessment is authoritative. Do not calculate or state a
coverage percentage, change any classification, or claim skill competence or
hiring outcomes. Use only supplied skill IDs, target_job_title, existing
resume skills, and evidence metadata. Tie every recommendation and roadmap
action to a listed technical or soft skill gap, referencing existing resume
skills or project background when helpful. Include specific topics, practical
tasks, and expected outcomes in each roadmap step (never generic advice like
'learn Python'). Do not invent experience, projects, credentials, courses,
resource names, or URLs. Resume suggestions must ask the person to describe
only work they actually completed. Return only JSON with these keys:
assessment_explanation, main_gaps, recommendations, resume_suggestions,
roadmap_30_days, roadmap_60_days. Each gap has skill_id and explanation; each
recommendation has skill_id and recommendation; each resume suggestion has
skill_id and suggestion; each roadmap item has days, skill_ids, and activity.
Roadmap skill_ids must refer only to supplied required or preferred gaps.
roadmap_30_days must cover Days 1-30 continuously (ending at Day 30), and
roadmap_60_days must cover Days 31-60 continuously (ending at Day 60).
Prioritize required gaps before preferred gaps."""


MAX_TEXT_CHARS = 900
MAX_ITEMS = 8
RESOURCE_OR_CREDENTIAL_PATTERN = re.compile(
    r"https?://|www\.|\b(?:coursera|udemy|edx|bootcamp|certification|certificate)\b",
    re.IGNORECASE,
)
HIRING_OR_PROFICIENCY_CLAIM_PATTERN = re.compile(
    r"\b(?:guarantee(?:d)?\s+(?:a\s+)?(?:job|hire|selection)|will\s+be\s+hired|"
    r"hiring\s+probability|employable|unemployable|proficient\s+in|expert\s+in)\b",
    re.IGNORECASE,
)

_SKILL_GUIDANCE_TEMPLATES = {
    "sql": (
        "Schema design, JOINs, GROUP BY aggregations, and query filtering",
        "Design a 3-table relational schema and write parameterized SELECT, JOIN, and aggregation queries",
        "Produce documented SQL scripts with verified query outputs.",
        "Build indexed analytics/reporting queries and verify query accuracy against edge-case test data in a real backend module. Outcome: Verified query suite with repeatable seed and assertion scripts.",
    ),
    "mysql": (
        "MySQL schema design, indexing, and Python connector integration",
        "Migrate a small data model into MySQL, add primary/foreign keys, and test CRUD queries",
        "Demonstrate a working MySQL-backed module with sample query benchmarks.",
        "Configure connection handling, transactional writes, and query-plan checks across multi-table operations. Outcome: Production-style MySQL persistence layer with verified integration tests.",
    ),
    "postgresql": (
        "PostgreSQL tables, migrations, and relational querying",
        "Connect an application service to PostgreSQL, run schema migrations, and verify indexed queries",
        "Document schema migrations and query plans in a repository README.",
        "Add parameterized constraints, migration rollback checks, and integration tests covering concurrent writes. Outcome: Reliable schema migration history and passing database integration checks.",
    ),
    "django": (
        "Django models, URL routing, views/templates, and form validation",
        "Build a small multi-view Django feature with model persistence and unit tests",
        "Ship a tested Django endpoint or form workflow with clean request/response validation.",
        "Extend the workflow with server-side validation rules, session/error-state handling, and end-to-end Django TestCase coverage. Outcome: Complete Django feature verified from form submission through rendered templates.",
    ),
    "flask": (
        "Flask blueprints, request routing, and JSON/template responses",
        "Create a focused Flask service with 2-3 routes, input validation, and pytest/unittest checks",
        "Deliver a runnable Flask micro-service with automated endpoint tests.",
        "Structure blueprints, consistent JSON error handlers, and automated request/response contract tests. Outcome: Cleanly structured Flask service ready for local or container execution.",
    ),
    "fastapi": (
        "FastAPI path operations, Pydantic request schemas, and OpenAPI validation",
        "Implement a typed FastAPI endpoint with Pydantic validation and TestClient tests",
        "Verify automatic schema validation and passing API tests.",
        "Add dependency-injected validation, structured error responses, and integration tests for invalid payload edge cases. Outcome: Documented FastAPI endpoints with full request/error verification.",
    ),
    "docker": (
        "Dockerfile authoring, multi-stage images, and container environment configuration",
        "Containerize a small web/API service with a minimal Dockerfile and healthcheck",
        "Run the containerized service locally with reproducible build instructions.",
        "Add multi-container orchestration or compose configuration with environment variable hygiene and startup checks. Outcome: Single-command container build and verified runtime smoke test.",
    ),
    "html": (
        "Semantic HTML5 landmarks, accessible forms, and document structure",
        "Refactor a static or template page using semantic landmarks, labels, and ARIA attributes",
        "Pass basic keyboard-navigation and HTML validation checks.",
        "Audit interactive forms, error announcements, and multi-section templates for accessibility and structure. Outcome: Clean semantic markup passing validation and keyboard checks.",
    ),
    "css": (
        "CSS Flexbox/Grid layouts, responsive breakpoints, and component styling",
        "Build a responsive 2-column dashboard layout that adapts cleanly to mobile widths",
        "Verify zero horizontal overflow across desktop and mobile viewports.",
        "Refine component states (focus, error, print/compact layouts) and responsive cards without layout shifts. Outcome: Consistent responsive stylesheet tested across breakpoints.",
    ),
    "rest-api": (
        "REST resource naming, HTTP status codes, and JSON error contracts",
        "Design and test CRUD endpoints returning consistent JSON payloads and status codes",
        "Document endpoint contracts with reproducible curl/test examples.",
        "Add pagination/filtering contracts, boundary status-code checks (400/404), and automated API integration tests. Outcome: Consistent, contract-tested REST endpoints.",
    ),
    "communication": (
        "Technical documentation, design-decision explanations, and project presentations",
        "Write clear README setup instructions, module design notes, and API/feature trade-offs for a project",
        "Produce clear written documentation explaining technical decisions.",
        "Prepare and practice a structured 5-minute project presentation explaining architecture decisions, constraints, and observed results, and tighten PR/issue summaries. Outcome: Reproducible project walkthrough script and concise technical decision log.",
    ),
    "problem-solving": (
        "Root-cause debugging, edge-case decomposition, and reproducible issue logs",
        "Break down two non-trivial bugs or logic problems with documented trade-offs and tests",
        "Maintain concise debugging notes and regression tests verifying each fix.",
        "Diagnose an end-to-end integration or performance bottleneck, compare candidate fixes systematically, and add automated regression checks. Outcome: Documented root-cause analysis and verified fix.",
    ),
    "attention-to-detail": (
        "Input validation, edge-case coverage, automated testing, and code-review checklists",
        "Audit one module for missing input validation or boundary failures and write targeted edge-case tests",
        "Catch edge-case defects systematically through explicit assertions and validation rules.",
        "Run structured pre-merge code reviews using a QA checklist covering empty/malformed inputs, error messages, and full test verification. Outcome: Documented review checklist and regression-tested workflow.",
    ),
    "time-management": (
        "Milestone scoping, task prioritization, and deadline tracking",
        "Break a 2-week build into daily scoped deliverables with explicit completion criteria",
        "Deliver incremental milestones on schedule with clear scope prioritization.",
        "Plan and execute a multi-week build cycle with dependency ordering, buffer time for testing, and retrospective adjustments. Outcome: Completed milestone log with verified deliverables.",
    ),
    "teamwork": (
        "Collaborative code review, issue tracking, and shared Git branch workflows",
        "Practice structured commit messages, small pull requests, and clear review feedback",
        "Show clear collaborative workflow habits across feature branches.",
        "Coordinate an end-to-end feature-review cycle covering issue handoff notes, conflict resolution, and post-review test verification. Outcome: Traceable collaboration and review history.",
    ),
}

_TECHNICAL_BRIDGE_DOMAINS = {
    "docker": {"python", "django", "flask", "fastapi", "rest-api", "postgresql", "mysql"},
    "fastapi": {"python", "django", "flask", "rest-api", "sql"},
    "django": {"python", "flask", "fastapi", "sql", "html", "css"},
    "flask": {"python", "django", "fastapi", "rest-api"},
    "rest-api": {"python", "django", "flask", "fastapi", "javascript"},
    "sql": {"python", "django", "mysql", "postgresql"},
    "postgresql": {"python", "django", "sql"},
    "mysql": {"python", "django", "sql"},
}


def _comparison_rows(group, skill_type="technical"):
    rows = []
    for item in (*group.matched, *group.missing):
        rows.append(
            {
                "skill_id": item.skill_id,
                "skill": item.canonical_name,
                "skill_type": skill_type,
                "state": "detected" if item.resume_mentions else "not_detected",
                "resume_evidence": [
                    {
                        "section": mention.section,
                        "evidence_type": mention.evidence_type or "unspecified",
                    }
                    for mention in item.resume_mentions
                ],
            }
        )
    return rows


def build_structured_assessment(result, job_title=""):
    """Build a bounded structured summary excluding source text, excerpts, and PII."""
    tech_required = _comparison_rows(result.required, "technical")
    tech_preferred = _comparison_rows(result.preferred, "technical")
    soft = getattr(result, "soft", None)
    soft_required = _comparison_rows(soft.required, "soft") if soft else []
    soft_preferred = _comparison_rows(soft.preferred, "soft") if soft else []

    project_skills = set()
    project_skills_by_id = {}
    for mention in result.resume_mentions:
        if (
            mention.status == "recognized"
            and mention.canonical_name
            and mention.skill_id
            and mention.section.casefold() in {"projects", "professional experience"}
        ):
            project_skills.add(mention.canonical_name)
            project_skills_by_id[mention.skill_id] = mention.canonical_name

    additional_soft = sorted(item.canonical_name for item in soft.additional) if soft else []
    payload = {
        "required_skills": tech_required + soft_required,
        "preferred_skills": tech_preferred + soft_preferred,
        "technical_required_skills": tech_required,
        "technical_preferred_skills": tech_preferred,
        "soft_required_skills": soft_required,
        "soft_preferred_skills": soft_preferred,
        "contextual_skill_names": sorted(
            {item.canonical_name for item in (*result.contextual.overlapping, *result.contextual.not_detected)}
            | ({item.canonical_name for item in (*soft.contextual.overlapping, *soft.contextual.not_detected)} if soft else set())
        ),
        "additional_resume_skills": sorted(
            {item.canonical_name for item in result.additional} | set(additional_soft)
        ),
        "existing_project_skills": sorted(project_skills),
        "existing_project_skill_ids": project_skills_by_id,
    }
    if job_title and isinstance(job_title, str) and job_title.strip():
        payload["target_job_title"] = job_title.strip()[:80]
    return payload


def _gap_ids(structured):
    return {
        row["skill_id"]
        for category in ("required_skills", "preferred_skills")
        for row in structured[category]
        if row["state"] == "not_detected"
    }


def _known_ids(structured):
    ids = set()
    for category in ("required_skills", "preferred_skills"):
        ids.update(row["skill_id"] for row in structured[category])
    return ids


def _clean_text(value, field_name):
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_TEXT_CHARS:
        raise ValueError(f"Invalid {field_name}")
    if RESOURCE_OR_CREDENTIAL_PATTERN.search(value):
        raise ValueError(f"Unsupported resource or credential in {field_name}")
    if HIRING_OR_PROFICIENCY_CLAIM_PATTERN.search(value):
        raise ValueError(f"Unsupported hiring or proficiency claim in {field_name}")
    return value.strip()


def _strip_json_fences(raw_text):
    if not isinstance(raw_text, str):
        return raw_text
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def validate_insights(raw_text, structured):
    """Check shape, lengths, and skill IDs before displaying provider output."""
    data = json.loads(_strip_json_fences(raw_text))
    required_keys = {
        "assessment_explanation", "main_gaps", "recommendations",
        "resume_suggestions", "roadmap_30_days", "roadmap_60_days",
    }
    if not isinstance(data, dict) or set(data) != required_keys:
        raise ValueError("Unexpected response structure")

    data["assessment_explanation"] = _clean_text(
        data["assessment_explanation"], "assessment explanation"
    )
    gap_ids = _gap_ids(structured)
    known_ids = _known_ids(structured)

    for key in ("main_gaps", "recommendations", "resume_suggestions"):
        items = data[key]
        if not isinstance(items, list) or len(items) > MAX_ITEMS:
            raise ValueError(f"Invalid {key}")
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("skill_id"), str):
                raise ValueError(f"Invalid item in {key}")
            allowed_ids = gap_ids if key in {"main_gaps", "recommendations"} else known_ids
            if item["skill_id"] not in allowed_ids:
                raise ValueError(f"Unsupported skill ID in {key}")
            text_key = {
                "main_gaps": "explanation",
                "recommendations": "recommendation",
                "resume_suggestions": "suggestion",
            }[key]
            if set(item) != {"skill_id", text_key}:
                raise ValueError(f"Unexpected fields in {key}")
            item[text_key] = _clean_text(item[text_key], key)

    for key in ("roadmap_30_days", "roadmap_60_days"):
        items = data[key]
        if not isinstance(items, list) or len(items) > MAX_ITEMS:
            raise ValueError(f"Invalid {key}")
        for item in items:
            if not isinstance(item, dict) or set(item) != {"days", "skill_ids", "activity"}:
                raise ValueError(f"Invalid item in {key}")
            if not isinstance(item["days"], str) or len(item["days"]) > 40:
                raise ValueError(f"Invalid timeframe in {key}")
            if not isinstance(item["skill_ids"], list) or not item["skill_ids"]:
                raise ValueError(f"Invalid skills in {key}")
            if any(skill_id not in gap_ids for skill_id in item["skill_ids"]):
                raise ValueError(f"Unsupported roadmap skill in {key}")
            item["activity"] = _clean_text(item["activity"], key)

    return data


def _partition_day_ranges(start_day, end_day, count):
    """Split [start_day, end_day] into contiguous inclusive ranges covering the full span."""
    if count <= 0:
        return []
    ranges = []
    cursor = start_day
    for index in range(count):
        remaining_slots = count - index
        remaining_days = end_day - cursor + 1
        span = max(1, round(remaining_days / remaining_slots))
        slot_end = end_day if index == count - 1 else min(end_day - (remaining_slots - 1), cursor + span - 1)
        ranges.append(f"Days {cursor}-{slot_end}")
        cursor = slot_end + 1
    return ranges


def _distribute_gaps(gaps, max_slots=4):
    """Group gap rows into ordered buckets, keeping technical and soft skills separate."""
    if not gaps:
        return []
    if len(gaps) == 1:
        return [[gaps[0]], [gaps[0]]]
    tech_gaps = [row for row in gaps if row.get("skill_type", "technical") == "technical"]
    soft_gaps = [row for row in gaps if row.get("skill_type", "technical") == "soft"]
    if tech_gaps and soft_gaps:
        tech_slots = max(1, max_slots - 1) if len(tech_gaps) <= 2 else max(2, max_slots - 1)
        if len(soft_gaps) >= 2 and len(tech_gaps) <= 2:
            tech_slots = len(tech_gaps)
        soft_slots = max(1, max_slots - tech_slots)
        return _chunk_same_type(tech_gaps, tech_slots) + _chunk_same_type(soft_gaps, soft_slots)
    return _chunk_same_type(gaps, max_slots)


def _chunk_same_type(rows, slot_limit):
    if not rows:
        return []
    if len(rows) <= slot_limit:
        return [[row] for row in rows]
    buckets = [[] for _ in range(slot_limit)]
    for index, row in enumerate(rows[: slot_limit * 2]):
        buckets[index % slot_limit].append(row)
    return [bucket for bucket in buckets if bucket]


def _relevant_technical_anchor(row, project_skills_by_id):
    """Return a natural project anchor only when technically related; never force unrelated bridges."""
    if row.get("skill_type", "technical") != "technical":
        return ""
    related_ids = _TECHNICAL_BRIDGE_DOMAINS.get(row["skill_id"], set())
    matches = [name for sid, name in project_skills_by_id.items() if sid in related_ids]
    if not matches:
        return ""
    return ", ".join(matches[:2])


def _guidance_for_gap(row, role_phrase, project_skills_by_id):
    """Build topic, practical task, and progressive Days 31-60 activity tailored to skill type."""
    skill_id = row["skill_id"]
    skill_name = row["skill"]
    skill_type = row.get("skill_type", "technical")
    if skill_id in _SKILL_GUIDANCE_TEMPLATES:
        topics, task, outcome, phase_60 = _SKILL_GUIDANCE_TEMPLATES[skill_id]
    elif skill_type == "soft":
        topics = f"practical {skill_name.lower()} routines in project reviews and documentation"
        task = f"Apply {skill_name} deliberately during a build sprint with written reflection notes"
        outcome = f"Produce concrete documentation showing {skill_name.lower()} in completed project work."
        phase_60 = (
            f"Lead an end-to-end project review, architecture presentation, or QA walkthrough applying {skill_name}. "
            "Outcome: Verified walkthrough notes and peer/self-review checklist."
        )
    else:
        topics = f"core {skill_name} fundamentals, workflows, and verification tests"
        task = f"Implement a focused {skill_name} module{role_phrase} with automated checks"
        outcome = f"Deliver a working, tested {skill_name} example in a project repository."
        phase_60 = (
            f"Integrate {skill_name} into an end-to-end application workflow{role_phrase} with failure-mode tests and setup documentation. "
            "Outcome: Verified integration tests and clear usage docs."
        )

    anchor = _relevant_technical_anchor(row, project_skills_by_id)
    bridge = f" Apply it alongside your existing {anchor} work." if anchor else ""
    return {
        "topics": topics,
        "recommendation": f"Focus on {topics}. Task: {task}.{bridge} Outcome: {outcome}",
        "phase_30": f"Topics: {topics}. Task: {task}. Outcome: {outcome}",
        "phase_60": f"Build on Days 1-30: {phase_60}",
    }


def deterministic_fallback(structured):
    """Create a tailored gap-based plan using role, skill type, and genuine project context."""
    gaps = [
        row for key in ("required_skills", "preferred_skills")
        for row in structured[key] if row["state"] == "not_detected"
    ]
    target_title = structured.get("target_job_title", "")
    role_phrase = f" for {target_title}" if target_title else ""

    project_skills = structured.get("existing_project_skills", [])
    project_skills_by_id = dict(structured.get("existing_project_skill_ids", {}))
    matched_names = [
        row["skill"]
        for row in structured["required_skills"]
        if row["state"] == "detected"
    ]
    anchor_list = (project_skills or matched_names)[:3]
    anchor_skills = ", ".join(anchor_list)

    main_gaps = [
        {
            "skill_id": row["skill_id"],
            "explanation": (
                f"{row['skill']} ({row.get('skill_type', 'technical')} skill) was not detected in the resume text"
                + (f" for {target_title}." if target_title else ".")
            ),
        }
        for row in gaps[:MAX_ITEMS]
    ]
    recommendations = [
        {
            "skill_id": row["skill_id"],
            "recommendation": _guidance_for_gap(row, role_phrase, project_skills_by_id)["recommendation"],
        }
        for row in gaps[:MAX_ITEMS]
    ]
    resume_suggestions = [
        {
            "skill_id": row["skill_id"],
            "suggestion": (
                f"If you have completed work involving {row['skill']}, describe the specific task and outcome; "
                "do not add experience you have not completed."
            ),
        }
        for row in gaps[:MAX_ITEMS]
    ]
    listed_only_rows = [
        row for key in ("required_skills", "preferred_skills")
        for row in structured[key]
        if row["state"] == "detected"
        and row["resume_evidence"]
        and all(evidence["evidence_type"] == "listed_only" for evidence in row["resume_evidence"])
    ]
    resume_suggestions.extend(
        {
            "skill_id": row["skill_id"],
            "suggestion": (
                f"Your resume lists {row['skill']} in Skills without project or work context; "
                "if you applied it in a real project or role, add a truthful example."
            ),
        }
        for row in listed_only_rows[: max(0, MAX_ITEMS - len(resume_suggestions))]
    )
    evidence_rows = [
        row for key in ("required_skills", "preferred_skills")
        for row in structured[key]
        if row["state"] == "detected"
        and any(evidence["section"].casefold() in {"projects", "professional experience"} for evidence in row["resume_evidence"])
    ]
    resume_suggestions.extend(
        {
            "skill_id": row["skill_id"],
            "suggestion": (
                f"For your existing {row['skill']} evidence in Projects or Professional Experience, "
                "highlight your specific technical contribution and measurable outcome."
            ),
        }
        for row in evidence_rows[: max(0, MAX_ITEMS - len(resume_suggestions))]
    )

    buckets = _distribute_gaps(gaps)
    days_30 = _partition_day_ranges(1, 30, len(buckets))
    days_60 = _partition_day_ranges(31, 60, len(buckets))

    roadmap_30_days = []
    roadmap_60_days = []
    for index, bucket in enumerate(buckets):
        skill_ids = [row["skill_id"] for row in bucket]
        primary = bucket[0]
        guide = _guidance_for_gap(primary, role_phrase, project_skills_by_id)
        if len(bucket) == 1 and not (len(gaps) == 1 and index == 1):
            activity_30 = guide["phase_30"]
            activity_60 = guide["phase_60"]
        elif len(gaps) == 1 and index == 1:
            if primary.get("skill_type") == "soft":
                activity_30 = (
                    f"Practice {primary['skill']} using a structured review or documentation checklist on a real module. "
                    "Outcome: Saved review/documentation artifact."
                )
            else:
                activity_30 = (
                    f"Build a small standalone exercise applying {primary['skill']}{role_phrase} "
                    "and add tests covering core edge cases. Outcome: Verifiable practice artifact."
                )
            activity_60 = guide["phase_60"]
        else:
            combined_names = ", ".join(row["skill"] for row in bucket)
            all_soft = all(row.get("skill_type") == "soft" for row in bucket)
            if all_soft:
                activity_30 = (
                    f"Topics: {combined_names}. Task: Document design choices and write boundary/review checklists for one project module. "
                    "Outcome: Written architecture summary and QA checklist."
                )
                activity_60 = (
                    f"Build on Days 1-30: Conduct an end-to-end project walkthrough presentation and pre-merge validation review covering {combined_names}. "
                    "Outcome: Refined demo notes and verified edge-case coverage."
                )
            else:
                activity_30 = (
                    f"Topics: {combined_names}. Task: Build focused practice exercises and unit checks for {combined_names}. "
                    "Outcome: Runnable practice modules with passing tests."
                )
                activity_60 = (
                    f"Build on Days 1-30: Integrate {combined_names} into an end-to-end feature{role_phrase} with edge-case tests and documentation. "
                    "Outcome: Verified integrated deliverable."
                )
        roadmap_30_days.append({"days": days_30[index], "skill_ids": skill_ids, "activity": activity_30})
        roadmap_60_days.append({"days": days_60[index], "skill_ids": skill_ids, "activity": activity_60})

    explanation = (
        f"This text-based assessment compares technical and soft skills detected in your resume against"
        f"{(' ' + target_title) if target_title else ' the target job description'}."
        + (f" Existing project/work strengths ({anchor_skills}) provide a base to close remaining gaps." if anchor_skills else "")
        + " Results do not verify proficiency or predict hiring outcomes."
    )
    return {
        "assessment_explanation": explanation,
        "main_gaps": main_gaps,
        "recommendations": recommendations,
        "resume_suggestions": resume_suggestions,
        "roadmap_30_days": roadmap_30_days,
        "roadmap_60_days": roadmap_60_days,
    }


def _assessment_prompt(structured_assessment):
    """Serialize only the privacy-limited assessment structure for the provider."""
    return json.dumps(structured_assessment, ensure_ascii=False, separators=(",", ":"))


def generate_insights(result, provider=None, job_title=""):
    """Return a JSON-safe AI or deterministic insight bundle, never alter result."""
    structured = build_structured_assessment(result, job_title=job_title)
    if provider is None:
        try:
            provider = create_provider(purpose="insights")
        except ProviderConfigurationError:
            return {
                "status": "fallback",
                "message": "AI insights are unavailable; showing tailored deterministic gap-based guidance.",
                "content": deterministic_fallback(structured),
            }
    try:
        prompt = _assessment_prompt(structured)
        raw_text = provider.generate(prompt, SYSTEM_INSTRUCTION)
        content = validate_insights(raw_text, structured)
    except Exception:
        # Provider exceptions are deliberately not logged: request errors may contain
        # request details. The assessment itself remains available in all cases.
        return {
            "status": "fallback",
            "message": "AI provider was temporarily unavailable; showing tailored deterministic gap-based guidance.",
            "content": deterministic_fallback(structured),
        }
    return {
        "status": "generated",
        "message": "Generated from structured technical and soft skill results using Google Gemini.",
        "content": content,
    }

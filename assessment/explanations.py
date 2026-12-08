"""Build concise, deterministic explanations from assessment results."""


def explain_assessment(result):
    """Return concise plain-language statements without making competence claims."""
    coverage = result.coverage
    if coverage.status == "unavailable":
        explanations = [
            "Required technical skill coverage is unavailable. " + coverage.unavailable_reason
        ]
    else:
        explanations = [
            (
                "Required technical skill coverage is "
                f"{coverage.matched_count} of {coverage.required_count} distinct skills "
                f"({coverage.percentage:.1f}%)."
            )
        ]

    soft = getattr(result, "soft", None)
    if soft is not None:
        if soft.coverage.status == "calculated":
            explanations.append(
                "Required soft skill coverage is "
                f"{soft.coverage.matched_count} of {soft.coverage.required_count} distinct skills "
                f"({soft.coverage.percentage:.1f}%)."
            )
        elif soft.preferred.matched or soft.preferred.missing or soft.additional:
            explanations.append(
                "No required soft skills were specified in the job description; "
                "soft skill alignment is reported separately without a required-skill percentage."
            )

    if result.required.matched:
        explanations.append("Matched required technical skills: " + _names(result.required.matched) + ".")
    if result.required.missing:
        explanations.append("Missing required technical skills: " + _names(result.required.missing) + ".")
    if soft is not None and soft.required.matched:
        explanations.append("Matched required soft skills: " + _names(soft.required.matched) + ".")
    if soft is not None and soft.required.missing:
        explanations.append("Missing required soft skills: " + _names(soft.required.missing) + ".")

    explanations.append(
        "These results describe detected text overlap and resume context; "
        "they do not verify proficiency and do not predict hiring outcomes."
    )
    return tuple(explanations)


def _names(comparisons):
    return ", ".join(item.canonical_name for item in comparisons)

from typing import Any


_PATTERN_PHASES = {
    "foundational-knowledge": "concept",
    "conceptual-connections": "connection",
    "knowledge-integration": "integration",
    "knowledge-transfer": "transfer",
}
_ACTIVITIES = {
    "concept": (
        "Revisit one concept-check idea. Explain it in your own words, make "
        "a simple example, and then use it as you work through the new challenge."
    ),
    "connection": (
        "Choose two ideas and complete this sentence: “When ___ changes, ___ "
        "because ___.” Use the relationship to guide the new challenge."
    ),
    "integration": (
        "Before calculating or deciding, list the concepts the problem needs, "
        "state what each contributes, and write the steps in order."
    ),
    "transfer": (
        "Compare the new situation with a familiar one. Name the relationship "
        "they share, then explain which details play the same roles."
    ),
}
_TITLES = {
    "concept": "Strengthen one prerequisite idea",
    "connection": "Practise explaining a connection",
    "integration": "Plan how the ideas work together",
    "transfer": "Look for the shared idea in a new context",
}


def _recorded_pattern(
    observations: dict[str, Any],
) -> dict[str, Any] | None:
    patterns = observations.get("patterns", [])
    if not patterns:
        return None
    priority = (
        "foundational-knowledge",
        "conceptual-connections",
        "knowledge-integration",
        "knowledge-transfer",
        "consistent-understanding",
    )
    patterns_by_id = {pattern.get("id"): pattern for pattern in patterns}
    return next(
        (patterns_by_id[pattern_id] for pattern_id in priority if pattern_id in patterns_by_id),
        patterns[0],
    )


def _weakest_evidenced_phase(
    phase_scores: dict[str, Any],
    minimum_answered: int,
) -> str | None:
    phase_order = ("concept", "connection", "integration", "transfer")
    candidates = [
        phase_id
        for phase_id in phase_order
        if phase_scores.get(phase_id, {}).get("answered", 0) >= minimum_answered
    ]
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda phase_id: (
            phase_scores[phase_id]["correct"]
            / phase_scores[phase_id]["answered"],
            phase_order.index(phase_id),
        ),
    )


def build_recommendation(
    observations: dict[str, Any],
) -> dict[str, str]:
    phase_scores = observations.get("phase_scores", {})
    pattern = _recorded_pattern(observations)
    pattern_id = pattern.get("id") if pattern else None
    phase_id = _PATTERN_PHASES.get(pattern_id, "") if isinstance(pattern_id, str) else ""

    if pattern_id == "consistent-understanding":
        return {
            "title": "Stretch your thinking in another context",
            "activity": (
                "As you try the new challenge, explain which relationship stays "
                "the same even though the setting has changed."
            ),
            "evidence": pattern.get("evidence", "") if pattern else "",
        }

    if not phase_id:
        if (
            observations.get("evidence_notice")
            or not observations.get("minimum_evidence_met", False)
        ):
            incomplete = [
                candidate
                for candidate in ("concept", "connection", "integration", "transfer")
                if phase_scores.get(candidate, {}).get("answered", 0)
                < phase_scores.get(candidate, {}).get("available", 0)
            ]
            phase_id = incomplete[0] if incomplete else "concept"
            score = phase_scores.get(phase_id, {})
            phase_title = {
                "concept": "concept understanding",
                "connection": "connection recognition",
                "integration": "knowledge integration",
                "transfer": "independent transfer",
            }[phase_id]
            evidence = (
                f"{score.get('answered', 0)} of {score.get('available', 0)} "
                f"{phase_title} tasks have recorded responses. There is not "
                "enough evidence yet to identify a specific reasoning pattern."
            )
            return {
                "title": "Add one more piece of evidence",
                "activity": (
                    "Try the different, comparable problem and explain your "
                    "approach. It adds another example; it does not replace the "
                    "four-phase assessment."
                ),
                "evidence": evidence,
            }
        phase_id = _weakest_evidenced_phase(phase_scores, minimum_answered=2) or "concept"
        score = phase_scores.get(phase_id, {})
        evidence = (
            f"{score.get('correct', 0)} of {score.get('answered', 0)} answered "
            f"{phase_id} tasks met their criteria."
        )
    else:
        evidence = pattern.get("evidence", "") if pattern else ""

    return {
        "title": _TITLES[phase_id],
        "activity": _ACTIVITIES[phase_id],
        "evidence": evidence,
    }

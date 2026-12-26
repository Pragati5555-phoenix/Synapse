from typing import Any


PHASE_TASK_COUNTS = {
    "concept": 3,
    "connection": 3,
    "integration": 2,
    "transfer": 2,
}
MINIMUM_EVIDENCE = {
    "concept": 2,
    "connection": 2,
    "integration": 2,
    "transfer": 2,
}


def _phase_score(tasks: list[dict[str, Any]], available: int) -> dict[str, Any]:
    answered_tasks = [task for task in tasks if task.get("correctness") is not None]
    correct = sum(task["correctness"] is True for task in answered_tasks)
    answered = len(answered_tasks)
    return {
        "correct": correct,
        "answered": answered,
        "available": available,
        "percentage": round(correct * 100 / answered) if answered else None,
        "complete": answered == available,
    }


def classify_performance(
    phase_responses: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Apply conservative, independent rules to task-level evidence."""
    scores = {
        phase_id: _phase_score(
            phase_responses.get(phase_id, []),
            PHASE_TASK_COUNTS[phase_id],
        )
        for phase_id in PHASE_TASK_COUNTS
    }
    concepts = scores["concept"]
    connections = scores["connection"]
    integration = scores["integration"]
    transfer = scores["transfer"]

    concepts_strong = concepts["answered"] >= MINIMUM_EVIDENCE["concept"] and concepts["correct"] >= 2
    connections_strong = (
        connections["answered"] >= MINIMUM_EVIDENCE["connection"]
        and connections["correct"] >= 2
    )
    patterns: list[dict[str, str]] = []

    if concepts["complete"] and concepts["correct"] <= 1:
        patterns.append(
            {
                "id": "foundational-knowledge",
                "title": "Possible foundational knowledge gap",
                "interpretation": "Several individual concept checks were not yet met. Reviewing the underlying ideas may help clarify what to practice next.",
                "evidence": f"{concepts['correct']} of {concepts['available']} concept checks met their key-idea criteria.",
            }
        )

    if (
        concepts_strong
        and connections["complete"]
        and connections["correct"] <= 1
    ):
        patterns.append(
            {
                "id": "conceptual-connections",
                "title": "Possible difficulty recognizing conceptual connections",
                "interpretation": "Individual concept checks were mostly met, while several relationship tasks were not. It may help to practice explaining how one idea affects another.",
                "evidence": f"{concepts['correct']} concept checks and {connections['correct']} connection checks met their criteria.",
            }
        )

    if (
        concepts_strong
        and connections_strong
        and integration["complete"]
        and integration["correct"] == 0
    ):
        patterns.append(
            {
                "id": "knowledge-integration",
                "title": "Possible knowledge-integration difficulty",
                "interpretation": "Concept and relationship checks were mostly met, while the integrated problems were not. More guided practice combining the ideas may be useful.",
                "evidence": f"{concepts['correct']} concept checks, {connections['correct']} connection checks, and {integration['correct']} integration tasks met their criteria.",
            }
        )

    if (
        integration["complete"]
        and integration["correct"] == integration["available"]
        and transfer["complete"]
        and transfer["correct"] == 0
    ):
        patterns.append(
            {
                "id": "knowledge-transfer",
                "title": "Possible knowledge-transfer difficulty",
                "interpretation": "The familiar integration tasks were met, while the new-context transfer tasks were not. Practicing how to recognize a shared relationship across contexts may be useful.",
                "evidence": f"{integration['correct']} of {integration['available']} familiar integration tasks and {transfer['correct']} of {transfer['available']} transfer tasks met their criteria.",
            }
        )

    all_phases_complete = all(score["complete"] for score in scores.values())
    if (
        all_phases_complete
        and concepts["correct"] >= 2
        and connections["correct"] >= 2
        and integration["correct"] == integration["available"]
        and transfer["correct"] == transfer["available"]
    ):
        patterns.append(
            {
                "id": "consistent-understanding",
                "title": "Evidence of understanding across the assessed tasks",
                "interpretation": "Responses met the key-idea criteria across the concept, connection, integration, and transfer tasks in this assessment.",
                "evidence": "All tasks were answered; concept and connection checks met at least two of three criteria, and both integration and transfer tasks met their criteria.",
            }
        )

    enough_evidence = all(
        scores[phase_id]["answered"] >= MINIMUM_EVIDENCE[phase_id]
        for phase_id in PHASE_TASK_COUNTS
    )
    return {
        "phase_scores": scores,
        "patterns": patterns,
        "evidence_notice": (
            None if all_phases_complete else "Not enough evidence yet."
        ),
        "minimum_evidence_met": enough_evidence,
        "scoring_note": (
            "Each task counts once as met or not yet met. Strong concept or "
            "connection evidence means at least two of three tasks met their "
            "criteria. A weak phase pattern requires at least two tasks not met; "
            "all three concept or connection tasks, or both integration or "
            "transfer tasks, must be answered to assess a weak pattern. Transfer "
            "also requires both familiar integration tasks met. These rules are "
            "checked independently and are provisional observations, not diagnoses."
        ),
    }

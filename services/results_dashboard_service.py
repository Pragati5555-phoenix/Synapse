from typing import Any


_PHASE_DETAILS = {
    "concept": {
        "title": "Concept Understanding",
        "explanation": (
            "Checked how you understand each prerequisite idea on its own."
        ),
    },
    "connection": {
        "title": "Connection Recognition",
        "explanation": (
            "Checked whether you can identify and explain relationships "
            "between the ideas."
        ),
    },
    "integration": {
        "title": "Knowledge Integration",
        "explanation": (
            "Checked how you combine relevant ideas to solve a problem."
        ),
    },
    "transfer": {
        "title": "Independent Transfer",
        "explanation": (
            "Checked whether you can apply the same underlying ideas in a "
            "different context."
        ),
    },
}
_PHASE_ORDER = ("concept", "connection", "integration", "transfer")
_PATTERN_PRIORITY = (
    "foundational-knowledge",
    "conceptual-connections",
    "knowledge-integration",
    "knowledge-transfer",
    "consistent-understanding",
)
_PATTERN_SUMMARIES = {
    "foundational-knowledge": (
        "Several individual concept checks need another look. Reviewing "
        "those underlying ideas may help clarify what to practise next."
    ),
    "conceptual-connections": (
        "You demonstrated understanding of individual concepts, while "
        "recognizing their relationships was more challenging."
    ),
    "knowledge-integration": (
        "You demonstrated understanding of the individual concepts, but "
        "combining them in a problem was more challenging."
    ),
    "knowledge-transfer": (
        "You met the familiar integration tasks; applying those ideas in "
        "a different context was more challenging."
    ),
    "consistent-understanding": (
        "You met key criteria across the concept, connection, integration, "
        "and transfer tasks in this assessment."
    ),
}
_MINIMUM_PHASE_EVIDENCE = 2


def _personalized_summary(observations: dict[str, Any]) -> dict[str, Any]:
    patterns = observations.get("patterns", [])
    patterns_by_id = {pattern.get("id"): pattern for pattern in patterns}
    for pattern_id in _PATTERN_PRIORITY:
        pattern = patterns_by_id.get(pattern_id)
        if pattern is not None:
            return {
                "message": _PATTERN_SUMMARIES[pattern_id],
                "evidence": pattern.get("evidence", ""),
                "supported": True,
            }

    if not observations.get("minimum_evidence_met", False):
        message = (
            "Not enough evidence yet. The responses recorded so far do not "
            "support a clear summary of where reasoning felt easiest or hardest."
        )
    elif observations.get("evidence_notice"):
        message = (
            "Your responses give us a starting picture. More completed tasks "
            "are needed before we can describe a full pattern."
        )
    else:
        message = (
            "No single provisional pattern stood out across the completed tasks. "
            "That is a neutral observation, not proof that every step felt easy."
        )
    return {"message": message, "evidence": "", "supported": False}


def _phase_cards(observations: dict[str, Any]) -> list[dict[str, Any]]:
    phase_scores = observations.get("phase_scores", {})
    cards: list[dict[str, Any]] = []
    for phase_id in _PHASE_ORDER:
        detail = _PHASE_DETAILS[phase_id]
        score = phase_scores.get(phase_id, {})
        answered = score.get("answered", 0)
        available = score.get("available", 0)
        correct = score.get("correct", 0)
        if answered < _MINIMUM_PHASE_EVIDENCE:
            status = "Not enough evidence yet"
            status_class = "insufficient"
        elif correct >= _MINIMUM_PHASE_EVIDENCE:
            status = "Strong evidence across answered tasks"
            status_class = "strong"
        elif correct:
            status = "Mixed evidence"
            status_class = "mixed"
        else:
            status = "May need more practice"
            status_class = "limited"
        cards.append(
            {
                "id": phase_id,
                "title": detail["title"],
                "explanation": detail["explanation"],
                "completed": f"{answered} of {available} tasks",
                "correct": f"{correct} of {answered} answered",
                "status": status,
                "status_class": status_class,
            }
        )
    return cards


def build_results_dashboard(observations: dict[str, Any]) -> dict[str, Any]:
    patterns = observations.get("patterns", [])
    evidence_notice = observations.get("evidence_notice")
    difficulty: dict[str, Any]
    if patterns:
        difficulty = {
            "patterns": patterns,
            "message": "",
            "status": "observed",
        }
    elif evidence_notice:
        difficulty = {
            "patterns": [],
            "message": (
                "More answered tasks are needed before a reasoning pattern can "
                "be described. A missing response is not counted as incorrect."
            ),
            "status": "insufficient",
        }
    else:
        difficulty = {
            "patterns": [],
            "message": (
                "No single provisional difficulty pattern stood out in this "
                "attempt. Review the task-level evidence below."
            ),
            "status": "neutral",
        }

    return {
        "summary": _personalized_summary(observations),
        "phase_cards": _phase_cards(observations),
        "difficulty": difficulty,
    }

from typing import Any

from services.assessment_service import build_answer_review


_PHASE_TITLES = {
    "concept": "Concept check",
    "connection": "Connection check",
    "integration": "Integration challenge",
    "transfer": "Transfer challenge",
}
_STATE_LABELS = {
    "strong": "Strong evidence",
    "mixed": "Mixed evidence",
    "limited": "Needs further assessment",
    "insufficient": "Needs further assessment",
    "unassessed": "Not assessed",
}


def _evidence_state(evidence: list[dict[str, Any]], minimum: int) -> str:
    if not evidence:
        return "unassessed"
    met = [item["met"] for item in evidence if item["met"] is not None]
    if len(met) < minimum:
        return "insufficient"
    if all(met):
        return "strong"
    if any(met):
        return "mixed"
    return "limited"


def _evidence_summary(
    evidence: list[dict[str, Any]],
    phase_label: str,
) -> str:
    if not evidence:
        return f"No {phase_label.lower()} tasks were defined for this item."
    answered = [item for item in evidence if item["met"] is not None]
    if not answered:
        return f"No responses were recorded for these {phase_label.lower()} tasks."
    met = sum(item["met"] is True for item in answered)
    summary = (
        f"{met} of {len(answered)} answered {phase_label.lower()} tasks "
        "met their mapped criteria."
    )
    unanswered = len(evidence) - len(answered)
    if unanswered:
        summary += f" {unanswered} task(s) were not answered."
    return summary


def _task_evidence(
    task: dict[str, Any],
    phase_id: str,
    reviewed_by_id: dict[str, dict[str, Any]],
    criterion_id: str | None = None,
) -> dict[str, Any]:
    reviewed = reviewed_by_id.get(task["id"], {})
    correctness = reviewed.get("correctness")
    if criterion_id is not None:
        correctness = reviewed.get("criteria", {}).get(criterion_id)

    displayed = reviewed.get("response_display", [])
    response_lines = [
        f"{label}: {value}"
        for label, value in displayed
        if value and value != "Not answered"
    ]
    if not response_lines:
        response_lines = ["No response recorded."]

    if correctness is True:
        outcome = "Mapped criteria met"
    elif correctness is False:
        outcome = "Mapped criteria not met"
    else:
        outcome = "Not answered"

    return {
        "question_id": task["id"],
        "phase_label": _PHASE_TITLES.get(phase_id, phase_id.title()),
        "prompt": task["prompt"],
        "response_lines": response_lines,
        "outcome": outcome,
        "met": correctness,
    }


def build_knowledge_map(
    content: dict[str, Any],
    responses: dict[str, Any],
) -> dict[str, Any]:
    concepts = content.get("concepts", [])
    if not concepts:
        return {
            "available": False,
            "illustrative": False,
            "title": "Knowledge Connection Map",
            "message": "This assessment attempt does not include structured concept-map data.",
            "nodes": [],
            "edges": [],
        }

    reviewed_by_id = {
        task["question_id"]: task
        for phase in build_answer_review(content, responses)
        for task in phase["tasks"]
    }
    task_by_id = {
        task["id"]: (phase["id"], task)
        for phase in content["phases"]
        for task in phase["tasks"]
    }
    response_by_id = {
        task["question_id"]: task
        for phase_tasks in responses.get("phases", {}).values()
        for task in phase_tasks
    }

    def evidence_for_task(
        task_id: str,
        criterion_id: str | None = None,
    ) -> dict[str, Any] | None:
        task_entry = task_by_id.get(task_id)
        if task_entry is None:
            return None
        phase_id, task = task_entry
        evidence = _task_evidence(
            task,
            phase_id,
            reviewed_by_id,
            criterion_id,
        )
        if task_id not in response_by_id:
            evidence["met"] = None
            evidence["outcome"] = "Not answered"
        return evidence

    concept_ids = {concept["id"] for concept in concepts}
    concept_labels_by_id = {
        concept["id"]: concept["name"] for concept in concepts
    }
    nodes: list[dict[str, Any]] = []
    for concept in concepts:
        task_evidence = [
            evidence
            for phase in content["phases"]
            if phase["id"] == "concept"
            for task in phase["tasks"]
            if concept["id"] in task.get("required_concepts", [])
            if (evidence := evidence_for_task(task["id"])) is not None
        ]
        state = _evidence_state(task_evidence, minimum=2)
        nodes.append(
            {
                "id": f"concept-{concept['id']}",
                "kind": "concept",
                "label": concept["name"],
                "description": concept["description"],
                "state": state,
                "state_label": _STATE_LABELS[state],
                "evidence_summary": _evidence_summary(
                    task_evidence,
                    _PHASE_TITLES["concept"],
                ),
                "evidence": task_evidence,
            }
        )

    relationships = content.get("relationships", [])
    edges: list[dict[str, Any]] = []
    for relationship in relationships:
        task_evidence: list[dict[str, Any]] = []
        for task_id in relationship.get("assessment_task_ids", []):
            task_entry = task_by_id.get(task_id)
            if task_entry is None:
                continue
            _, task = task_entry
            criterion_id = task.get("relationship_evidence", {}).get(
                relationship["id"]
            )
            evidence = evidence_for_task(task_id, criterion_id)
            if evidence is not None:
                task_evidence.append(evidence)

        state = _evidence_state(task_evidence, minimum=2)
        concept_pair = relationship.get("concept_ids", [])
        if (
            len(concept_pair) < 2
            or any(concept_id not in concept_ids for concept_id in concept_pair)
        ):
            continue
        edges.append(
            {
                "id": f"relationship-{relationship['id']}",
                "kind": "relationship",
                "source": f"concept-{concept_pair[0]}",
                "target": f"concept-{concept_pair[1]}",
                "label": _STATE_LABELS[state],
                "relationship_label": relationship.get("label", relationship["id"]),
                "source_label": next(
                    concept["name"]
                    for concept in concepts
                    if concept["id"] == concept_pair[0]
                ),
                "target_label": next(
                    concept["name"]
                    for concept in concepts
                    if concept["id"] == concept_pair[1]
                ),
                "description": relationship["description"],
                "state": state,
                "state_label": _STATE_LABELS[state],
                "evidence_summary": _evidence_summary(
                    task_evidence,
                    _PHASE_TITLES["connection"],
                ),
                "evidence": task_evidence,
            }
        )

    for phase_id, label in (
        ("integration", "Combined application"),
        ("transfer", "Unfamiliar transfer"),
    ):
        phase = next(
            (item for item in content["phases"] if item["id"] == phase_id),
            None,
        )
        if phase is None:
            continue
        task_evidence = [
            evidence
            for task in phase["tasks"]
            if (evidence := evidence_for_task(task["id"])) is not None
        ]
        involved_concepts = list(
            dict.fromkeys(
                concept_id
                for task in phase["tasks"]
                for concept_id in task.get("required_concepts", [])
            )
        )
        state = _evidence_state(task_evidence, minimum=2)
        node_id = f"challenge-{phase_id}"
        nodes.append(
            {
                "id": node_id,
                "kind": phase_id,
                "label": label,
                "description": (
                    "Concepts required by the curated "
                    f"{_PHASE_TITLES[phase_id].lower()} tasks."
                ),
                "concept_ids": involved_concepts,
                "concept_labels": [
                    concept["name"]
                    for concept in concepts
                    if concept["id"] in involved_concepts
                ],
                "state": state,
                "state_label": _STATE_LABELS[state],
                "evidence_summary": _evidence_summary(
                    task_evidence,
                    _PHASE_TITLES[phase_id],
                ),
                "evidence": task_evidence,
            }
        )
        for concept_id in involved_concepts:
            if concept_id in concept_ids:
                edges.append(
                    {
                        "id": f"task-link-{phase_id}-{concept_id}",
                        "kind": "task-link",
                        "source": f"concept-{concept_id}",
                        "target": node_id,
                        "source_label": concept_labels_by_id[concept_id],
                        "target_label": label,
                        "label": "in integration" if phase_id == "integration" else "in transfer",
                        "state": "unassessed",
                    }
                )

    return {
        "available": True,
        "illustrative": False,
        "title": content.get("title", "Knowledge Connection Map"),
        "message": (
            "Evidence is shown only for the concepts, relationships, and tasks "
            "explicitly defined in this assessment."
        ),
        "nodes": nodes,
        "edges": edges,
    }


def illustrative_knowledge_map() -> dict[str, Any]:
    def concept(node_id: str, label: str, state: str) -> dict[str, Any]:
        return {
            "id": node_id,
            "kind": "concept",
            "label": label,
            "description": "Illustrative example concept; not a real student result.",
            "state": state,
            "state_label": _STATE_LABELS[state],
            "evidence_summary": "Illustrative sample only. No student response is represented.",
            "evidence": [],
        }

    nodes: list[dict[str, Any]] = [
        concept("concept-a", "Concept A", "strong"),
        concept("concept-b", "Concept B", "strong"),
        concept("concept-c", "Concept C", "mixed"),
        {
            "id": "challenge-integration",
            "kind": "integration",
            "label": "Combined application",
            "description": "Illustrative combination of Concept A, Concept B, and Concept C.",
            "concept_ids": ["concept-a", "concept-b", "concept-c"],
            "concept_labels": ["Concept A", "Concept B", "Concept C"],
            "state": "limited",
            "state_label": _STATE_LABELS["limited"],
            "evidence_summary": "Illustrative sample only. No student response is represented.",
            "evidence": [],
        },
        {
            "id": "challenge-transfer",
            "kind": "transfer",
            "label": "New context",
            "description": "Illustrative transfer task; not a real student result.",
            "concept_ids": ["concept-a", "concept-b"],
            "concept_labels": ["Concept A", "Concept B"],
            "state": "unassessed",
            "state_label": _STATE_LABELS["unassessed"],
            "evidence_summary": "Illustrative sample only. No student response is represented.",
            "evidence": [],
        },
    ]
    edges: list[dict[str, Any]] = [
        {
            "id": "relationship-sample-strong",
            "kind": "relationship",
            "source": "concept-a",
            "target": "concept-c",
            "label": "Strong evidence",
            "relationship_label": "Illustrative relationship",
            "source_label": "Concept A",
            "target_label": "Concept C",
            "description": "Example of a clearly supported connection.",
            "state": "strong",
            "state_label": "Strong evidence",
            "evidence_summary": "Illustrative sample only. Not based on student responses.",
            "evidence": [],
        },
        {
            "id": "relationship-sample-mixed",
            "kind": "relationship",
            "source": "concept-b",
            "target": "concept-c",
            "label": "Mixed evidence",
            "relationship_label": "Illustrative relationship",
            "source_label": "Concept B",
            "target_label": "Concept C",
            "description": "Example of evidence that would invite another look.",
            "state": "mixed",
            "state_label": "Mixed evidence",
            "evidence_summary": "Illustrative sample only. Not based on student responses.",
            "evidence": [],
        },
    ]
    for phase_id, concept_ids in (
        ("integration", ["concept-a", "concept-b", "concept-c"]),
        ("transfer", ["concept-a", "concept-b"]),
    ):
        for concept_id in concept_ids:
            edges.append(
                {
                    "id": f"task-link-{phase_id}-{concept_id}",
                    "kind": "task-link",
                    "source": concept_id,
                    "target": f"challenge-{phase_id}",
                    "source_label": next(
                        node["label"]
                        for node in nodes
                        if node["id"] == concept_id
                    ),
                    "target_label": (
                        "Combined application"
                        if phase_id == "integration"
                        else "New context"
                    ),
                    "label": "in integration" if phase_id == "integration" else "in transfer",
                    "state": "unassessed",
                }
            )
    return {
        "available": True,
        "illustrative": True,
        "title": "Illustrative sample map",
        "message": (
            "Illustrative sample data only. This is not a student's assessment "
            "or diagnosis."
        ),
        "nodes": nodes,
        "edges": edges,
    }

import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

from werkzeug.datastructures import MultiDict

from services.assessment_service import evaluate_curated_task


INTERVENTION_DATA_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "interventions.json"
)
_PATTERN_CATEGORIES = {
    "foundational-knowledge": "foundation-repair",
    "conceptual-connections": "connection-building",
    "knowledge-integration": "integration-practice",
    "knowledge-transfer": "transfer-practice",
}
_CATEGORY_PHASES = {
    "foundation-repair": "concept",
    "connection-building": "connection",
    "integration-practice": "integration",
    "transfer-practice": "transfer",
}
_PATTERN_PRIORITY = (
    "foundational-knowledge",
    "conceptual-connections",
    "knowledge-integration",
    "knowledge-transfer",
)


def load_intervention_definitions() -> list[dict[str, Any]]:
    with INTERVENTION_DATA_PATH.open(encoding="utf-8") as data_file:
        definitions = json.load(data_file)
    if not isinstance(definitions, list) or not definitions:
        raise ValueError("Intervention content must be a non-empty list.")
    return cast(list[dict[str, Any]], definitions)


def intervention_category_for_observations(
    observations: dict[str, Any],
) -> str | None:
    pattern_ids = {
        pattern.get("id") for pattern in observations.get("patterns", [])
    }
    return next(
        (
            _PATTERN_CATEGORIES[pattern_id]
            for pattern_id in _PATTERN_PRIORITY
            if pattern_id in pattern_ids
        ),
        None,
    )


def get_intervention(
    assessment_slug: str,
    category: str,
) -> dict[str, Any] | None:
    module = next(
        (
            definition
            for definition in load_intervention_definitions()
            if definition["assessment_slug"] == assessment_slug
        ),
        None,
    )
    if module is None:
        return None
    content = module.get("categories", {}).get(category)
    if content is None:
        return None
    return {
        **content,
        "assessment_slug": assessment_slug,
        "category": category,
    }


def public_intervention(intervention: dict[str, Any]) -> dict[str, Any]:
    def public_task(task: dict[str, Any]) -> dict[str, Any]:
        return {
            key: value
            for key, value in task.items()
            if key
            not in {
                "correct_answer",
                "explanation",
                "required_concepts",
                "scoring_criteria",
            }
        }

    safe_intervention = {
        key: value
        for key, value in intervention.items()
        if key not in {"activities", "reassessment"}
    }
    safe_intervention["activities"] = [
        {
            **{
                key: value
                for key, value in activity.items()
                if key != "task"
            },
            "task": public_task(activity["task"]),
        }
        for activity in intervention["activities"]
    ]
    safe_intervention["reassessment"] = {
        **{
            key: value
            for key, value in intervention["reassessment"].items()
            if key != "task"
        },
        "task": public_task(intervention["reassessment"]["task"]),
    }
    return safe_intervention


def _activity_by_id(
    intervention: dict[str, Any],
    activity_id: str,
) -> dict[str, Any] | None:
    return next(
        (
            activity
            for activity in intervention["activities"]
            if activity["id"] == activity_id
        ),
        None,
    )


def _serialize_draft(
    form: MultiDict[str, str],
    task_id: str,
) -> dict[str, str | list[str]]:
    field_prefix = f"response__{task_id}__"
    draft: dict[str, str | list[str]] = {}
    for key in form.keys():
        if key.startswith(field_prefix):
            values = form.getlist(key)
            draft[key] = values if len(values) > 1 else values[0]
    return draft


def _restore_draft(draft: dict[str, Any]) -> MultiDict[str, str]:
    pairs: list[tuple[str, str]] = []
    for key, value in draft.items():
        if isinstance(value, list):
            pairs.extend(
                (key, item)
                for item in cast(list[object], value)
                if isinstance(item, str)
            )
        elif isinstance(value, str):
            pairs.append((key, value))
    return MultiDict(pairs)


def _ensure_intervention_open(responses: dict[str, Any]) -> None:
    if responses.get("reassessment") is not None:
        raise ValueError("This intervention session is complete.")


def reveal_intervention_hint(
    responses: dict[str, Any],
    intervention: dict[str, Any],
    activity_id: str,
    form: MultiDict[str, str],
) -> dict[str, Any]:
    _ensure_intervention_open(responses)
    activity = _activity_by_id(intervention, activity_id)
    if activity is None:
        raise ValueError("That practice activity is not available.")
    updated = deepcopy(responses)
    activity_states = updated.setdefault("activity_states", {})
    state = activity_states.setdefault(activity_id, {"attempts": []})
    state["hint_used"] = True
    state["draft"] = _serialize_draft(form, activity["task"]["id"])
    state.setdefault("hint_events", []).append(
        datetime.now(timezone.utc).isoformat()
    )
    return updated


def submit_intervention_activity(
    responses: dict[str, Any],
    intervention: dict[str, Any],
    activity_id: str,
    form: MultiDict[str, str],
) -> dict[str, Any]:
    _ensure_intervention_open(responses)
    activity = _activity_by_id(intervention, activity_id)
    if activity is None:
        raise ValueError("That practice activity is not available.")
    updated = deepcopy(responses)
    activity_states = updated.setdefault("activity_states", {})
    state = activity_states.setdefault(activity_id, {"attempts": []})
    result = evaluate_curated_task(activity["task"], form)
    result["hint_used"] = state.get("hint_used", False)
    result["support_level"] = (
        "assisted" if result["hint_used"] else "independent"
    )
    state.setdefault("attempts", []).append(result)
    state["draft"] = _serialize_draft(form, activity["task"]["id"])
    return updated


def intervention_activities_complete(
    responses: dict[str, Any],
    intervention: dict[str, Any],
) -> bool:
    activity_states = responses.get("activity_states", {})
    if not intervention["activities"]:
        return False
    for activity in intervention["activities"]:
        attempts = activity_states.get(activity["id"], {}).get("attempts", [])
        if not attempts or not attempts[-1].get("answered", False):
            return False
    if (
        (
            intervention.get("category") == "transfer-practice"
            or "new_context" in intervention
        )
        and not responses.get("reflection", {}).get("text", "").strip()
    ):
        return False
    return True


def submit_intervention_reassessment(
    responses: dict[str, Any],
    intervention: dict[str, Any],
    form: MultiDict[str, str],
) -> dict[str, Any]:
    if not intervention_activities_complete(responses, intervention):
        raise ValueError("Complete each intervention activity before reassessing.")
    if responses.get("reassessment") is not None:
        raise ValueError("This independent reassessment has already been recorded.")
    updated = deepcopy(responses)
    task = intervention["reassessment"]["task"]
    result = evaluate_curated_task(task, form)
    result["hint_used"] = False
    result["support_level"] = "independent"
    if not result["answered"]:
        updated.setdefault("reassessment_attempts", []).append(result)
        updated["reassessment_draft"] = _serialize_draft(form, task["id"])
        return updated
    updated["reassessment"] = result
    return updated


def save_intervention_reflection(
    responses: dict[str, Any],
    form: MultiDict[str, str],
) -> dict[str, Any]:
    _ensure_intervention_open(responses)
    reflection = form.get("reflection", "").strip()
    if not reflection:
        raise ValueError("Write a brief reflection comparing the two situations.")
    if len(reflection) > 1000:
        raise ValueError("Keep your reflection to 1,000 characters or fewer.")
    updated = deepcopy(responses)
    updated["reflection"] = {
        "text": reflection,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }
    return updated


def _support_label(attempt: dict[str, Any]) -> str:
    if attempt["correctness"] is True:
        return (
            "Assisted completion"
            if attempt.get("hint_used")
            else "Independent completion"
        )
    return (
        "Assisted attempt"
        if attempt.get("hint_used")
        else "Independent attempt"
    )


def build_intervention_page_data(
    intervention: dict[str, Any],
    assessment_content: dict[str, Any],
    intervention_responses: dict[str, Any],
    source_observations: dict[str, Any],
    source_responses: dict[str, Any],
) -> dict[str, Any]:
    safe_intervention = public_intervention(intervention)
    activity_states = intervention_responses.get("activity_states", {})
    activity_views: list[dict[str, Any]] = []
    for activity in safe_intervention["activities"]:
        activity_id = activity["id"]
        state = activity_states.get(activity_id, {})
        attempts = state.get("attempts", [])
        latest_attempt = attempts[-1] if attempts else None
        if latest_attempt is None:
            status = "Not attempted"
            support_label = ""
            safe_latest_attempt = None
        else:
            support_label = _support_label(latest_attempt)
            if latest_attempt["correctness"] is True:
                status = "Key criteria met"
            elif latest_attempt["correctness"] is False:
                status = "Some key criteria need another look"
            else:
                status = "Not enough evidence yet"
            safe_latest_attempt = {
                "correctness": latest_attempt["correctness"],
                "answered": latest_attempt["answered"],
                "hint_used": latest_attempt.get("hint_used", False),
                "support_level": latest_attempt.get("support_level", "independent"),
            }
        activity_views.append(
            {
                **activity,
                "submitted": latest_attempt is not None,
                "latest_attempt": safe_latest_attempt,
                "status": status,
                "support_label": support_label,
                "hint_revealed": bool(state.get("hint_used")),
                "hint_count": len(state.get("hint_events", [])),
                "submitted_form": _restore_draft(state.get("draft", {})),
            }
        )

    category = intervention["category"]
    source_patterns = cast(
        list[dict[str, Any]],
        source_observations.get("patterns", []),
    )
    source_pattern: dict[str, Any] = next(
        (
            pattern
            for pattern in source_patterns
            if isinstance(pattern.get("id"), str)
            and _PATTERN_CATEGORIES.get(pattern["id"]) == category
        ),
        cast(dict[str, Any], {}),
    )
    missed_concept_ids = {
        concept_id
        for task_result in source_responses.get("phases", {}).get("concept", [])
        if task_result.get("correctness") is False
        for concept_id in task_result.get("concept_ids", [])
    }
    concept_by_id = {
        concept["id"]: concept
        for concept in assessment_content.get("concepts", [])
    }
    review_concepts = [
        concept_by_id[concept_id]
        for concept_id in concept_by_id
        if concept_id in missed_concept_ids
    ]
    if not review_concepts and category == "foundation-repair":
        review_concepts = list(concept_by_id.values())[:1]

    relationships: list[dict[str, Any]] = []
    for relationship in assessment_content.get("relationships", []):
        endpoints = relationship.get("concept_ids", [])
        if len(endpoints) < 2 or any(item not in concept_by_id for item in endpoints):
            continue
        relationships.append(
            {
                "label": relationship.get("label", ""),
                "description": relationship.get("description", ""),
                "source": concept_by_id[endpoints[0]]["name"],
                "target": concept_by_id[endpoints[1]]["name"],
            }
        )

    reassessment = intervention_responses.get("reassessment")
    incomplete_reassessment_attempts = intervention_responses.get(
        "reassessment_attempts",
        [],
    )
    baseline_phase = _CATEGORY_PHASES[category]
    baseline_score = source_observations.get("phase_scores", {}).get(
        baseline_phase,
        {},
    )
    comparison: dict[str, str] | None = None
    if reassessment is not None:
        if baseline_score:
            baseline_evidence = (
                f"{baseline_phase.title()}: "
                f"{baseline_score.get('correct', 0)} of "
                f"{baseline_score.get('answered', 0)} answered tasks "
                "met their criteria."
            )
        else:
            baseline_evidence = "No stored phase summary was available for comparison."
        if reassessment.get("correctness") is True:
            reassessment_evidence = "The independent reassessment met its key criteria."
        elif reassessment.get("correctness") is False:
            reassessment_evidence = "The independent reassessment did not meet all key criteria."
        else:
            reassessment_evidence = "Not enough evidence yet; the reassessment response was incomplete."
        comparison = {
            "baseline": baseline_evidence,
            "reassessment": reassessment_evidence,
        }

    return {
        "content": safe_intervention,
        "activities": activity_views,
        "review_concepts": review_concepts,
        "relationships": relationships,
        "activities_complete": intervention_activities_complete(
            intervention_responses,
            intervention,
        ),
        "reassessment_result": reassessment,
        "incomplete_reassessment": (
            incomplete_reassessment_attempts[-1]
            if incomplete_reassessment_attempts
            else None
        ),
        "reassessment_draft": _restore_draft(
            intervention_responses.get("reassessment_draft", {})
        ),
        "comparison": comparison,
        "source_pattern": source_pattern,
    }

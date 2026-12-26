import json
from datetime import datetime, timezone
from pathlib import Path
import re
import unicodedata
from typing import Any, cast

from sqlalchemy import select
from werkzeug.datastructures import MultiDict

from extensions import db
from models import Assessment
from services.diagnostic_engine import classify_performance


ASSESSMENT_DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "assessments.json"
FOLLOW_UP_CHALLENGE_DATA_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "follow_up_challenges.json"
)
MAX_RESPONSE_LENGTH = 1000


def load_assessment_definitions() -> list[dict[str, Any]]:
    with ASSESSMENT_DATA_PATH.open(encoding="utf-8") as data_file:
        definitions = json.load(data_file)

    if not isinstance(definitions, list) or not definitions:
        raise ValueError("Assessment data must be a non-empty list.")
    return cast(list[dict[str, Any]], definitions)


def load_follow_up_challenges() -> list[dict[str, Any]]:
    with FOLLOW_UP_CHALLENGE_DATA_PATH.open(encoding="utf-8") as data_file:
        challenges = json.load(data_file)

    if not isinstance(challenges, list) or not challenges:
        raise ValueError("Follow-up challenge data must be a non-empty list.")
    return cast(list[dict[str, Any]], challenges)


def get_follow_up_challenge(assessment_slug: str) -> dict[str, Any] | None:
    return next(
        (
            challenge
            for challenge in load_follow_up_challenges()
            if challenge["assessment_slug"] == assessment_slug
        ),
        None,
    )


def public_follow_up_challenge(challenge: dict[str, Any]) -> dict[str, Any]:
    task = challenge["task"]
    public_task = {
        key: value
        for key, value in task.items()
        if key not in {"correct_answer", "explanation", "scoring_criteria"}
    }
    return {
        "id": challenge["id"],
        "assessment_slug": challenge["assessment_slug"],
        "subject": challenge["subject"],
        "title": challenge["title"],
        "description": challenge["description"],
        "task": public_task,
    }


def seed_assessments() -> None:
    for definition in load_assessment_definitions():
        assessment: Assessment | None = db.session.scalar(
            select(Assessment).where(Assessment.slug == definition["slug"])
        )
        if assessment is None:
            assessment = Assessment()
            assessment.slug = definition["slug"]
            assessment.title = definition["title"]
            assessment.subject = definition["subject"]
            db.session.add(assessment)

        assessment.title = definition["title"]
        assessment.subject = definition["subject"]
        assessment.description = definition["description"]
        assessment.content = definition

    db.session.commit()


def get_active_assessments() -> list[Assessment]:
    definitions = load_assessment_definitions()
    slugs = [definition["slug"] for definition in definitions]
    records = db.session.scalars(
        select(Assessment).where(Assessment.slug.in_(slugs))
    ).all()
    records_by_slug = {record.slug: record for record in records}
    return [
        records_by_slug[slug]
        for slug in slugs
        if slug in records_by_slug
    ]


def get_active_assessment(slug: str) -> Assessment | None:
    active_slugs = {
        definition["slug"] for definition in load_assessment_definitions()
    }
    if slug not in active_slugs:
        return None
    return db.session.scalar(
        select(Assessment).where(Assessment.slug == slug)
    )


def public_assessment(content: dict[str, Any]) -> dict[str, Any]:
    public_content: dict[str, Any] = {
        key: value
        for key, value in content.items()
        if key != "phases"
    }
    public_phases: list[dict[str, Any]] = []
    for phase in content["phases"]:
        public_phase: dict[str, Any] = {
            key: value
            for key, value in phase.items()
            if key != "tasks"
        }
        public_tasks: list[dict[str, Any]] = [
            {
                key: value
                for key, value in task.items()
                if key
                not in {
                    "scoring",
                    "scoring_criteria",
                    "correct_answer",
                    "explanation",
                    "review",
                }
            }
            for task in phase["tasks"]
        ]
        public_phase["tasks"] = public_tasks
        public_phases.append(public_phase)
    public_content["phases"] = public_phases
    return public_content


def _normalize(value: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", ascii_text.casefold()).strip()


def _contains_phrase(response: str, phrase: str) -> bool:
    normalized_response = f" {_normalize(response)} "
    normalized_phrase = _normalize(phrase)
    return bool(normalized_phrase) and f" {normalized_phrase} " in normalized_response


def _groups_match(response: str, required_groups: list[list[str]]) -> bool:
    return all(
        any(_contains_phrase(response, phrase) for phrase in group)
        for group in required_groups
    )


def _get_text(form: MultiDict[str, str], task_id: str, field: str) -> str:
    value = form.get(f"response__{task_id}__{field}", "").strip()
    if len(value) > MAX_RESPONSE_LENGTH:
        raise ValueError("Each written response must be 1,000 characters or fewer.")
    return value


def _task_scoring(task: dict[str, Any]) -> dict[str, Any]:
    return task.get("scoring_criteria", task.get("scoring", {}))


def _task_concepts(task: dict[str, Any]) -> list[str]:
    return task.get("required_concepts", task.get("concept_ids", []))


def _score_task(
    task: dict[str, Any],
    form: MultiDict[str, str],
) -> tuple[dict[str, Any], bool, bool | None, dict[str, bool | None]]:
    task_id = task["id"]
    task_type: str = task["type"]
    scoring = _task_scoring(task)
    concept_ids = _task_concepts(task)
    criteria: dict[str, bool | None]
    student_response: dict[str, Any]

    if task_type == "short_text":
        response_text = _get_text(form, task_id, "text")
        answered = bool(response_text)
        criteria = {
            "key_ideas": (
                _groups_match(response_text, scoring["required_groups"])
                if answered
                else None
            )
        }
        student_response: dict[str, Any] = {"text": response_text}

    elif task_type == "matching":
        matches: dict[str, str] = {}
        criteria = {}
        for prompt in task["prompts"]:
            selected = _get_text(form, task_id, prompt["id"])
            matches[prompt["id"]] = selected
            if selected and selected not in {choice["id"] for choice in task["choices"]}:
                raise ValueError("One of the selected relationships was not available.")
            criteria[prompt["id"]] = (
                selected == scoring["matches"][prompt["id"]]
                if selected
                else None
            )
        answered = all(matches.values())
        student_response = {"matches": matches}

    elif task_type == "concept_select":
        selected = form.getlist(f"response__{task_id}__concepts")
        if len(selected) > len(task["options"]):
            raise ValueError("Too many choices were submitted for a task.")
        allowed_ids = {option["id"] for option in task["options"]}
        if any(option_id not in allowed_ids for option_id in selected):
            raise ValueError("One of the selected concepts was not available.")
        answered = bool(selected)
        expected = set(scoring["expected_ids"])
        criteria = {
            "selected_relationships": set(selected) == expected if answered else None
        }
        student_response = {"selected_options": selected}

    elif task_type == "application":
        approach = _get_text(form, task_id, "approach")
        answer = _get_text(form, task_id, "answer")
        explanation = _get_text(form, task_id, "explanation")
        allowed_approaches = {option["id"] for option in task["approaches"]}
        if approach and approach not in allowed_approaches:
            raise ValueError("One of the selected approaches was not available.")
        answered = bool(approach and answer and explanation)
        answer_groups = scoring.get("answer_required_groups")
        if answer_groups is not None:
            answer_correct = _groups_match(answer, answer_groups)
        else:
            answer_correct = any(
                _contains_phrase(answer, phrase)
                for phrase in scoring["answer_phrases"]
            )
        criteria = {
            "approach": (
                approach == scoring["approach_id"] if approach else None
            ),
            "final_answer": (
                answer_correct
                if answer
                else None
            ),
            "explanation": (
                _groups_match(explanation, scoring["explanation_groups"])
                if explanation
                else None
            ),
        }
        student_response = {
            "selected_approach": approach,
            "final_answer": answer,
            "explanation": explanation,
        }

    else:
        raise ValueError(f"Unsupported assessment task type: {task_type}")

    correctness = all(criteria.values()) if answered else None
    result: dict[str, Any] = {
        "question_id": task_id,
        "concept_ids": concept_ids,
        "student_response": student_response,
        "answered": answered,
        "correctness": correctness,
        "criteria": criteria,
    }
    if task_type == "application":
        result["selected_approach"] = student_response["selected_approach"]
        result["final_answer"] = student_response["final_answer"]
        result["explanation"] = student_response["explanation"]
        result["concepts_involved"] = concept_ids
    return result, answered, correctness, criteria


def evaluate_submission(
    content: dict[str, Any],
    form: MultiDict[str, str],
    attempted_at: datetime | None = None,
) -> dict[str, Any]:
    timestamp = attempted_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    else:
        timestamp = timestamp.astimezone(timezone.utc)
    attempted_at_iso = timestamp.isoformat()
    phase_responses: dict[str, list[dict[str, Any]]] = {}

    for phase in content["phases"]:
        phase_responses[phase["id"]] = []
        for task in phase["tasks"]:
            result, _, _, _ = _score_task(task, form)
            result["attempted_at"] = attempted_at_iso
            phase_responses[phase["id"]].append(result)

    diagnostic = classify_performance(phase_responses)
    return {
        "responses": {
            "assessment_slug": content["slug"],
            "submitted_at": attempted_at_iso,
            "phases": phase_responses,
        },
        "observations": diagnostic,
    }


def evaluate_follow_up_submission(
    challenge: dict[str, Any],
    form: MultiDict[str, str],
    attempted_at: datetime | None = None,
) -> dict[str, Any]:
    result = evaluate_curated_task(
        challenge["task"],
        form,
        attempted_at=attempted_at,
    )
    return {
        "challenge_id": challenge["id"],
        "submitted_at": result["attempted_at"],
        "task": result,
    }


def evaluate_curated_task(
    task: dict[str, Any],
    form: MultiDict[str, str],
    attempted_at: datetime | None = None,
) -> dict[str, Any]:
    timestamp = attempted_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    else:
        timestamp = timestamp.astimezone(timezone.utc)
    result, _, _, _ = _score_task(task, form)
    result["attempted_at"] = timestamp.isoformat()
    return result


def build_answer_review(
    content: dict[str, Any],
    responses: dict[str, Any],
) -> list[dict[str, Any]]:
    submitted_phases = responses.get("phases", {})
    reviewed_phases: list[dict[str, Any]] = []

    for phase in content["phases"]:
        submitted_tasks: dict[str, dict[str, Any]] = {
            item["question_id"]: item
            for item in submitted_phases.get(phase["id"], [])
        }
        reviewed_tasks: list[dict[str, Any]] = []

        for task in phase["tasks"]:
            task_type: str = task["type"]
            submitted = submitted_tasks.get(task["id"], {})
            student_response = submitted.get("student_response", {})
            response_display: list[tuple[str, str]] = []

            if task_type == "matching":
                choices = {choice["id"]: choice["text"] for choice in task["choices"]}
                matches = student_response.get("matches", {})
                response_display = [
                    (
                        prompt["label"],
                        choices.get(matches.get(prompt["id"], ""), "Not answered"),
                    )
                    for prompt in task["prompts"]
                ]
            elif task_type == "concept_select":
                option_labels = {
                    option["id"]: option["text"] for option in task["options"]
                }
                response_display = [
                    ("Selected", option_labels[option_id])
                    for option_id in student_response.get("selected_options", [])
                    if option_id in option_labels
                ]
                if not response_display:
                    response_display = [("Selected", "Not answered")]
            elif task_type == "application":
                approach_labels = {
                    option["id"]: option["text"] for option in task["approaches"]
                }
                response_display = [
                    (
                        "Approach",
                        approach_labels.get(
                            student_response.get("selected_approach", ""),
                            "Not answered",
                        ),
                    ),
                    ("Final answer", student_response.get("final_answer") or "Not answered"),
                    ("Explanation", student_response.get("explanation") or "Not answered"),
                ]
            else:
                response_display = [
                    ("Your response", student_response.get("text") or "Not answered")
                ]

            correct_answer = task.get("correct_answer", task.get("review", ""))
            if task_type == "matching":
                choice_labels = {
                    choice["id"]: choice["text"] for choice in task["choices"]
                }
                correct_answer = "; ".join(
                    f"{prompt['label']}: "
                    f"{choice_labels.get(correct_answer.get(prompt['id'], ''), '')}"
                    for prompt in task["prompts"]
                )
            elif task_type == "concept_select":
                option_labels = {
                    option["id"]: option["text"] for option in task["options"]
                }
                correct_answer = "; ".join(
                    option_labels[option_id]
                    for option_id in correct_answer
                    if option_id in option_labels
                )

            reviewed_tasks.append(
                {
                    "question_id": task["id"],
                    "type": task_type,
                    "prompt": task["prompt"],
                    "correct_answer": correct_answer,
                    "review": task.get(
                        "explanation", task.get("review", "")
                    ),
                    "answered": submitted.get("answered", False),
                    "correctness": submitted.get("correctness"),
                    "criteria": submitted.get("criteria", {}),
                    "response_display": response_display,
                }
            )

        reviewed_phases.append(
            {
                "id": phase["id"],
                "number": phase["number"],
                "title": phase["title"],
                "tasks": reviewed_tasks,
            }
        )

    return reviewed_phases

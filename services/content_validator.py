import re
from typing import Any, TypedDict, cast


EXPECTED_SUBJECTS = {
    "Mathematics",
    "Science",
    "Critical Reasoning",
}
EXPECTED_INTERVENTION_CATEGORIES = {
    "foundation-repair",
    "connection-building",
    "integration-practice",
    "transfer-practice",
}
EXPECTED_PHASE_COUNTS = {
    "concept": 3,
    "connection": 3,
    "integration": 2,
    "transfer": 2,
}
REQUIRED_TASK_FIELDS = {
    "id",
    "subject",
    "topic",
    "phase",
    "required_concepts",
    "correct_answer",
    "explanation",
    "scoring_criteria",
}


class ChoiceContent(TypedDict, total=False):
    id: str
    text: str


class ScoringContent(TypedDict, total=False):
    required_groups: list[list[str]]
    matches: dict[str, str]
    expected_ids: list[str]
    approach_id: str
    answer_required_groups: list[list[str]]
    explanation_groups: list[list[str]]


class QuestionContent(TypedDict, total=False):
    id: str
    subject: str
    topic: str
    phase: str
    type: str
    required_concepts: list[str]
    correct_answer: str | list[str] | dict[str, str]
    explanation: str
    scoring_criteria: ScoringContent
    relationship_evidence: dict[str, str]
    prompt: str
    prompts: list[ChoiceContent]
    choices: list[ChoiceContent]
    options: list[ChoiceContent]
    approaches: list[ChoiceContent]
    context: str
    transfer_rationale: str


class PhaseContent(TypedDict, total=False):
    id: str
    tasks: list[QuestionContent]


class ConceptContent(TypedDict, total=False):
    id: str


class RelationshipContent(TypedDict, total=False):
    id: str
    label: str
    description: str
    concept_ids: list[str]
    assessment_task_ids: list[str]


class AssessmentContent(TypedDict, total=False):
    slug: str
    subject: str
    topic: str
    learning_objective: str
    concepts: list[ConceptContent]
    relationships: list[RelationshipContent]
    phases: list[PhaseContent]


class InterventionTaskContent(TypedDict, total=False):
    id: str
    type: str
    prompt: str
    required_concepts: list[str]
    correct_answer: str | list[str] | dict[str, str]
    explanation: str
    scoring_criteria: ScoringContent
    prompts: list[ChoiceContent]
    choices: list[ChoiceContent]
    options: list[ChoiceContent]
    approaches: list[ChoiceContent]


class InterventionActivityContent(TypedDict, total=False):
    id: str
    title: str
    instruction: str
    hint: str
    task: InterventionTaskContent


class InterventionReassessmentContent(TypedDict, total=False):
    title: str
    hint: str
    task: InterventionTaskContent


class InterventionCategoryContent(TypedDict, total=False):
    title: str
    introduction: str
    worked_example: dict[str, Any]
    comparison: dict[str, str]
    why_it_matters: str
    structured_steps: list[str]
    partial_solution: dict[str, Any]
    new_context: str
    reflection_prompt: str
    activities: list[InterventionActivityContent]
    reassessment: InterventionReassessmentContent


class InterventionModuleContent(TypedDict, total=False):
    assessment_slug: str
    categories: dict[str, InterventionCategoryContent]


class FollowUpChallengeContent(TypedDict, total=False):
    task: InterventionTaskContent


def _valid_groups(value: object) -> bool:
    if not isinstance(value, list) or not value:
        return False
    groups = cast(list[object], value)
    for group in groups:
        if not isinstance(group, list) or not group:
            return False
        phrases = cast(list[object], group)
        if not all(isinstance(phrase, str) and phrase.strip() for phrase in phrases):
            return False
    return True


def _has_text_field(value: object, field: str) -> bool:
    if not isinstance(value, dict):
        return False
    mapping = cast(dict[str, object], value)
    field_value = mapping.get(field)
    return isinstance(field_value, str) and bool(field_value.strip())


def _prompt_similarity(first: str, second: str) -> float:
    first_words = set(re.findall(r"[a-z0-9]+", first.casefold()))
    second_words = set(re.findall(r"[a-z0-9]+", second.casefold()))
    union = first_words | second_words
    return len(first_words & second_words) / len(union) if union else 1.0


def validate_assessments(definitions: list[dict[str, Any]]) -> list[str]:
    typed_definitions = cast(list[AssessmentContent], definitions)
    errors: list[str] = []
    if len(typed_definitions) != len(EXPECTED_SUBJECTS):
        errors.append(
            f"Expected exactly {len(EXPECTED_SUBJECTS)} initial subject modules."
        )

    subjects = [definition.get("subject", "") for definition in typed_definitions]
    if set(subjects) != EXPECTED_SUBJECTS or len(subjects) != len(EXPECTED_SUBJECTS):
        errors.append("Modules must cover Mathematics, Science, and Critical Reasoning exactly once.")

    assessment_slugs: set[str] = set()
    task_ids: set[str] = set()
    for definition in typed_definitions:
        slug = definition.get("slug", "<missing slug>")
        prefix = f"Assessment {slug}"
        if not definition.get("learning_objective", "").strip():
            errors.append(f"{prefix}: learning objective is required.")
        if not definition.get("topic", "").strip():
            errors.append(f"{prefix}: topic is required.")
        if slug in assessment_slugs:
            errors.append(f"{prefix}: duplicate assessment slug.")
        assessment_slugs.add(slug)

        concepts = definition.get("concepts")
        if not isinstance(concepts, list) or not concepts:
            errors.append(f"{prefix}: define prerequisite concepts.")
            concept_ids: set[str] = set()
        else:
            concept_ids = {
                concept.get("id", "")
                for concept in concepts
                if isinstance(concept.get("id"), str)
            }
            if len(concept_ids) != len(concepts):
                errors.append(f"{prefix}: concept IDs must be present and unique.")
        relationships: object = definition.get("relationships")
        if (
            not isinstance(relationships, list)
            or not relationships
            or any(not _has_text_field(item, "description") for item in relationships)
        ):
            errors.append(f"{prefix}: describe relationships between the prerequisite concepts.")
            relationship_ids: set[str] = set()
        else:
            relationship_ids = set()
            for relationship in relationships:
                relationship_id = relationship.get("id", "")
                linked_concepts = relationship.get("concept_ids", [])
                assessed_tasks = relationship.get("assessment_task_ids", [])
                if not relationship_id or relationship_id in relationship_ids:
                    errors.append(f"{prefix}: relationship IDs must be present and unique.")
                relationship_ids.add(relationship_id)
                if (
                    len(linked_concepts) < 2
                    or not set(linked_concepts) <= concept_ids
                ):
                    errors.append(
                        f"{prefix}, relationship {relationship_id}: link at least two defined concepts."
                    )
                if (
                    len(assessed_tasks) < 2
                    or len(set(assessed_tasks)) != len(assessed_tasks)
                ):
                    errors.append(
                        f"{prefix}, relationship {relationship_id}: map at least two distinct assessment tasks."
                    )

        phases = definition.get("phases")
        if not isinstance(phases, list):
            errors.append(f"{prefix}: phases must be a list.")
            continue
        phase_ids = [phase.get("id", "") for phase in phases]
        if set(phase_ids) != set(EXPECTED_PHASE_COUNTS) or len(phase_ids) != len(EXPECTED_PHASE_COUNTS):
            errors.append(f"{prefix}: include each of the four distinct phases exactly once.")

        phase_tasks: dict[str, list[QuestionContent]] = {}
        concept_coverage: set[str] = set()
        for phase in phases:
            phase_id = phase.get("id", "")
            tasks = phase.get("tasks")
            if not isinstance(tasks, list):
                errors.append(f"{prefix}, phase {phase_id}: tasks must be a list.")
                continue
            phase_tasks[phase_id] = tasks
            if len(tasks) != EXPECTED_PHASE_COUNTS.get(phase_id, 0):
                errors.append(
                    f"{prefix}, phase {phase_id}: expected "
                    f"{EXPECTED_PHASE_COUNTS.get(phase_id, 0)} tasks for the documented scoring rules."
                )

            for task in tasks:
                task_id = task.get("id", "<missing ID>")
                task_prefix = f"{prefix}, task {task_id}"
                if task_id in task_ids:
                    errors.append(f"{task_prefix}: question IDs must be globally unique.")
                task_ids.add(task_id)
                missing_fields = REQUIRED_TASK_FIELDS - set(task.keys())
                if missing_fields:
                    errors.append(
                        f"{task_prefix}: missing required fields: {', '.join(sorted(missing_fields))}."
                    )
                if task.get("subject") != definition.get("subject"):
                    errors.append(f"{task_prefix}: question subject must match its module.")
                if task.get("topic") != definition.get("topic"):
                    errors.append(f"{task_prefix}: question topic must match its module.")
                if task.get("phase") != phase_id:
                    errors.append(f"{task_prefix}: question phase must match its phase group.")
                required_concepts = task.get("required_concepts")
                if (
                    not isinstance(required_concepts, list)
                    or not required_concepts
                    or not set(required_concepts) <= concept_ids
                ):
                    errors.append(f"{task_prefix}: required concepts must reference defined concepts.")
                if phase_id == "concept" and isinstance(required_concepts, list):
                    if len(required_concepts) != 1:
                        errors.append(f"{task_prefix}: each individual concept check must target one concept.")
                    concept_coverage.update(required_concepts)
                correct_answer = task.get("correct_answer")
                if not isinstance(correct_answer, (str, list, dict)):
                    errors.append(f"{task_prefix}: provide a correct answer.")
                elif not correct_answer:
                    errors.append(f"{task_prefix}: correct answer cannot be empty.")
                explanation = task.get("explanation")
                if not isinstance(explanation, str) or not explanation.strip():
                    errors.append(f"{task_prefix}: provide an explanation.")

                scoring = task.get("scoring_criteria")
                if not isinstance(scoring, dict) or not scoring:
                    errors.append(f"{task_prefix}: explicit scoring criteria are required.")
                    continue
                task_type = task.get("type")
                if task_type == "short_text":
                    if not _valid_groups(scoring.get("required_groups")):
                        errors.append(f"{task_prefix}: short-text scoring needs non-empty required groups.")
                elif task_type == "matching":
                    prompt_ids = {
                        item.get("id", "") for item in task.get("prompts", [])
                    }
                    choice_ids = {
                        item.get("id", "") for item in task.get("choices", [])
                    }
                    matches = scoring.get("matches")
                    if (
                        not isinstance(matches, dict)
                        or set(matches) != prompt_ids
                        or not set(matches.values()) <= choice_ids
                        or task.get("correct_answer") != matches
                    ):
                        errors.append(f"{task_prefix}: matching answers and scoring keys must agree.")
                elif task_type == "concept_select":
                    option_ids = {
                        item.get("id", "") for item in task.get("options", [])
                    }
                    expected_ids = scoring.get("expected_ids")
                    if (
                        not isinstance(expected_ids, list)
                        or not expected_ids
                        or not set(expected_ids) <= option_ids
                        or set(task.get("correct_answer", [])) != set(expected_ids)
                    ):
                        errors.append(f"{task_prefix}: selected answers and scoring keys must agree.")
                elif task_type == "application":
                    approach_ids = {
                        item.get("id", "") for item in task.get("approaches", [])
                    }
                    if scoring.get("approach_id") not in approach_ids:
                        errors.append(f"{task_prefix}: scoring must name an available approach.")
                    if not _valid_groups(scoring.get("answer_required_groups")):
                        errors.append(f"{task_prefix}: application scoring needs required answer groups.")
                    if not _valid_groups(scoring.get("explanation_groups")):
                        errors.append(f"{task_prefix}: application scoring needs explanation groups.")
                    if phase_id in {"integration", "transfer"} and not task.get("context"):
                        errors.append(f"{task_prefix}: application context is required.")
                else:
                    errors.append(f"{task_prefix}: unsupported task type {task_type!r}.")

        connection_task_ids = {
            task.get("id", "")
            for task in phase_tasks.get("connection", [])
        }
        observed_relationship_tasks: dict[str, set[str]] = {
            relationship_id: set() for relationship_id in relationship_ids
        }
        for phase_id, tasks in phase_tasks.items():
            for task in tasks:
                task_id = task.get("id", "")
                relationship_evidence_value: object = task.get(
                    "relationship_evidence", {}
                )
                if not isinstance(relationship_evidence_value, dict):
                    errors.append(
                        f"{prefix}, task {task_id}: relationship evidence must map relationship IDs to scoring criteria."
                    )
                    continue
                relationship_evidence: dict[str, str] = {}
                for mapped_relationship, mapped_criterion in (
                    cast(dict[object, object], relationship_evidence_value).items()
                ):
                    if not isinstance(mapped_relationship, str) or not isinstance(
                        mapped_criterion, str
                    ):
                        errors.append(
                            f"{prefix}, task {task_id}: relationship evidence keys and criteria must be strings."
                        )
                        continue
                    relationship_evidence[mapped_relationship] = mapped_criterion
                if relationship_evidence and phase_id != "connection":
                    errors.append(
                        f"{prefix}, task {task_id}: relationship identification evidence must come from connection tasks."
                    )
                scoring = task.get("scoring_criteria", {})
                for relationship_id, criterion_id in relationship_evidence.items():
                    if relationship_id not in relationship_ids:
                        errors.append(
                            f"{prefix}, task {task_id}: references undefined relationship {relationship_id}."
                        )
                        continue
                    criterion_ids: set[str] = set()
                    if task.get("type") == "matching":
                        matching_criteria = scoring.get("matches", {})
                        criterion_ids.update(matching_criteria)
                    elif task.get("type") == "concept_select":
                        criterion_ids.add("selected_relationships")
                    elif task.get("type") == "short_text":
                        criterion_ids.add("key_ideas")
                    if criterion_id not in criterion_ids:
                        errors.append(
                            f"{prefix}, task {task_id}: relationship evidence references an unavailable scoring criterion."
                        )
                    observed_relationship_tasks[relationship_id].add(task_id)

        if not observed_relationship_tasks.keys() <= relationship_ids:
            errors.append(f"{prefix}: relationship evidence must reference defined relationships.")
        for relationship in relationships if isinstance(relationships, list) else []:
            relationship_id = relationship.get("id", "")
            expected_tasks = set(relationship.get("assessment_task_ids", []))
            actual_tasks = observed_relationship_tasks.get(relationship_id, set())
            if expected_tasks != actual_tasks:
                errors.append(
                    f"{prefix}, relationship {relationship_id}: assessment task links must match question-level evidence mappings."
                )
            if not expected_tasks <= connection_task_ids:
                errors.append(
                    f"{prefix}, relationship {relationship_id}: only connection tasks can assess relationship identification."
                )

        if concept_coverage != concept_ids:
            errors.append(f"{prefix}: concept checks must cover every defined prerequisite concept.")

        integration_tasks = phase_tasks.get("integration", [])
        transfer_tasks = phase_tasks.get("transfer", [])
        if len(integration_tasks) != len(transfer_tasks):
            errors.append(f"{prefix}: pair each integration task with a transfer task.")
        for integration, transfer in zip(integration_tasks, transfer_tasks):
            transfer_id = transfer.get("id", "<missing ID>")
            transfer_prefix = f"{prefix}, task {transfer_id}"
            if not transfer.get("transfer_rationale", "").strip():
                errors.append(f"{transfer_prefix}: explain how the new context transfers the concepts.")
            if transfer.get("context") == integration.get("context"):
                errors.append(f"{transfer_prefix}: transfer context must differ from its integration pair.")
            if transfer.get("context") in {
                task.get("context") for task in integration_tasks
            }:
                errors.append(f"{transfer_prefix}: transfer context must differ from all integration contexts.")
            if _prompt_similarity(
                integration.get("prompt", ""),
                transfer.get("prompt", ""),
            ) >= 0.6:
                errors.append(
                    f"{transfer_prefix}: prompt is too similar to its integration pair; change the context and task."
                )

    return errors


def validate_follow_up_challenges(
    challenges: list[dict[str, Any]],
    assessments: list[dict[str, Any]],
) -> list[str]:
    typed_assessments = cast(list[AssessmentContent], assessments)
    errors: list[str] = []
    assessments_by_slug = {
        assessment.get("slug", ""): assessment for assessment in typed_assessments
    }
    if len(challenges) != len(typed_assessments):
        errors.append("Provide exactly one follow-up challenge for each assessment.")

    challenge_slugs: set[str] = set()
    question_ids = {
        task.get("id", "")
        for assessment in typed_assessments
        for phase in assessment.get("phases", [])
        for task in phase.get("tasks", [])
    }
    for challenge in challenges:
        challenge_id = challenge.get("id", "<missing ID>")
        prefix = f"Follow-up challenge {challenge_id}"
        assessment_slug = challenge.get("assessment_slug", "")
        assessment = assessments_by_slug.get(assessment_slug)
        if assessment is None:
            errors.append(f"{prefix}: reference a defined assessment.")
            continue
        if assessment_slug in challenge_slugs:
            errors.append(f"{prefix}: each assessment must have one unique follow-up.")
        challenge_slugs.add(assessment_slug)
        if challenge.get("subject") != assessment.get("subject"):
            errors.append(f"{prefix}: subject must match its assessment.")
        if not challenge.get("title", "").strip() or not challenge.get(
            "description", ""
        ).strip():
            errors.append(f"{prefix}: title and description are required.")

        task_value = challenge.get("task", {})
        if not isinstance(task_value, dict):
            errors.append(f"{prefix}: define one scored application task.")
            continue
        task = cast(dict[str, Any], task_value)
        task_id = task.get("id", "")
        if not task_id or task_id in question_ids:
            errors.append(f"{prefix}: task IDs must be present and unique.")
        question_ids.add(task_id)
        if task.get("type") != "application":
            errors.append(f"{prefix}: task must be an application problem.")
        for field in ("prompt", "context", "correct_answer", "explanation"):
            field_value = task.get(field)
            if not isinstance(field_value, str) or not field_value.strip():
                errors.append(f"{prefix}: task needs {field.replace('_', ' ')}.")

        concept_ids = {
            concept.get("id", "") for concept in assessment.get("concepts", [])
        }
        required_concepts_value: object = task.get("required_concepts", [])
        if not isinstance(required_concepts_value, list):
            errors.append(f"{prefix}: task must use at least two defined concepts.")
        else:
            required_concepts = cast(list[object], required_concepts_value)
            required_concept_ids = [
                concept_id
                for concept_id in required_concepts
                if isinstance(concept_id, str)
            ]
            if (
                len(required_concepts) < 2
                or len(required_concept_ids) != len(required_concepts)
                or not set(required_concept_ids) <= concept_ids
            ):
                errors.append(
                    f"{prefix}: task must use at least two defined concepts."
                )

        task_contexts = {
            item.get("context")
            for phase in assessment.get("phases", [])
            if phase.get("id") in {"integration", "transfer"}
            for item in phase.get("tasks", [])
        }
        if task.get("context") in task_contexts:
            errors.append(
                f"{prefix}: use a context different from the original integration and transfer tasks."
            )
        original_prompts = [
            item.get("prompt", "")
            for phase in assessment.get("phases", [])
            for item in phase.get("tasks", [])
        ]
        if any(
            _prompt_similarity(task.get("prompt", ""), prompt) >= 0.6
            for prompt in original_prompts
        ):
            errors.append(f"{prefix}: follow-up prompt must differ meaningfully from the original tasks.")

        approaches_value = task.get("approaches", [])
        approach_ids: set[str] = set()
        if isinstance(approaches_value, list):
            for approach in cast(list[object], approaches_value):
                if not isinstance(approach, dict):
                    continue
                approach_id = cast(dict[str, object], approach).get("id")
                if isinstance(approach_id, str):
                    approach_ids.add(approach_id)
        scoring_value = task.get("scoring_criteria", {})
        if not isinstance(scoring_value, dict):
            errors.append(
                f"{prefix}: application task needs an available approach and explicit answer and explanation criteria."
            )
            continue
        scoring = cast(dict[str, Any], scoring_value)
        if (
            scoring.get("approach_id") not in approach_ids
            or not _valid_groups(scoring.get("answer_required_groups"))
            or not _valid_groups(scoring.get("explanation_groups"))
        ):
            errors.append(
                f"{prefix}: application task needs an available approach and explicit answer and explanation criteria."
            )

    return errors


def validate_interventions(
    interventions: list[dict[str, Any]],
    assessments: list[dict[str, Any]],
    follow_up_challenges: list[dict[str, Any]] | None = None,
) -> list[str]:
    errors: list[str] = []
    typed_interventions = cast(list[InterventionModuleContent], interventions)
    typed_assessments = cast(list[AssessmentContent], assessments)
    typed_challenges = cast(
        list[FollowUpChallengeContent],
        follow_up_challenges or [],
    )
    assessments_by_slug = {
        item.get("slug", ""): item for item in typed_assessments
    }
    if len(typed_interventions) != len(typed_assessments):
        errors.append("Provide one intervention module for each assessment.")

    task_ids = {
        task.get("id", "")
        for assessment in typed_assessments
        for phase in assessment.get("phases", [])
        for task in phase.get("tasks", [])
    }
    task_ids.update(
        challenge.get("task", {}).get("id", "")
        for challenge in typed_challenges
    )
    assessment_slugs: set[str] = set()

    for module in typed_interventions:
        slug = module.get("assessment_slug", "")
        prefix = f"Intervention module {slug or '<missing assessment>'}"
        assessment = assessments_by_slug.get(slug)
        if assessment is None:
            errors.append(f"{prefix}: reference a defined assessment.")
            continue
        if slug in assessment_slugs:
            errors.append(f"{prefix}: each assessment must have one intervention module.")
        assessment_slugs.add(slug)

        categories_value = module.get("categories")
        if (
            not isinstance(categories_value, dict)
            or set(categories_value) != EXPECTED_INTERVENTION_CATEGORIES
        ):
            errors.append(f"{prefix}: include each of the four intervention categories.")
            continue
        categories = categories_value
        concept_ids = {
            concept.get("id", "") for concept in assessment.get("concepts", [])
        }
        for category, content in categories.items():
            category_prefix = f"{prefix}, category {category}"
            for field in ("title", "introduction"):
                if not _has_text_field(content, field):
                    errors.append(f"{category_prefix}: {field.replace('_', ' ')} is required.")

            if category == "foundation-repair":
                example = content.get("worked_example", {})
                if (
                    not _has_text_field(example, "title")
                    or not isinstance(example.get("steps"), list)
                    or len(example.get("steps", [])) < 2
                ):
                    errors.append(f"{category_prefix}: provide a concise worked example.")
            elif category == "connection-building":
                comparison = content.get("comparison", {})
                if (
                    not _has_text_field(comparison, "first")
                    or not _has_text_field(comparison, "second")
                    or not _has_text_field(comparison, "prompt")
                    or not _has_text_field(content, "why_it_matters")
                    or not assessment.get("relationships")
                ):
                    errors.append(
                        f"{category_prefix}: provide a relationship diagram, comparison, and explanation."
                    )
            elif category == "integration-practice":
                structured_steps = content.get("structured_steps")
                if not isinstance(structured_steps, list) or not structured_steps:
                    errors.append(
                        f"{category_prefix}: structured reasoning must contain guided steps."
                    )
                partial_solution = content.get("partial_solution", {})
                if (
                    not _has_text_field(partial_solution, "title")
                    or not _has_text_field(partial_solution, "prompt")
                    or not isinstance(partial_solution.get("steps"), list)
                    or not partial_solution.get("steps")
                ):
                    errors.append(
                        f"{category_prefix}: provide a partially completed solution with guided steps."
                    )
            elif category == "transfer-practice":
                if not _has_text_field(content, "new_context") or not _has_text_field(
                    content,
                    "reflection_prompt",
                ):
                    errors.append(
                        f"{category_prefix}: provide a new context and reflection prompt."
                    )
                original_contexts = [
                    task.get("context", "")
                    for phase in assessment.get("phases", [])
                    if phase.get("id") in {"integration", "transfer"}
                    for task in phase.get("tasks", [])
                ]
                if any(
                    content.get("new_context", "") == context
                    or _prompt_similarity(content.get("new_context", ""), context) >= 0.6
                    for context in original_contexts
                    if context
                ):
                    errors.append(
                        f"{category_prefix}: new practice context must differ meaningfully from the original challenges."
                    )

            activities_value = content.get("activities")
            if not isinstance(activities_value, list) or len(activities_value) < 2:
                errors.append(f"{category_prefix}: provide at least two practice activities.")
                activities: list[InterventionActivityContent] = []
            else:
                activities = activities_value
            for activity in activities:
                activity_id = activity.get("id", "")
                task = activity.get("task", {})
                task_prefix = f"{category_prefix}, activity {activity_id or '<missing ID>'}"
                if not activity_id or not _has_text_field(activity, "title") or not _has_text_field(
                    activity,
                    "instruction",
                ):
                    errors.append(f"{task_prefix}: ID, title, and instruction are required.")
                if not _has_text_field(activity, "hint"):
                    errors.append(f"{task_prefix}: provide an optional hint.")
                errors.extend(
                    _validate_intervention_task(
                        task,
                        task_prefix,
                        concept_ids,
                        task_ids,
                    )
                )

            reassessment = content.get("reassessment", {})
            if not _has_text_field(reassessment, "title"):
                errors.append(f"{category_prefix}: reassessment title is required.")
            if reassessment.get("hint") not in ("", None):
                errors.append(
                    f"{category_prefix}: the independent reassessment must not include a hint."
                )
            reassessment_task = reassessment.get("task", {})
            reassessment_prefix = f"{category_prefix}, reassessment"
            errors.extend(
                _validate_intervention_task(
                    reassessment_task,
                    reassessment_prefix,
                    concept_ids,
                    task_ids,
                )
            )
            practice_prompts = [
                activity.get("task", {}).get("prompt", "")
                for activity in activities
            ]
            if any(
                _prompt_similarity(
                    reassessment_task.get("prompt", ""),
                    prompt,
                ) >= 0.6
                for prompt in practice_prompts
                if prompt
            ):
                errors.append(
                    f"{reassessment_prefix}: prompt must be distinct from the guided practice tasks."
                )
            original_prompts = [
                task.get("prompt", "")
                for phase in assessment.get("phases", [])
                for task in phase.get("tasks", [])
            ]
            if any(
                _prompt_similarity(
                    reassessment_task.get("prompt", ""),
                    prompt,
                ) >= 0.6
                for prompt in original_prompts
                if prompt
            ):
                errors.append(
                    f"{reassessment_prefix}: prompt must differ meaningfully from the original assessment tasks."
                )

    if assessment_slugs != set(assessments_by_slug):
        errors.append("Interventions must cover every assessment exactly once.")
    return errors


def _validate_intervention_task(
    task_value: object,
    prefix: str,
    concept_ids: set[str],
    used_task_ids: set[str],
) -> list[str]:
    errors: list[str] = []
    if not isinstance(task_value, dict):
        return [f"{prefix}: define a scored task."]
    task = cast(InterventionTaskContent, task_value)
    task_id = task.get("id", "")
    if not task_id or task_id in used_task_ids:
        errors.append(f"{prefix}: task IDs must be present and globally unique.")
    used_task_ids.add(task_id)
    for field in ("prompt", "explanation"):
        if not _has_text_field(task, field):
            errors.append(f"{prefix}: task needs {field.replace('_', ' ')}.")
    if not task.get("correct_answer"):
        errors.append(f"{prefix}: task needs a correct answer.")
    required_concepts = task.get("required_concepts")
    if (
        not isinstance(required_concepts, list)
        or not required_concepts
        or not set(required_concepts) <= concept_ids
    ):
        errors.append(f"{prefix}: required concepts must reference defined concepts.")

    scoring_value = task.get("scoring_criteria")
    if not isinstance(scoring_value, dict) or not scoring_value:
        errors.append(f"{prefix}: explicit scoring criteria are required.")
        return errors
    scoring = scoring_value
    task_type = task.get("type")
    if task_type == "short_text":
        if not _valid_groups(scoring.get("required_groups")):
            errors.append(f"{prefix}: short-text task needs explicit scoring groups.")
    elif task_type == "matching":
        prompt_ids = {item.get("id", "") for item in task.get("prompts", [])}
        choice_ids = {item.get("id", "") for item in task.get("choices", [])}
        matches = scoring.get("matches")
        if (
            not isinstance(matches, dict)
            or set(matches) != prompt_ids
            or not set(matches.values()) <= choice_ids
            or task.get("correct_answer") != matches
        ):
            errors.append(f"{prefix}: matching keys and correct answers must agree.")
    elif task_type == "concept_select":
        option_ids = {item.get("id", "") for item in task.get("options", [])}
        expected_ids = scoring.get("expected_ids")
        if (
            not isinstance(expected_ids, list)
            or not expected_ids
            or not set(expected_ids) <= option_ids
            or set(task.get("correct_answer", [])) != set(expected_ids)
        ):
            errors.append(f"{prefix}: selected answers and scoring keys must agree.")
    elif task_type == "application":
        approach_ids = {item.get("id", "") for item in task.get("approaches", [])}
        if (
            scoring.get("approach_id") not in approach_ids
            or not _valid_groups(scoring.get("answer_required_groups"))
            or not _valid_groups(scoring.get("explanation_groups"))
        ):
            errors.append(f"{prefix}: application task needs explicit answer and reasoning criteria.")
    else:
        errors.append(f"{prefix}: unsupported task type {task_type!r}.")
    return errors

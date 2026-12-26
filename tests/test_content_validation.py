import copy
import unittest
from typing import Any, cast

from services.assessment_service import (
    evaluate_curated_task,
    load_assessment_definitions,
    load_follow_up_challenges,
)
from services.intervention_service import (
    intervention_activities_complete,
    load_intervention_definitions,
    public_intervention,
    save_intervention_reflection,
)
from services.content_validator import (
    validate_assessments,
    validate_follow_up_challenges,
    validate_interventions,
)
from werkzeug.datastructures import MultiDict


def correct_task_submission(task: dict[str, Any]) -> MultiDict[str, str]:
    task_id = task["id"]
    answer = task["correct_answer"]
    responses: list[tuple[str, str]]
    if task["type"] == "short_text":
        assert isinstance(answer, str)
        responses = [(f"response__{task_id}__text", answer)]
    elif task["type"] == "matching":
        assert isinstance(answer, dict)
        matching_answer = cast(dict[str, str], answer)
        responses = []
        for prompt in task["prompts"]:
            prompt_id = str(prompt["id"])
            responses.append(
                (
                    f"response__{task_id}__{prompt_id}",
                    matching_answer[prompt_id],
                )
            )
    elif task["type"] == "concept_select":
        assert isinstance(answer, list)
        responses = [
            (f"response__{task_id}__concepts", option_id)
            for option_id in cast(list[str], answer)
        ]
    else:
        assert isinstance(answer, str)
        approach_id = str(task["scoring_criteria"]["approach_id"])
        explanation = str(task["explanation"])
        responses = [
            (
                f"response__{task_id}__approach",
                approach_id,
            ),
            (f"response__{task_id}__answer", answer),
            (f"response__{task_id}__explanation", explanation),
        ]
    return MultiDict(responses)


class AssessmentContentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.definitions = load_assessment_definitions()

    def test_curated_modules_meet_content_contract(self) -> None:
        self.assertEqual(validate_assessments(self.definitions), [])

    def test_validator_rejects_missing_phase_question_fields(self) -> None:
        definitions = copy.deepcopy(self.definitions)
        del definitions[0]["phases"][0]["tasks"][0]["required_concepts"]
        errors = validate_assessments(definitions)
        self.assertTrue(any("required_concepts" in error for error in errors))

    def test_validator_rejects_duplicate_question_ids(self) -> None:
        definitions = copy.deepcopy(self.definitions)
        definitions[1]["phases"][0]["tasks"][0]["id"] = (
            definitions[0]["phases"][0]["tasks"][0]["id"]
        )
        errors = validate_assessments(definitions)
        self.assertTrue(any("globally unique" in error for error in errors))

    def test_validator_rejects_transfer_reusing_integration_context(self) -> None:
        definitions = copy.deepcopy(self.definitions)
        definitions[0]["phases"][3]["tasks"][0]["context"] = (
            definitions[0]["phases"][2]["tasks"][0]["context"]
        )
        errors = validate_assessments(definitions)
        self.assertTrue(any("transfer context must differ" in error for error in errors))

    def test_validator_rejects_unmapped_relationship_assessment_tasks(self) -> None:
        definitions = copy.deepcopy(self.definitions)
        definitions[0]["phases"][1]["tasks"][0]["relationship_evidence"] = {}
        errors = validate_assessments(definitions)
        self.assertTrue(any("question-level evidence mappings" in error for error in errors))

    def test_follow_up_challenges_are_distinct_and_scored(self) -> None:
        challenges = load_follow_up_challenges()
        self.assertEqual(
            validate_follow_up_challenges(challenges, self.definitions),
            [],
        )
        self.assertEqual(
            {challenge["assessment_slug"] for challenge in challenges},
            {assessment["slug"] for assessment in self.definitions},
        )

    def test_validator_rejects_reusing_an_original_challenge_context(self) -> None:
        challenges = copy.deepcopy(load_follow_up_challenges())
        challenges[0]["task"]["context"] = (
            self.definitions[0]["phases"][2]["tasks"][0]["context"]
        )
        errors = validate_follow_up_challenges(challenges, self.definitions)
        self.assertTrue(any("different from the original" in error for error in errors))

    def test_interventions_cover_each_category_and_have_valid_content(self) -> None:
        interventions = load_intervention_definitions()
        challenges = load_follow_up_challenges()
        self.assertEqual(
            validate_interventions(interventions, self.definitions, challenges),
            [],
        )

    def test_intervention_sample_answers_meet_every_curated_rubric(self) -> None:
        for module in load_intervention_definitions():
            for category_id, category in module["categories"].items():
                tasks = [
                    activity["task"] for activity in category["activities"]
                ] + [category["reassessment"]["task"]]
                for task in tasks:
                    result = evaluate_curated_task(
                        task,
                        correct_task_submission(task),
                    )
                    self.assertTrue(
                        result["correctness"],
                        f"{module['assessment_slug']} / {category_id} / {task['id']}",
                    )

    def test_acceleration_answers_reject_speed_units(self) -> None:
        science = next(
            module
            for module in self.definitions
            if module["subject"] == "Science"
        )
        application_tasks = [
            task
            for phase in science["phases"]
            if phase["id"] in {"integration", "transfer"}
            for task in phase["tasks"]
            if task["type"] == "application"
            and any(
                "m/s^2" in phrase
                for group in task["scoring_criteria"]["answer_required_groups"]
                for phrase in group
            )
        ]

        for task in application_tasks:
            with self.subTest(task=task["id"]):
                wrong_unit_answer = task["correct_answer"].replace(
                    "m/s^2",
                    "m/s",
                )
                self.assertNotEqual(wrong_unit_answer, task["correct_answer"])
                result = evaluate_curated_task(
                    task,
                    MultiDict(
                        [
                            (
                                f"response__{task['id']}__approach",
                                task["scoring_criteria"]["approach_id"],
                            ),
                            (
                                f"response__{task['id']}__answer",
                                wrong_unit_answer,
                            ),
                            (
                                f"response__{task['id']}__explanation",
                                task["explanation"],
                            ),
                        ]
                    ),
                )
                self.assertFalse(result["criteria"]["final_answer"])

    def test_scoring_accepts_complete_acceleration_and_causality_terms(self) -> None:
        science = next(
            module
            for module in self.definitions
            if module["subject"] == "Science"
        )
        mass_task = next(
            task
            for phase in science["phases"]
            for task in phase["tasks"]
            if task["id"] == "science-mass-concept"
        )
        mass_result = evaluate_curated_task(
            mass_task,
            MultiDict(
                [
                    (
                        f"response__{mass_task['id']}__text",
                        "Mass is inertia, or resistance to acceleration.",
                    )
                ]
            ),
        )
        self.assertTrue(mass_result["correctness"])

        critical_reasoning = next(
            module
            for module in self.definitions
            if module["subject"] == "Critical Reasoning"
        )
        river_task = next(
            task
            for phase in critical_reasoning["phases"]
            for task in phase["tasks"]
            if task["id"] == "reason-river-filter-claim"
        )
        river_result = evaluate_curated_task(
            river_task,
            MultiDict(
                [
                    (
                        f"response__{river_task['id']}__approach",
                        river_task["scoring_criteria"]["approach_id"],
                    ),
                    (
                        f"response__{river_task['id']}__answer",
                        "The single sample cannot justify the claim.",
                    ),
                    (
                        f"response__{river_task['id']}__explanation",
                        "The sample records one particle measurement at one location. It cannot show a causal link or that the entire ecosystem has recovered.",
                    ),
                ]
            ),
        )
        self.assertTrue(river_result["correctness"])

    def test_intervention_page_content_excludes_answers_and_rubrics(self) -> None:
        intervention = load_intervention_definitions()[0]["categories"][
            "foundation-repair"
        ]
        safe_intervention = public_intervention(intervention)
        tasks = [
            activity["task"] for activity in safe_intervention["activities"]
        ] + [safe_intervention["reassessment"]["task"]]
        for task in tasks:
            self.assertNotIn("correct_answer", task)
            self.assertNotIn("explanation", task)
            self.assertNotIn("required_concepts", task)
            self.assertNotIn("scoring_criteria", task)

    def test_intervention_validator_requires_optional_hints(self) -> None:
        interventions = copy.deepcopy(load_intervention_definitions())
        interventions[0]["categories"]["foundation-repair"]["activities"][0][
            "hint"
        ] = ""
        errors = validate_interventions(interventions, self.definitions)
        self.assertTrue(any("optional hint" in error for error in errors))

    def test_transfer_reassessment_requires_saved_reflection(self) -> None:
        intervention = load_intervention_definitions()[0]["categories"][
            "transfer-practice"
        ]
        responses: dict[str, Any] = {
            "activity_states": {
                activity["id"]: {"attempts": [{"answered": True}]}
                for activity in intervention["activities"]
            }
        }
        self.assertFalse(intervention_activities_complete(responses, intervention))
        responses["reflection"] = {"text": "Both problems use the same ratio."}
        self.assertTrue(intervention_activities_complete(responses, intervention))

    def test_transfer_reflection_is_saved_and_cannot_be_empty(self) -> None:
        with self.assertRaisesRegex(ValueError, "brief reflection"):
            save_intervention_reflection({}, MultiDict())
        saved = save_intervention_reflection(
            {},
            MultiDict([("reflection", "Both situations use a shared relationship.")]),
        )
        self.assertEqual(
            saved["reflection"]["text"],
            "Both situations use a shared relationship.",
        )
        self.assertTrue(saved["reflection"]["saved_at"])


if __name__ == "__main__":
    unittest.main()

import unittest
from datetime import datetime, timezone
from typing import Any, cast

from sqlalchemy import select
from app import create_app
from extensions import db
from models import Attempt
from services.assessment_service import (
    evaluate_follow_up_submission,
    evaluate_submission,
    load_assessment_definitions,
    get_follow_up_challenge,
    load_follow_up_challenges,
)
from services.intervention_service import (
    intervention_category_for_observations,
    load_intervention_definitions,
)
from services.knowledge_map_service import (
    build_knowledge_map,
    illustrative_knowledge_map,
)
from services.recommendation_engine import build_recommendation
from services.results_dashboard_service import build_results_dashboard
from werkzeug.datastructures import MultiDict


def correct_submission(content: dict[str, Any]) -> list[tuple[str, str]]:
    responses: list[tuple[str, str]] = []
    for phase in content["phases"]:
        for task in phase["tasks"]:
            task_id = task["id"]
            answer = task["correct_answer"]
            if task["type"] == "short_text":
                responses.append((f"response__{task_id}__text", answer))
            elif task["type"] == "matching":
                responses.extend(
                    (f"response__{task_id}__{prompt['id']}", answer[prompt["id"]])
                    for prompt in task["prompts"]
                )
            elif task["type"] == "concept_select":
                responses.extend(
                    (f"response__{task_id}__concepts", option_id)
                    for option_id in answer
                )
            elif task["type"] == "application":
                responses.extend(
                    [
                        (
                            f"response__{task_id}__approach",
                            task["scoring_criteria"]["approach_id"],
                        ),
                        (f"response__{task_id}__answer", answer),
                        (
                            f"response__{task_id}__explanation",
                            task["explanation"],
                        ),
                    ]
                )
    return responses


def correct_follow_up_submission(challenge: dict[str, Any]) -> MultiDict[str, str]:
    task = challenge["task"]
    return MultiDict(
        [
            (
                f"response__{task['id']}__approach",
                task["scoring_criteria"]["approach_id"],
            ),
            (f"response__{task['id']}__answer", task["correct_answer"]),
            (f"response__{task['id']}__explanation", task["explanation"]),
        ]
    )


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
            prompt_id = prompt["id"]
            assert isinstance(prompt_id, str)
            choice_id = matching_answer[prompt_id]
            assert isinstance(choice_id, str)
            responses.append((f"response__{task_id}__{prompt_id}", choice_id))
    elif task["type"] == "concept_select":
        assert isinstance(answer, list)
        responses = []
        for option_id in cast(list[str], answer):
            responses.append((f"response__{task_id}__concepts", option_id))
    else:
        assert isinstance(answer, str)
        approach_id = task["scoring_criteria"]["approach_id"]
        explanation = task["explanation"]
        assert isinstance(approach_id, str)
        assert isinstance(explanation, str)
        responses = [
            (f"response__{task_id}__approach", approach_id),
            (f"response__{task_id}__answer", answer),
            (f"response__{task_id}__explanation", explanation),
        ]
    return MultiDict(responses)


def set_incorrect_task_response(
    form: MultiDict[str, str],
    task: dict[str, Any],
) -> None:
    task_id = task["id"]
    if task["type"] == "short_text":
        form.setlist(f"response__{task_id}__text", ["unrelated response"])
    elif task["type"] == "matching":
        correct_answer = task["correct_answer"]
        for prompt in task["prompts"]:
            wrong_choice = next(
                choice["id"]
                for choice in task["choices"]
                if choice["id"] != correct_answer[prompt["id"]]
            )
            form.setlist(
                f"response__{task_id}__{prompt['id']}",
                [wrong_choice],
            )
    elif task["type"] == "concept_select":
        correct_ids = set(task["correct_answer"])
        wrong_option = next(
            option["id"]
            for option in task["options"]
            if option["id"] not in correct_ids
        )
        form.setlist(
            f"response__{task_id}__concepts",
            [wrong_option],
        )
    elif task["type"] == "application":
        form.setlist(f"response__{task_id}__answer", ["incorrect result"])


class AssessmentScoringTests(unittest.TestCase):
    def setUp(self) -> None:
        self.content = load_assessment_definitions()[0]

    def test_distinct_task_types_record_correctness_and_timestamp(self) -> None:
        timestamp = datetime(2026, 12, 26, 10, 0, tzinfo=timezone.utc)
        result = evaluate_submission(
            self.content,
            MultiDict(correct_submission(self.content)),
            attempted_at=timestamp,
        )
        phases = result["responses"]["phases"]
        for tasks in phases.values():
            self.assertTrue(all(task["correctness"] is True for task in tasks))
            self.assertTrue(
                all(task["attempted_at"] == timestamp.isoformat() for task in tasks)
            )
        integration = phases["integration"][0]
        self.assertTrue(integration["final_answer"])
        self.assertTrue(integration["concepts_involved"])

    def test_integration_requires_approach_answer_and_explanation(self) -> None:
        form = MultiDict(correct_submission(self.content))
        integration_task = self.content["phases"][2]["tasks"][0]
        form.setlist(f"response__{integration_task['id']}__answer", ["wrong answer"])
        result = evaluate_submission(self.content, form)
        integration = result["responses"]["phases"]["integration"][0]
        self.assertFalse(integration["correctness"])
        self.assertTrue(integration["criteria"]["approach"])
        self.assertFalse(integration["criteria"]["final_answer"])
        self.assertTrue(integration["criteria"]["explanation"])

    def test_curated_follow_up_answers_meet_their_rubrics(self) -> None:
        for challenge in load_follow_up_challenges():
            result = evaluate_follow_up_submission(
                challenge,
                correct_follow_up_submission(challenge),
            )
            self.assertTrue(
                result["task"]["correctness"],
                challenge["id"],
            )
            self.assertTrue(result["task"]["attempted_at"])


class KnowledgeMapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.content = load_assessment_definitions()[0]

    def _knowledge_map(self, submission: MultiDict[str, str]) -> dict[str, Any]:
        result = evaluate_submission(self.content, submission)
        return build_knowledge_map(self.content, result["responses"])

    def test_unrelated_incorrect_answers_do_not_change_relationship_evidence(self) -> None:
        baseline = self._knowledge_map(MultiDict(correct_submission(self.content)))
        changed_submission = MultiDict(correct_submission(self.content))
        changed_submission.setlist("response__math-ratio-concept__text", ["incorrect"])
        changed_submission.setlist(
            "response__math-catering-blend__answer",
            ["incorrect"],
        )
        changed = self._knowledge_map(changed_submission)

        baseline_states = {
            edge["id"]: edge["state"]
            for edge in baseline["edges"]
            if edge["kind"] == "relationship"
        }
        changed_states = {
            edge["id"]: edge["state"]
            for edge in changed["edges"]
            if edge["kind"] == "relationship"
        }
        self.assertEqual(changed_states, baseline_states)

        mapped_submission = MultiDict(correct_submission(self.content))
        mapped_submission.setlist(
            "response__math-match-relationships__ratio-to-fraction",
            ["scale-pairs-together"],
        )
        mapped = self._knowledge_map(mapped_submission)
        mapped_states = {
            edge["id"]: edge["state"]
            for edge in mapped["edges"]
            if edge["kind"] == "relationship"
        }
        self.assertEqual(
            mapped_states["relationship-ratio-to-fraction"],
            "mixed",
        )
        self.assertEqual(mapped_states["relationship-scale-factor"], "strong")

    def test_map_has_only_explicit_relationships_and_sample_is_marked(self) -> None:
        knowledge_map = self._knowledge_map(
            MultiDict(correct_submission(self.content))
        )
        concept_nodes = [
            node for node in knowledge_map["nodes"] if node["kind"] == "concept"
        ]
        self.assertTrue(
            all(
                len(node["evidence"]) >= 2 or node["state"] != "strong"
                for node in concept_nodes
            )
        )
        map_relationships = {
            edge["id"].removeprefix("relationship-")
            for edge in knowledge_map["edges"]
            if edge["kind"] == "relationship"
        }
        self.assertEqual(
            map_relationships,
            {relationship["id"] for relationship in self.content["relationships"]},
        )
        self.assertTrue(illustrative_knowledge_map()["illustrative"])


class AssessmentFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app(
            {
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": "sqlite://",
                "SQLALCHEMY_TRACK_MODIFICATIONS": False,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def test_unavailable_attempt_link_shows_a_branded_recovery_page(self) -> None:
        response = self.client.get("/assessment/results/999999/old-link")

        self.assertEqual(response.status_code, 404)
        page = " ".join(response.get_data(as_text=True).split())
        self.assertIn("We couldn't find that page.", page)
        self.assertIn("a saved assessment attempt may no longer be available", page)
        self.assertIn('href="/assessment"', page)
        self.assertIn('href="/"', page)
        self.assertNotIn("The requested URL was not found", page)

    def test_about_page_separates_research_context_from_proposed_evaluation(self) -> None:
        response = self.client.get("/about")

        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        for section in (
            "The educational problem",
            "Why correctness is not the whole picture",
            "Individual knowledge and knowledge integration",
            "The four-phase assessment framework",
            "How diagnostic interpretations are generated",
            "Why targeted practice is included",
            "Current limitations",
            "Proposed exploratory pilot",
            "What should be studied next",
            "Established research context",
            "Project hypothesis",
            "Implemented prototype",
            "Planned evaluation",
        ):
            self.assertIn(section, page)
        self.assertIn("has not been conducted", page)
        self.assertIn("10.17226/24783", page)
        self.assertIn("10.1037/0033-2909.128.4.612", page)
        self.assertIn('id="privacy"', page)

    def test_four_phases_score_and_review_through_sqlite(self) -> None:
        page = self.client.get("/assessment")
        self.assertEqual(page.status_code, 200)
        catalog_html = page.get_data(as_text=True)
        for subject in ("Mathematics", "Science", "Critical Reasoning"):
            self.assertIn(subject, catalog_html)

        content = load_assessment_definitions()[0]
        page = self.client.get(f"/assessment/{content['slug']}")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        for phase_title in (
            "Concept check",
            "Connection check",
            "Integration challenge",
            "Transfer challenge",
        ):
            self.assertIn(phase_title, html)
        self.assertNotIn("required_groups", html)
        self.assertNotIn("37.5%", html)

        response = self.client.post(
            f"/assessment/{content['slug']}",
            data=MultiDict(correct_submission(content)),
        )
        self.assertEqual(response.status_code, 302)
        results = self.client.get(response.headers["Location"])
        self.assertEqual(results.status_code, 200)
        result_html = results.get_data(as_text=True)
        self.assertIn("Evidence of understanding across the assessed tasks", result_html)
        self.assertIn("data-cytoscape-map", result_html)
        self.assertIn("Read the map as text", result_html)
        self.assertIn("Example answer:", result_html)
        self.assertIn("24 cups of concentrate", result_html)
        self.assertIn("not a diagnosis", result_html.lower())
        self.assertIn("Let's connect the dots.", result_html)
        self.assertIn("Learning evidence", result_html)
        for evidence_card in (
            "Concept Understanding",
            "Connection Recognition",
            "Knowledge Integration",
            "Independent Transfer",
        ):
            self.assertIn(evidence_card, result_html)
        self.assertIn("Try a New Challenge", result_html)
        self.assertIn(
            f"/assessment/{content['slug']}/challenge",
            result_html,
        )

        with self.app.app_context():
            attempt = db.session.scalars(select(Attempt)).one()
            concept_answers = attempt.responses["phases"]["concept"]
            self.assertEqual(concept_answers[0]["question_id"], "math-ratio-concept")
            self.assertEqual(concept_answers[0]["concept_ids"], ["ratio"])
            self.assertTrue(concept_answers[0]["correctness"])
            self.assertTrue(concept_answers[0]["attempted_at"])
            integration = attempt.responses["phases"]["integration"][0]
            self.assertEqual(integration["selected_approach"], "convert-to-total-parts")
            self.assertEqual(integration["final_answer"], content["phases"][2]["tasks"][0]["correct_answer"])
            self.assertIn("ratio", integration["concepts_involved"])
            self.assertTrue(integration["explanation"])
            self.assertEqual(
                attempt.observations["patterns"][0]["id"],
                "consistent-understanding",
            )

        invalid_review = response.headers["Location"].rsplit("/", 1)[0] + "/invalid"
        self.assertEqual(self.client.get(invalid_review).status_code, 404)

    def test_incomplete_attempt_shows_insufficient_evidence_and_is_saved(self) -> None:
        slug = load_assessment_definitions()[0]["slug"]
        response = self.client.post(f"/assessment/{slug}", data={})
        self.assertEqual(response.status_code, 302)
        results = self.client.get(response.headers["Location"])
        self.assertEqual(results.status_code, 200)
        self.assertIn("Not enough evidence yet.", results.get_data(as_text=True))

        with self.app.app_context():
            attempt = db.session.scalars(select(Attempt)).one()
            self.assertEqual(attempt.observations["patterns"], [])
            self.assertIsNone(
                attempt.responses["phases"]["concept"][0]["correctness"]
            )
        self.assertIn("Not enough evidence yet.", results.get_data(as_text=True))
        self.assertNotIn("/assessment/intervention/", results.get_data(as_text=True))

    def test_intervention_is_evidence_gated_and_uses_earliest_supported_pattern(self) -> None:
        self.assertIsNone(intervention_category_for_observations({"patterns": []}))
        self.assertEqual(
            intervention_category_for_observations(
                {
                    "patterns": [
                        {"id": "knowledge-transfer"},
                        {"id": "conceptual-connections"},
                        {"id": "foundational-knowledge"},
                    ]
                }
            ),
            "foundation-repair",
        )

    def test_targeted_intervention_records_hint_support_and_independent_reassessment(self) -> None:
        assessment_content = load_assessment_definitions()[0]
        assessment_form = MultiDict(correct_submission(assessment_content))
        for task in assessment_content["phases"][0]["tasks"]:
            assessment_form.setlist(
                f"response__{task['id']}__text",
                ["not the concept"],
            )
        source_response = self.client.post(
            f"/assessment/{assessment_content['slug']}",
            data=assessment_form,
        )
        self.assertEqual(source_response.status_code, 302)
        source_attempt_id = int(source_response.headers["Location"].split("/")[-2])
        source_token = source_response.headers["Location"].split("/")[-1]
        source_results = self.client.get(source_response.headers["Location"])
        self.assertEqual(source_results.status_code, 200)
        self.assertIn(
            "Practise this skill with guidance",
            source_results.get_data(as_text=True),
        )

        module = load_intervention_definitions()[0]
        intervention = module["categories"]["foundation-repair"]
        first_activity, second_activity = intervention["activities"]
        reassessment = intervention["reassessment"]["task"]
        start_response = self.client.get(
            f"/assessment/intervention/{source_attempt_id}/{source_token}"
        )
        self.assertEqual(start_response.status_code, 302)
        session_url = start_response.headers["Location"]
        intervention_attempt_id = int(session_url.split("/")[-2])
        intervention_token = session_url.split("/")[-1]
        self.assertEqual(
            self.client.get(
                f"/assessment/results/{intervention_attempt_id}/{intervention_token}"
            ).status_code,
            404,
        )
        initial_page = self.client.get(session_url)
        initial_html = initial_page.get_data(as_text=True)
        self.assertEqual(initial_page.status_code, 200)
        self.assertIn("Concepts to revisit", initial_html)
        self.assertNotIn(first_activity["hint"], initial_html)
        self.assertNotIn(first_activity["task"]["correct_answer"], initial_html)
        self.assertNotIn(reassessment["correct_answer"], initial_html)

        locked_form = correct_task_submission(reassessment)
        locked_form.add("action", "submit_reassessment")
        locked_page = self.client.post(session_url, data=locked_form)
        self.assertEqual(locked_page.status_code, 400)
        self.assertIn(
            "Complete each intervention activity",
            locked_page.get_data(as_text=True),
        )

        hint_form = MultiDict(
            [
                (
                    f"response__{first_activity['task']['id']}__text",
                    "I will compare the two numbers.",
                ),
                ("activity_id", first_activity["id"]),
                ("action", "reveal_hint"),
            ]
        )
        hint_response = self.client.post(session_url, data=hint_form)
        self.assertEqual(hint_response.status_code, 302)
        hint_page = self.client.get(hint_response.headers["Location"])
        hint_html = hint_page.get_data(as_text=True)
        self.assertIn(first_activity["hint"], hint_html)
        self.assertIn("I will compare the two numbers.", hint_html)

        first_submission = correct_task_submission(first_activity["task"])
        first_submission.add("activity_id", first_activity["id"])
        first_submission.add("action", "submit_activity")
        first_response = self.client.post(
            hint_response.headers["Location"],
            data=first_submission,
        )
        self.assertEqual(first_response.status_code, 302)

        second_submission = correct_task_submission(second_activity["task"])
        second_submission.add("activity_id", second_activity["id"])
        second_submission.add("action", "submit_activity")
        second_response = self.client.post(
            first_response.headers["Location"],
            data=second_submission,
        )
        self.assertEqual(second_response.status_code, 302)
        practice_page = self.client.get(second_response.headers["Location"])
        practice_html = practice_page.get_data(as_text=True)
        self.assertIn("assisted completion", practice_html)
        self.assertIn("independent completion", practice_html)
        self.assertNotIn(reassessment["correct_answer"], practice_html)

        incomplete_reassessment = self.client.post(
            second_response.headers["Location"],
            data={"action": "submit_reassessment"},
        )
        self.assertEqual(incomplete_reassessment.status_code, 302)
        incomplete_page = self.client.get(incomplete_reassessment.headers["Location"])
        self.assertIn(
            "That response was incomplete",
            incomplete_page.get_data(as_text=True),
        )
        self.assertNotIn(
            reassessment["correct_answer"],
            incomplete_page.get_data(as_text=True),
        )

        reassessment_submission = correct_task_submission(reassessment)
        reassessment_submission.add("action", "submit_reassessment")
        reassessment_response = self.client.post(
            incomplete_reassessment.headers["Location"],
            data=reassessment_submission,
        )
        self.assertEqual(reassessment_response.status_code, 302)
        result_page = self.client.get(reassessment_response.headers["Location"])
        result_html = result_page.get_data(as_text=True)
        self.assertEqual(result_page.status_code, 200)
        self.assertIn("independent response met the key criteria", result_html)
        self.assertIn("Original assessment:", result_html)
        self.assertIn(
            "not evidence that the intervention caused a change",
            result_html,
        )
        self.assertIn(reassessment["correct_answer"], result_html)
        closed_activity_form = correct_task_submission(first_activity["task"])
        closed_activity_form.add("activity_id", first_activity["id"])
        closed_activity_form.add("action", "submit_activity")
        self.assertEqual(
            self.client.post(
                reassessment_response.headers["Location"],
                data=closed_activity_form,
            ).status_code,
            400,
        )

        with self.app.app_context():
            attempts = db.session.scalars(
                select(Attempt).order_by(Attempt.id)
            ).all()
            self.assertEqual(len(attempts), 2)
            original_attempt, intervention_attempt = attempts
            self.assertEqual(
                original_attempt.observations["patterns"][0]["id"],
                "foundational-knowledge",
            )
            self.assertEqual(
                intervention_attempt.responses["attempt_type"],
                "targeted_intervention",
            )
            saved_first = intervention_attempt.responses["activity_states"][
                first_activity["id"]
            ]
            self.assertTrue(saved_first["hint_used"])
            self.assertTrue(saved_first["hint_events"])
            self.assertEqual(
                saved_first["attempts"][-1]["support_level"],
                "assisted",
            )
            saved_second = intervention_attempt.responses["activity_states"][
                second_activity["id"]
            ]
            self.assertFalse(saved_second["attempts"][-1]["hint_used"])
            self.assertEqual(
                intervention_attempt.responses["reassessment"]["support_level"],
                "independent",
            )
            self.assertTrue(
                intervention_attempt.responses["reassessment"]["correctness"]
            )
            self.assertEqual(
                intervention_attempt.observations["source_attempt_id"],
                original_attempt.id,
            )

    def test_each_supported_pattern_renders_its_matching_intervention(self) -> None:
        assessment_content = load_assessment_definitions()[0]
        intervention_module = load_intervention_definitions()[0]
        category_cases = {
            "foundation-repair": (
                "foundational-knowledge",
                "Concepts to revisit",
                "concept",
            ),
            "connection-building": (
                "conceptual-connections",
                "How these concepts connect",
                "connection",
            ),
            "integration-practice": (
                "knowledge-integration",
                "Work through the reasoning",
                "integration",
            ),
            "transfer-practice": (
                "knowledge-transfer",
                "A new context to explore",
                "transfer",
            ),
        }
        for category, (pattern_id, page_heading, phase_id) in category_cases.items():
            form = MultiDict(correct_submission(assessment_content))
            for task in next(
                phase["tasks"]
                for phase in assessment_content["phases"]
                if phase["id"] == phase_id
            ):
                set_incorrect_task_response(form, task)
            evaluated = evaluate_submission(assessment_content, form)
            self.assertIn(
                pattern_id,
                {pattern["id"] for pattern in evaluated["observations"]["patterns"]},
            )
            source_response = self.client.post(
                f"/assessment/{assessment_content['slug']}",
                data=form,
            )
            source_attempt_id = int(source_response.headers["Location"].split("/")[-2])
            source_token = source_response.headers["Location"].split("/")[-1]
            start_response = self.client.get(
                f"/assessment/intervention/{source_attempt_id}/{source_token}"
            )
            self.assertEqual(start_response.status_code, 302, category)
            page = self.client.get(start_response.headers["Location"])
            html = page.get_data(as_text=True)
            self.assertEqual(page.status_code, 200, category)
            self.assertIn(page_heading, html, category)
            self.assertIn("No hints for this check", html, category)
            if category == "transfer-practice":
                self.assertIn("Save your reflection", html)
            selected = intervention_module["categories"][category]
            for task in [
                activity["task"] for activity in selected["activities"]
            ] + [selected["reassessment"]["task"]]:
                if isinstance(task["correct_answer"], str):
                    self.assertNotIn(task["correct_answer"], html, task["id"])

    def test_summary_and_next_step_follow_the_stored_integration_pattern(self) -> None:
        content = load_assessment_definitions()[0]
        form = MultiDict(correct_submission(content))
        for task in content["phases"][2]["tasks"]:
            form.setlist(f"response__{task['id']}__answer", ["an incorrect result"])
        observations = evaluate_submission(content, form)["observations"]

        dashboard = build_results_dashboard(observations)
        recommendation = build_recommendation(observations)
        self.assertIn("combining them in a problem", dashboard["summary"]["message"])
        self.assertIn("0 integration tasks", dashboard["summary"]["evidence"])
        self.assertEqual(
            recommendation["title"],
            "Plan how the ideas work together",
        )
        self.assertIn("integration", recommendation["evidence"])

    def test_incomplete_dashboard_does_not_infer_a_pattern(self) -> None:
        content = load_assessment_definitions()[0]
        observations = evaluate_submission(content, MultiDict())["observations"]
        dashboard = build_results_dashboard(observations)
        recommendation = build_recommendation(observations)
        self.assertIn("Not enough evidence yet", dashboard["summary"]["message"])
        self.assertEqual(dashboard["difficulty"]["patterns"], [])
        self.assertTrue(
            all(
                card["status"] == "Not enough evidence yet"
                for card in dashboard["phase_cards"]
            )
        )
        self.assertEqual(recommendation["title"], "Add one more piece of evidence")

    def test_incomplete_phase_does_not_receive_a_targeted_recommendation(self) -> None:
        content = load_assessment_definitions()[0]
        form = MultiDict(correct_submission(content))
        connection_phase = next(
            phase for phase in content["phases"] if phase["id"] == "connection"
        )
        for task in connection_phase["tasks"][:2]:
            set_incorrect_task_response(form, task)
        unanswered_task = connection_phase["tasks"][2]
        form.setlist(
            f"response__{unanswered_task['id']}__text",
            [""],
        )

        observations = evaluate_submission(content, form)["observations"]
        recommendation = build_recommendation(observations)

        self.assertTrue(observations["minimum_evidence_met"])
        self.assertTrue(observations["evidence_notice"])
        self.assertEqual(observations["patterns"], [])
        self.assertEqual(recommendation["title"], "Add one more piece of evidence")
        self.assertNotIn("connection", recommendation["title"].lower())
        self.assertIn(
            "2 of 3 connection recognition tasks",
            recommendation["evidence"].lower(),
        )
        self.assertIn("not enough evidence yet", recommendation["evidence"].lower())

    def test_follow_up_challenge_is_new_and_persisted_separately(self) -> None:
        content = load_assessment_definitions()[0]
        challenge = get_follow_up_challenge(content["slug"])
        self.assertIsNotNone(challenge)
        assert challenge is not None
        challenge_page = self.client.get(
            f"/assessment/{content['slug']}/challenge"
        )
        self.assertEqual(challenge_page.status_code, 200)
        challenge_html = challenge_page.get_data(as_text=True)
        self.assertIn(challenge["task"]["prompt"], challenge_html)
        self.assertNotIn(challenge["task"]["correct_answer"], challenge_html)

        response = self.client.post(
            f"/assessment/{content['slug']}/challenge",
            data=correct_follow_up_submission(challenge),
        )
        self.assertEqual(response.status_code, 302)
        result_page = self.client.get(response.headers["Location"])
        self.assertEqual(result_page.status_code, 200)
        result_html = result_page.get_data(as_text=True)
        self.assertIn("met the key criteria", result_html)
        self.assertIn("additional response", result_html)
        with self.app.app_context():
            attempt = db.session.scalars(select(Attempt)).one()
            self.assertEqual(
                attempt.responses["attempt_type"],
                "follow_up_challenge",
            )
            self.assertTrue(
                attempt.responses["follow_up_challenge"]["task"]["correctness"]
            )

    def test_incomplete_follow_up_is_saved_without_classification(self) -> None:
        slug = load_assessment_definitions()[0]["slug"]
        response = self.client.post(
            f"/assessment/{slug}/challenge",
            data={},
        )
        result_page = self.client.get(response.headers["Location"])
        self.assertEqual(result_page.status_code, 200)
        self.assertIn("Not enough evidence yet.", result_page.get_data(as_text=True))
        with self.app.app_context():
            attempt = db.session.scalars(select(Attempt)).one()
            stored_task = attempt.responses["follow_up_challenge"]["task"]
            self.assertIsNone(stored_task["correctness"])
            self.assertNotIn("patterns", attempt.observations)

    def test_homepage_map_is_explicitly_illustrative(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Illustrative sample data only", html)
        self.assertIn("No student data", html)
        self.assertIn("Read the map as text", html)

    def test_response_length_is_validated_and_not_stored(self) -> None:
        content = load_assessment_definitions()[0]
        task_id = content["phases"][0]["tasks"][0]["id"]
        response = self.client.post(
            f"/assessment/{content['slug']}",
            data={f"response__{task_id}__text": "a" * 1001},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("1,000 characters or fewer", response.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.session.scalars(select(Attempt)).all(), [])

    def test_each_subject_module_completes_all_four_phases(self) -> None:
        for content in load_assessment_definitions():
            response = self.client.post(
                f"/assessment/{content['slug']}",
                data=MultiDict(correct_submission(content)),
            )
            self.assertEqual(response.status_code, 302, content["subject"])
            result_page = self.client.get(response.headers["Location"])
            self.assertEqual(result_page.status_code, 200, content["subject"])
            self.assertIn(
                "Evidence of understanding across the assessed tasks",
                result_page.get_data(as_text=True),
                content["subject"],
            )
            with self.app.app_context():
                attempt = db.session.scalars(
                    select(Attempt).where(
                        Attempt.responses["assessment_slug"].as_string()
                        == content["slug"]
                    )
                ).one()
                for tasks in attempt.responses["phases"].values():
                    self.assertTrue(
                        all(task["correctness"] is True for task in tasks),
                        content["subject"],
                    )


if __name__ == "__main__":
    unittest.main()

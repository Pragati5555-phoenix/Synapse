import unittest
from typing import TypeAlias

from services.diagnostic_engine import classify_performance


TaskResults: TypeAlias = list[bool | None]


def phase_tasks(
    concept: TaskResults,
    connection: TaskResults,
    integration: TaskResults,
    transfer: TaskResults,
) -> dict[str, list[dict[str, bool | None]]]:
    return {
        "concept": [{"correctness": result} for result in concept],
        "connection": [{"correctness": result} for result in connection],
        "integration": [{"correctness": result} for result in integration],
        "transfer": [{"correctness": result} for result in transfer],
    }


class DiagnosticEngineTests(unittest.TestCase):
    def test_one_incorrect_concept_response_does_not_trigger_a_pattern(self) -> None:
        result = classify_performance(
            phase_tasks(
                [True, True, False],
                [True, True, True],
                [True, True],
                [True, True],
            )
        )
        self.assertNotIn(
            "foundational-knowledge",
            {pattern["id"] for pattern in result["patterns"]},
        )

    def test_foundational_pattern_requires_multiple_missed_tasks(self) -> None:
        one_missed = classify_performance(
            phase_tasks(
                [True, True, False],
                [True, True, True],
                [True, True],
                [True, True],
            )
        )
        two_missed = classify_performance(
            phase_tasks(
                [True, False, False],
                [True, True, True],
                [True, True],
                [True, True],
            )
        )
        one_missed_ids = {pattern["id"] for pattern in one_missed["patterns"]}
        two_missed_ids = {pattern["id"] for pattern in two_missed["patterns"]}
        self.assertNotIn("foundational-knowledge", one_missed_ids)
        self.assertIn("foundational-knowledge", two_missed_ids)

    def test_relationship_integration_and_transfer_patterns_are_distinct(self) -> None:
        connection_result = classify_performance(
            phase_tasks(
                [True, True, False],
                [True, False, False],
                [True, True],
                [True, True],
            )
        )
        integration_result = classify_performance(
            phase_tasks(
                [True, True, False],
                [True, True, True],
                [False, False],
                [True, True],
            )
        )
        transfer_result = classify_performance(
            phase_tasks(
                [False, False, False],
                [True, True, True],
                [True, True],
                [False, False],
            )
        )
        connection_ids = {pattern["id"] for pattern in connection_result["patterns"]}
        integration_ids = {pattern["id"] for pattern in integration_result["patterns"]}
        transfer_ids = {pattern["id"] for pattern in transfer_result["patterns"]}
        self.assertIn("conceptual-connections", connection_ids)
        self.assertIn("knowledge-integration", integration_ids)
        self.assertIn("knowledge-transfer", transfer_ids)
        self.assertIn("foundational-knowledge", transfer_ids)

    def test_incomplete_evidence_uses_required_notice(self) -> None:
        result = classify_performance(
            phase_tasks([True, None], [True], [None], [])
        )
        self.assertEqual(result["evidence_notice"], "Not enough evidence yet.")

    def test_consistently_strong_requires_completed_phases(self) -> None:
        complete = classify_performance(
            phase_tasks(
                [True, True, False],
                [True, True, False],
                [True, True],
                [True, True],
            )
        )
        incomplete = classify_performance(
            phase_tasks(
                [True, True, False],
                [True, True, False],
                [True, True],
                [True, None],
            )
        )
        complete_ids = {pattern["id"] for pattern in complete["patterns"]}
        incomplete_ids = {pattern["id"] for pattern in incomplete["patterns"]}
        self.assertIn("consistent-understanding", complete_ids)
        self.assertNotIn("consistent-understanding", incomplete_ids)


if __name__ == "__main__":
    unittest.main()

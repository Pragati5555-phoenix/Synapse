import json
from pathlib import Path

from services.content_validator import (
    validate_assessments,
    validate_follow_up_challenges,
    validate_interventions,
)


def main() -> int:
    content_path = Path(__file__).resolve().parent / "data" / "assessments.json"
    challenge_path = (
        Path(__file__).resolve().parent / "data" / "follow_up_challenges.json"
    )
    intervention_path = (
        Path(__file__).resolve().parent / "data" / "interventions.json"
    )
    with content_path.open(encoding="utf-8") as data_file:
        definitions = json.load(data_file)
    with challenge_path.open(encoding="utf-8") as data_file:
        challenges = json.load(data_file)
    with intervention_path.open(encoding="utf-8") as data_file:
        interventions = json.load(data_file)

    errors = validate_assessments(definitions) + validate_follow_up_challenges(
        challenges,
        definitions,
    ) + validate_interventions(interventions, definitions, challenges)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    task_count = sum(
        len(phase["tasks"])
        for assessment in definitions
        for phase in assessment["phases"]
    )
    intervention_task_count = sum(
        len(category["activities"]) + 1
        for module in interventions
        for category in module["categories"].values()
    )
    print(
        f"Validated {len(definitions)} subject modules, {task_count} curated "
        f"questions, {len(challenges)} distinct follow-up challenges, and "
        f"{intervention_task_count} intervention tasks."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

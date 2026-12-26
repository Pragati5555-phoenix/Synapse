import os
import secrets
from collections.abc import Mapping
from typing import Any

from flask import Flask, abort, redirect, render_template, request, url_for
from config import Config
from extensions import db
from models import Attempt
from services.assessment_service import (
    build_answer_review,
    evaluate_follow_up_submission,
    evaluate_submission,
    get_follow_up_challenge,
    get_active_assessment,
    get_active_assessments,
    public_assessment,
    public_follow_up_challenge,
    seed_assessments,
)
from services.knowledge_map_service import (
    build_knowledge_map,
    illustrative_knowledge_map,
)
from services.intervention_service import (
    build_intervention_page_data,
    get_intervention,
    intervention_category_for_observations,
    reveal_intervention_hint,
    save_intervention_reflection,
    submit_intervention_activity,
    submit_intervention_reassessment,
)
from services.recommendation_engine import build_recommendation
from services.results_dashboard_service import build_results_dashboard


def create_app(config_class: type[Config] | Mapping[str, Any] = Config) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 32 * 1024
    if isinstance(config_class, Mapping):
        app.config.from_mapping(config_class)
    else:
        app.config.from_object(config_class)
    os.makedirs(app.instance_path, exist_ok=True)
    db.init_app(app)

    @app.errorhandler(404)
    def page_not_found(_error: Exception):
        return render_template("404.html"), 404

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            knowledge_map=illustrative_knowledge_map(),
        )

    @app.get("/about")
    def about():
        return render_template("about.html")

    @app.get("/explore")
    def explore():
        return render_template("explore.html")

    @app.get("/assessment")
    def assessment_catalog():
        return render_template(
            "subjects.html",
            assessments=get_active_assessments(),
        )

    @app.route("/assessment/<string:slug>", methods=["GET", "POST"])
    def assessment(slug: str):
        assessment_record = get_active_assessment(slug)
        if assessment_record is None:
            abort(404)

        if request.method == "GET":
            return render_template(
                "assessment.html",
                assessment=public_assessment(assessment_record.content),
            )

        try:
            submission = evaluate_submission(
                assessment_record.content,
                request.form,
            )
        except ValueError as error:
            return (
                render_template(
                    "assessment.html",
                    assessment=public_assessment(assessment_record.content),
                    error=str(error),
                    submitted=request.form,
                    has_submitted=True,
                ),
                400,
            )

        review_token = secrets.token_urlsafe(32)
        attempt = Attempt()
        attempt.assessment = assessment_record
        attempt.responses = submission["responses"]
        attempt.observations = {
            **submission["observations"],
            "review_token": review_token,
        }
        db.session.add(attempt)
        db.session.commit()
        return redirect(
            url_for(
                "assessment_results",
                attempt_id=attempt.id,
                token=review_token,
            )
        )

    @app.get("/assessment/results/<int:attempt_id>/<token>")
    def assessment_results(attempt_id: int, token: str):
        attempt: Attempt | None = db.session.get(Attempt, attempt_id)
        if attempt is None:
            abort(404)
        stored_token = attempt.observations.get("review_token")
        if (
            attempt.responses.get("attempt_type")
            in {"follow_up_challenge", "targeted_intervention"}
            or not isinstance(stored_token, str)
            or not token.isascii()
            or not secrets.compare_digest(
            stored_token, token
            )
        ):
            abort(404)

        intervention_category = intervention_category_for_observations(
            attempt.observations
        )
        intervention_link = None
        if (
            intervention_category is not None
            and get_intervention(attempt.assessment.slug, intervention_category)
            is not None
        ):
            intervention_link = url_for(
                "start_intervention",
                source_attempt_id=attempt.id,
                token=token,
            )

        return render_template(
            "results.html",
            assessment=attempt.assessment,
            phases=build_answer_review(
                attempt.assessment.content,
                attempt.responses,
            ),
            knowledge_map=build_knowledge_map(
                attempt.assessment.content,
                attempt.responses,
            ),
            dashboard=build_results_dashboard(attempt.observations),
            recommendation=build_recommendation(
                attempt.observations,
            ),
            review_token=token,
            observations={
                key: value
                for key, value in attempt.observations.items()
                if key != "review_token"
            },
            submitted_at=attempt.responses.get("submitted_at"),
            intervention_category=intervention_category,
            intervention_link=intervention_link,
        )

    @app.get(
        "/assessment/intervention/<int:source_attempt_id>/<token>",
    )
    def start_intervention(source_attempt_id: int, token: str):
        source_attempt: Attempt | None = db.session.get(Attempt, source_attempt_id)
        if source_attempt is None:
            abort(404)
        source_token = source_attempt.observations.get("review_token")
        if (
            source_attempt.responses.get("attempt_type")
            in {"follow_up_challenge", "targeted_intervention"}
            or not isinstance(source_token, str)
            or not token.isascii()
            or not secrets.compare_digest(source_token, token)
        ):
            abort(404)
        category = intervention_category_for_observations(
            source_attempt.observations
        )
        intervention = (
            get_intervention(source_attempt.assessment.slug, category)
            if category is not None
            else None
        )
        if intervention is None:
            abort(404)

        session_token = secrets.token_urlsafe(32)
        intervention_attempt = Attempt()
        intervention_attempt.assessment = source_attempt.assessment
        intervention_attempt.responses = {
            "assessment_slug": source_attempt.assessment.slug,
            "attempt_type": "targeted_intervention",
            "source_attempt_id": source_attempt.id,
            "source_token": token,
            "category": category,
            "activity_states": {},
        }
        intervention_attempt.observations = {
            "attempt_type": "targeted_intervention",
            "source_attempt_id": source_attempt.id,
            "category": category,
            "review_token": session_token,
        }
        db.session.add(intervention_attempt)
        db.session.commit()
        return redirect(
            url_for(
                "intervention_session",
                attempt_id=intervention_attempt.id,
                token=session_token,
            )
        )

    @app.route(
        "/assessment/intervention/session/<int:attempt_id>/<token>",
        methods=["GET", "POST"],
    )
    def intervention_session(attempt_id: int, token: str):
        intervention_attempt: Attempt | None = db.session.get(Attempt, attempt_id)
        if intervention_attempt is None:
            abort(404)
        stored_token = intervention_attempt.observations.get("review_token")
        source_attempt_id = intervention_attempt.responses.get("source_attempt_id")
        source_token = intervention_attempt.responses.get("source_token")
        if (
            intervention_attempt.responses.get("attempt_type")
            != "targeted_intervention"
            or not isinstance(stored_token, str)
            or not token.isascii()
            or not secrets.compare_digest(stored_token, token)
            or not isinstance(source_attempt_id, int)
            or not isinstance(source_token, str)
        ):
            abort(404)

        source_attempt: Attempt | None = db.session.get(Attempt, source_attempt_id)
        if source_attempt is None:
            abort(404)
        current_source_token = source_attempt.observations.get("review_token")
        if (
            not isinstance(current_source_token, str)
            or not secrets.compare_digest(current_source_token, source_token)
            or source_attempt.assessment_id != intervention_attempt.assessment_id
        ):
            abort(404)

        category = intervention_attempt.responses.get("category")
        intervention = (
            get_intervention(intervention_attempt.assessment.slug, category)
            if isinstance(category, str)
            else None
        )
        if intervention is None:
            abort(404)

        if request.method == "POST":
            try:
                action = request.form.get("action", "")
                activity_id = request.form.get("activity_id", "")
                if action == "reveal_hint":
                    updated_responses = reveal_intervention_hint(
                        intervention_attempt.responses,
                        intervention,
                        activity_id,
                        request.form,
                    )
                elif action == "submit_activity":
                    updated_responses = submit_intervention_activity(
                        intervention_attempt.responses,
                        intervention,
                        activity_id,
                        request.form,
                    )
                elif action == "submit_reassessment":
                    updated_responses = submit_intervention_reassessment(
                        intervention_attempt.responses,
                        intervention,
                        request.form,
                    )
                elif action == "save_reflection":
                    updated_responses = save_intervention_reflection(
                        intervention_attempt.responses,
                        request.form,
                    )
                else:
                    raise ValueError("Choose an available intervention action.")
            except ValueError as error:
                return (
                    render_template(
                        "intervention.html",
                        assessment=intervention_attempt.assessment,
                        page=build_intervention_page_data(
                            intervention,
                            intervention_attempt.assessment.content,
                            intervention_attempt.responses,
                            source_attempt.observations,
                            source_attempt.responses,
                        ),
                        error=str(error),
                        reflection=intervention_attempt.responses.get(
                            "reflection",
                            {},
                        ).get("text", ""),
                        reassessment_review=intervention["reassessment"]["task"],
                        session_url=url_for(
                            "intervention_session",
                            attempt_id=attempt_id,
                            token=token,
                        ),
                        source_url=url_for(
                            "assessment_results",
                            attempt_id=source_attempt.id,
                            token=source_token,
                        ),
                    ),
                    400,
                )
            intervention_attempt.responses = updated_responses
            db.session.commit()
            return redirect(
                url_for(
                    "intervention_session",
                    attempt_id=attempt_id,
                    token=token,
                )
            )

        return render_template(
            "intervention.html",
            assessment=intervention_attempt.assessment,
            page=build_intervention_page_data(
                intervention,
                intervention_attempt.assessment.content,
                intervention_attempt.responses,
                source_attempt.observations,
                source_attempt.responses,
            ),
            reflection=intervention_attempt.responses.get("reflection", {}).get(
                "text",
                "",
            ),
            reassessment_review=intervention["reassessment"]["task"],
            session_url=url_for(
                "intervention_session",
                attempt_id=attempt_id,
                token=token,
            ),
            source_url=url_for(
                "assessment_results",
                attempt_id=source_attempt.id,
                token=source_token,
            ),
        )

    @app.route(
        "/assessment/<string:slug>/challenge",
        methods=["GET", "POST"],
    )
    def follow_up_challenge(slug: str):
        assessment_record = get_active_assessment(slug)
        challenge = get_follow_up_challenge(slug)
        if assessment_record is None or challenge is None:
            abort(404)

        public_challenge = public_follow_up_challenge(challenge)
        if request.method == "GET":
            return render_template(
                "follow_up_challenge.html",
                challenge=public_challenge,
            )

        try:
            submission = evaluate_follow_up_submission(
                challenge,
                request.form,
            )
        except ValueError as error:
            return (
                render_template(
                    "follow_up_challenge.html",
                    challenge=public_challenge,
                    error=str(error),
                    submitted=request.form,
                ),
                400,
            )

        review_token = secrets.token_urlsafe(32)
        attempt = Attempt()
        attempt.assessment = assessment_record
        attempt.responses = {
            "assessment_slug": slug,
            "attempt_type": "follow_up_challenge",
            "submitted_at": submission["submitted_at"],
            "follow_up_challenge": submission,
        }
        attempt.observations = {
            "attempt_type": "follow_up_challenge",
            "review_token": review_token,
        }
        db.session.add(attempt)
        db.session.commit()
        return redirect(
            url_for(
                "follow_up_results",
                attempt_id=attempt.id,
                token=review_token,
            )
        )

    @app.get("/assessment/challenge-results/<int:attempt_id>/<token>")
    def follow_up_results(attempt_id: int, token: str):
        attempt: Attempt | None = db.session.get(Attempt, attempt_id)
        if attempt is None:
            abort(404)
        stored_token = attempt.observations.get("review_token")
        if (
            attempt.responses.get("attempt_type") != "follow_up_challenge"
            or not isinstance(stored_token, str)
            or not token.isascii()
            or not secrets.compare_digest(stored_token, token)
        ):
            abort(404)

        stored_challenge = attempt.responses.get("follow_up_challenge", {})
        challenge = get_follow_up_challenge(attempt.assessment.slug)
        if (
            challenge is None
            or stored_challenge.get("challenge_id") != challenge["id"]
        ):
            abort(404)
        stored_task = stored_challenge.get("task", {})
        approach_labels = {
            approach["id"]: approach["text"]
            for approach in challenge["task"]["approaches"]
        }
        student_response = stored_task.get("student_response", {})
        return render_template(
            "follow_up_results.html",
            assessment=attempt.assessment,
            challenge=challenge,
            question={
                "correctness": stored_task.get("correctness"),
                "approach": approach_labels.get(
                    student_response.get("selected_approach", ""),
                    "Not answered",
                ),
                "answer": student_response.get("final_answer") or "Not answered",
                "explanation": student_response.get("explanation") or "Not answered",
            },
        )

    with app.app_context():
        db.create_all()
        seed_assessments()

    return app


app = create_app()


if __name__ == "__main__":
    app.run()

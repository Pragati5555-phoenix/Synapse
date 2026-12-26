# SYNAPSE

SYNAPSE is an educational research prototype for exploring how learners
understand concepts, recognize relationships, integrate ideas, and apply them
to unfamiliar problems. Its observations are provisional and are not medical
or psychological diagnoses.

## Educational problem

Correct answers to isolated questions may not show whether a learner can
recognize relationships among ideas, combine them to solve a problem, or apply
them in an unfamiliar context. SYNAPSE explores whether separate, structured
tasks can make those differences more visible. This is a project hypothesis,
not a validated diagnostic claim.

## Features

- Curated mathematics, science, and critical-reasoning assessments.
- Four task phases: concept understanding, relationship recognition,
  integration, and transfer.
- SQLite storage for submitted answers, scoring evidence, and timestamps.
- Token-protected answer review, evidence-based result summaries, and an
  accessible text alternative to the interactive knowledge map.
- Evidence-gated practice activities with optional hints, recorded assistance,
  and a separate independent reassessment.
- A distinct follow-up problem for each subject and a content-validation
  command.

## Technology stack

- Python 3.10+, Flask, Flask-SQLAlchemy, SQLAlchemy, and SQLite.
- Jinja templates, semantic HTML, custom CSS, and vanilla JavaScript.
- Cytoscape.js 3.31.0 for the interactive knowledge map, loaded from jsDelivr;
  the text-based map remains available if the diagram library cannot load.
- No paid AI service or runtime AI integration.

## Requirements

- Python 3.10+
- Flask and Flask-SQLAlchemy (installed from `requirements.txt`)

## Installation and running

From the project directory, create and activate a virtual environment, install
dependencies, and start the Flask development server:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5000/> in a browser. The SQLite database is created
automatically at `instance/synapse.db` when the application starts.
The development server is intended for local demonstration, not production
deployment.

## Foundation

- `app.py` provides the Flask application factory, a three-subject assessment
  catalog, subject-specific assessment routes, and token-protected answer review.
- `config.py` configures SQLite; set `DATABASE_URL` to override the default.
- `extensions.py` initializes Flask-SQLAlchemy.
- `models/` defines assessment content metadata and persisted attempt responses
  and observations.
- `data/assessments.json` keeps curated mathematics, science, and critical
  reasoning questions, answer explanations, transfer contexts, and scoring
  rubrics separate from application logic.
- `data/follow_up_challenges.json` contains one distinct, comparable,
  subject-specific application challenge for a later response.
- `data/interventions.json` contains subject-specific activities, optional
  hints, guided explanations, scoring rubrics, and separate independent
  reassessment tasks for each evidence-supported intervention category.
- `services/assessment_service.py` scores the different task types and builds
  answer reviews; `services/diagnostic_engine.py` applies documented,
  conservative phase-pattern rules; `services/results_dashboard_service.py`
  assembles the evidence cards, and `services/recommendation_engine.py` chooses
  a focused next activity from the stored observations.
- `services/knowledge_map_service.py` builds the result map from persisted
  responses and explicit question-to-relationship scoring mappings. Unrelated
  concept, integration, and transfer errors do not change relationship
  evidence. The homepage map is static illustrative sample data, not a student
  result; both maps have a text alternative.
- `services/intervention_service.py` selects practice only when the original
  stored evidence supports a provisional pattern. It records hint events,
  assisted or independent practice attempts, reflections, and the separate
  no-hint reassessment in a new SQLite attempt; the original assessment is
  never modified.
- `services/content_validator.py` checks the question schema, unique IDs,
  required concepts, phase counts, scoring keys, and transfer-task differences.
- `templates/` contains the shared Jinja layout, homepage, subject catalog,
  About/Research page, reusable assessment task macro, assessment page,
  results dashboard, separate follow-up challenge and response-review pages,
  and the branded not-found recovery page.
- `static/css/style.css` contains the responsive visual system and accessibility
  states; `static/js/` powers the responsive menu, assessment phase feedback,
  answer-selection feedback, saving states, and interactive concept map.

All three curated four-phase assessments work without AI services. Automated
written-response checks use explicit phrase groups and are intentionally
limited. The questions and rubrics have not been expert-validated; result
patterns are provisional observations, not diagnoses.

The results dashboard displays task counts and documented evidence states,
not mastery percentages. Its recommended practice is tied to the stored
provisional pattern or, when evidence is incomplete, clearly identifies what
additional responses would contribute. A follow-up challenge uses a distinct
curated problem, saves its response as a separate attempt, and does not revise
the original result or claim improvement from one response.

When evidence supports a possible foundational, connection, integration, or
transfer pattern, the results page offers the corresponding targeted practice.
If the evidence is incomplete or no relevant pattern is present, no category is
assigned. Practice hints are only shown after a student asks for one, and each
activity response records whether that hint was used. The independent
reassessment becomes available after the practice activities have been
attempted and never offers a hint. Its observed response is compared with the
stored phase evidence in neutral language; the comparison does not attribute
any difference to the intervention.

Map evidence uses discrete states rather than percentages. Fewer than two
answered mapped tasks is labeled “Needs further assessment”; with sufficient
evidence, all mapped criteria met is “Strong evidence,” a mix is “Mixed
evidence,” and none met is “Needs further assessment.” A single correct
concept-check response is not presented as strong evidence.

The assessment catalog is available at `/assessment`; each module is available
from its subject card. Existing attempts remain stored in SQLite and their
token-protected review pages remain available.

### Validate assessment content

Run the content validator after editing the curated JSON:

```powershell
python validate_assessments.py
```

The validator checks intervention coverage for every subject and category,
question IDs and concept references, optional hints, distinct reassessment
tasks, required category content, and meaningful transfer contexts. Tests also
run every curated intervention sample answer through the scoring engine.

The validator requires 3 concept questions, 3 connection questions, 2
integration questions, and 2 transfer questions per module. These counts match
the documented diagnostic thresholds and the scoring engine. Transfer prompts
must use distinct contexts, include a rationale, and differ textually from
their paired integration prompts.

### Diagnostic thresholds

- A possible foundational-knowledge pattern requires all three concept tasks
  answered, with at most one meeting its criteria.
- A possible connection pattern requires at least two of three concept tasks
  met, and all three connection tasks answered with at most one met.
- A possible integration pattern requires at least two of three concept tasks
  and two of three connection tasks met, plus both integration tasks answered
  with neither met.
- A possible transfer pattern requires both integration tasks met and both
  transfer tasks answered with neither met.
- Broad evidence across the assessment requires all tasks answered, at least
  two of three concept and connection tasks met, and both integration and
  transfer tasks met.

Rules are evaluated independently and may produce more than one provisional
pattern. Any unanswered task displays “Not enough evidence yet.” No pattern is
based on one incorrect response.

## Limitations

- The assessment sets are small and provide limited evidence about a learner.
- Written responses are checked with explicit keyword/phrase criteria; these
  checks cannot reliably judge nuanced reasoning or every valid answer.
- Assessment content, rubrics, and diagnostic thresholds have not been
  expert-validated. A provisional pattern can be incorrect and is not a
  diagnosis.
- Performance can vary for many reasons, including context, prior experience,
  language, and the specific task.
- Changes between two tasks do not establish that an intervention caused a
  change; an appropriate study design would be needed.
- This prototype has no authentication or production-grade privacy controls.
  Submitted responses are stored in the local SQLite database; use synthetic
  data for public demonstrations.

## Future improvements

Planned work—not yet completed—includes educator review of the content and
rubrics, broader comparable task sets, evaluation of written-response scoring
reliability, and an appropriately consented exploratory pilot. Any pilot
should report uncertainty and avoid causal claims unsupported by its design.

## AI usage disclosure

An AI coding assistant assisted with software and documentation development.
The running application does not call an AI model or external AI service.
Assessment questions, explanations, and scoring criteria are stored as
curated JSON, and scoring is deterministic.

## Tests

Run the scoring, assessment-flow, and content-validation tests with:

```powershell
python -m unittest discover -s tests
```

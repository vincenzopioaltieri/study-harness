---
name: study-session
description: >-
  Use when a learner starts a study session, asks to learn a new or weak
  course topic, wants diagnostic probing or guided practice, or submits text,
  LaTeX, or handwritten photo solutions without requesting pure due-queue review.
---

# Study Session Workflow

Run an exam-aligned university study session grounded in `courses/<slug>/EXAMRULES.md`, `kb/`, `student/`, and `schedule.py`.

## Workflow

### 1. Daily Startup & Topic Selection

1. Read `courses/<slug>/EXAMRULES.md`.
2. Run:
   ```bash
   python3 scripts/student.py status --course <slug>
   python3 scripts/schedule.py recommend --course <slug> --limit 5
   ```
3. Present a compact 3-line summary:
   - **Exam countdown**: next exam date and days remaining.
   - **Course readiness**: `course_exam_readiness` and tier distribution (`mastered`/`proficient`/`developing`/`emerging`/`unseen`).
   - **Top 3–5 recommended items**: `concept_id`, `due_status`, `mastery_tier`, `active_misconceptions`, and `recommended_modality` (run `python3 scripts/schedule.py explain --course <slug> --concept <id>` if the learner asks why a topic ranks high or was capped).
4. Ask the learner (via `ask_question` or direct prompt) whether to start item #1 or pick another topic.

Done when the learner confirms the target concept or goal.

### 2. Inspect Concept & Select Pedagogical Phase

Load [references/pedagogy-modes.md](references/pedagogy-modes.md) and inspect the target concept:
```bash
python3 scripts/kb.py show --course <slug> --concept <id>
```
(Use `python3 scripts/kb.py search --course <slug> --query "<topic>" --limit 5` if the learner named a topic rather than an ID.)

Select the phase from `student/state.json` and the learner's goal:
- **Prober**: target is `unseen` or `emerging` and baseline understanding is unknown (skip concepts already `proficient` or `mastered`).
- **Planner**: target has prerequisites or spans multiple concepts -> build a minimal Mermaid prerequisite DAG, validate it via `python3 scripts/kb.py validate-dag --course <slug> --stdin`, and confirm the plan before teaching.
- **Teacher (`predict -> teach -> check`)**: teaching an active DAG node one reasoning step per turn.
- **Practitioner (`R0–R5`)**: strengthening recall, proofs, computation, application, or transfer on a taught concept.

Done when the active phase and current concept/modality are selected.

### 3. Pre-Commit Rubric, Evaluate Submission & Log

Load [references/assessment-rubric.md](references/assessment-rubric.md) before grading any response:

1. For any `fsrs_eligible: true` check (`teach_check`, `practice`, `review`), run `python3 scripts/student.py commit-rubric --course <slug> --stdin` **before** grading or revealing feedback.
2. Pose **one** step or question in the target modality and invite an optional 4-level confidence tag (`idk | low | medium | high`).
3. Accept text, LaTeX, or handwritten photos directly in chat:
   - Inspect image paths via `read_file` and record `submission_ref` (e.g., `"handwritten_photo:note_01.jpg"`).
   - Ask the learner to clarify any smudged or clipped symbol before penalizing it.
4. Evaluate strictly against the committed rubric and `EXAMRULES.md`. Escalate one `R0–R5` hint rung per turn during practice and pause after concluding.
5. Persist every diagnostic or graded event via:
   ```bash
   python3 scripts/student.py log-assessment --course <slug> --stdin
   ```
6. Reply with concise diagnostic feedback and the exact 1-line `receipt` returned by `student.py`.

Done when the assessment is persisted and its receipt is shown.

### 4. Overrides & Session Wrap-Up

1. If the learner disputes a grade, hint rung, or misconception, immediately run:
   ```bash
   python3 scripts/student.py log-override --course <slug> --stdin
   ```
   and show the updated 1-line `receipt`.
2. At session end, run `python3 scripts/student.py status --course <slug>` and report the readiness change and next scheduled review dates.

Done when final status is reported and any pending disputes are logged.

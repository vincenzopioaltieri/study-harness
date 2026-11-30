---
name: review-queue
description: >-
  Use when a learner asks to review due FSRS items, drill weak or overdue
  concepts, clear their review queue, or run targeted exam-deadline revision.
---

# Prioritized FSRS-6 Review Queue Workflow

Run a focused spaced-repetition review session driven by `scripts/schedule.py` and `scripts/student.py`. Follow the scheduler's intervals and modality rotation rather than overriding schedules in prose.

## Workflow

### 1. Load Queue & Capture Baseline

1. Read `courses/<slug>/EXAMRULES.md`.
2. Run:
   ```bash
   python3 scripts/student.py status --course <slug>
   python3 scripts/schedule.py recommend --course <slug> --limit 10
   python3 scripts/student.py dashboard --course <slug> --out <artifact_dir>/course_dashboard.html
   ```
   Surface `<artifact_dir>/course_dashboard.html` as a standalone side-pane artifact (`UserFacing: true`) so the learner can inspect due items, skill tree status, and forgetting curves visually.
3. Record baseline `course_exam_readiness` and present using human concept `title`s (no raw slug dumps):
   - Exam countdown (`next_exam`, `days_to_exam`) and baseline readiness.
   - Prioritized queue showing concept `title`, due status, `mastery_tier`, `recommended_modality`, `interval_capped_reason`, and active misconceptions.
   - If the learner asks why a concept is prioritized or interval-capped, run `python3 scripts/schedule.py explain --course <slug> --concept <id>`.
4. Use `ask_question` to confirm starting item #1, picking a batch size, or focusing on active misconceptions.

Done when baseline status is recorded and the queue is presented.

### 2. Modality-Rotated Review Loop

Work through queued concepts **one prompt per turn**:

1. Inspect the active concept's KB material:
   ```bash
   python3 scripts/kb.py show --course <slug> --concept <id>
   ```
2. Target the scheduler's `recommended_modality` and explicitly probe any `active_misconceptions` (varying the prompt from the last check so recall is genuine).
3. Consult [../study-session/references/assessment-rubric.md](../study-session/references/assessment-rubric.md) for scoring/invariants and [../study-session/references/pedagogy-modes.md](../study-session/references/pedagogy-modes.md) if `R0–R5` hints are needed.
4. Pre-commit the grading rubric before posing/evaluating:
   ```bash
   python3 scripts/student.py commit-rubric --course <slug> --stdin
   ```
5. Pose **one** modality-matched prompt using the concept's human `title`, and invite an optional 4-level confidence tag (`high | medium | low | idk`) or hint request (`R1..R5`) via clickable `ask_question` choices when helpful. Accept text, LaTeX, or handwritten photo (`read_file` + `submission_ref`).
6. Grade strictly against the committed rubric, log with `"mode": "review"` and `"fsrs_eligible": true`:
   ```bash
   python3 scripts/student.py log-assessment --course <slug> --stdin
   ```
7. Show concise diagnostic feedback and the exact 1-line `receipt` returned by `student.py`. Reserve compact `<agent-embed>` Milestone Cards (`< 500px`, via `generative_ui`) strictly for tier level-ups or `2/2` misconception resolutions — never on routine turns.
   - If the learner disputes the grade, hint rung, or misconception, immediately run `python3 scripts/student.py log-override --course <slug> --stdin` and echo the updated receipt.
   - After any `R4`/`R5` conclusion, pause briefly before advancing to the next concept.

Done when the learner finishes the planned review batch or ends the session.

### 3. Post-Session Readiness Delta

1. Run:
   ```bash
   python3 scripts/student.py status --course <slug>
   python3 scripts/schedule.py recommend --course <slug> --limit 5
   python3 scripts/student.py dashboard --course <slug> --out <artifact_dir>/course_dashboard.html
   ```
2. Report the `course_exam_readiness` delta versus Step 1 baseline, misconceptions resolved or still active, updated next due dates, and the refreshed Course Hub (optionally with a compact `< 500px` summary card).

Done when the post-session summary is presented.

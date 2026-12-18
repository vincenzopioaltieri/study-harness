---
name: study-session
description: >-
  Use when a learner starts a study session, asks to learn a new or weak
  course topic, wants diagnostic probing or guided practice, or submits text,
  LaTeX, or handwritten photo solutions without requesting pure due-queue review.
---

# Study Session Workflow

Run an exam-aligned university study session grounded in `courses/<slug>/EXAMRULES.md`, `kb/`, `student/`, and `schedule.py`. Ensure [`.agents/rules/tutor-core.md`](../../rules/tutor-core.md) is loaded in context (use `python3` on Linux/macOS or `python` on Windows, and prefer `--input <utf8_json_file>` on Windows PowerShell / `cmd.exe`).

## Workflow

### 1. Daily Startup & Topic Selection

1. Read `courses/<slug>/EXAMRULES.md`.
2. Run:
   ```bash
   python3 scripts/student.py status --course <slug>
   python3 scripts/schedule.py recommend --course <slug> --limit 5
   python3 scripts/student.py dashboard --course <slug> --out <dashboard_out_path>
   ```
   - In **Antigravity**, write `<artifact_dir>/course_dashboard.html` and surface it as a standalone side-pane artifact (`UserFacing: true`).
   - In **CLI / TUI harnesses** (Codex, Claude Code, OpenCode, Pi), write `courses/<slug>/course_dashboard.html` and mention its local path (add `--open` if the learner wants it opened in their browser).
3. Present a compact 3-line summary using human concept `title`s (avoid dumping raw JSON or raw slugs in prose):
   - **Exam countdown**: next exam date and days remaining.
   - **Course readiness**: `course_exam_readiness` and tier distribution (`mastered`/`proficient`/`developing`/`emerging`/`unseen`).
   - **Top 3–5 recommended items**: concept `title`, due status, `mastery_tier`, active misconceptions, and `recommended_modality` (run `python3 scripts/schedule.py explain --course <slug> --concept <id>` if the learner asks why a topic ranks high or was capped).
4. Offer low-friction topic selection via your harness's structured choice tool (`ask_question` / `AskUserQuestion` / `question`) if available, or a numbered list (`1..N`) in terminal chat (recommended item #1 first, plus top alternatives) so the learner never needs to type raw concept IDs.

Done when the learner confirms the target concept or goal.

### 2. Inspect Concept & Select Pedagogical Phase

Load [`.agents/skills/study-session/references/pedagogy-modes.md`](references/pedagogy-modes.md) and inspect the target concept:
```bash
python3 scripts/kb.py show --course <slug> --concept <id>
```
(Use `python3 scripts/kb.py search --course <slug> --query "<topic>" --limit 5` if the learner named a topic rather than an ID.)

Select the phase from `student/state.json` and the learner's goal:
- **Prober**: target is `unseen` or `emerging` and baseline understanding is unknown (skip concepts already `proficient` or `mastered`).
- **Planner**: target has prerequisites or spans multiple concepts -> build a minimal Mermaid prerequisite DAG, validate it via `python3 scripts/kb.py validate-dag --course <slug>` (`--stdin` or `--input <file>`), and confirm the plan before teaching.
- **Teacher (`predict -> teach -> check`)**: teaching an active DAG node one reasoning step per turn.
- **Practitioner (`R0–R5`)**: strengthening recall, proofs, computation, application, or transfer on a taught concept.

Done when the active phase and current concept/modality are selected.

### 3. Pre-Commit Rubric, Evaluate Submission & Log

Load [`.agents/skills/study-session/references/assessment-rubric.md`](references/assessment-rubric.md) before grading any response:

1. For any `fsrs_eligible: true` check (`teach_check`, `practice`, `review`), run `python3 scripts/student.py commit-rubric --course <slug>` (`--stdin` or `--input <file>`) **before** grading or revealing feedback.
2. Pose **one** step or question in the target modality using the concept's human `title`. Invite an optional 4-level confidence tag (`high | medium | low | idk`) or hint request (`R1..R5`) via your structured choice tool or brief inline tags so the learner stays focused on reasoning.
   - During **Teacher** mode, use a compact inline `<agent-embed>` widget (`< 500px`, `bg-transparent` card via `generative_ui`) **only** when running in a harness supporting `generative_ui` (Antigravity) and a visual genuinely clarifies the concept; in terminal/Markdown harnesses, use Mermaid or concise Markdown tables instead (never dump raw `<agent-embed>` HTML).
3. Accept text, LaTeX, or handwritten photos directly in chat:
   - Inspect image paths via your harness's multimodal file/image reader (`read_file` / `Read` / vision attachment) and record `submission_ref` (e.g., `"handwritten_photo:note_01.jpg"`).
   - Ask the learner to clarify any smudged or clipped symbol before penalizing it.
4. Evaluate strictly against the committed rubric and `EXAMRULES.md`. Escalate one `R0–R5` hint rung per turn during practice and pause after concluding.
5. Persist every diagnostic or graded event via `--stdin` or `--input <file>`:
   ```bash
   python3 scripts/student.py log-assessment --course <slug> --stdin
   ```
6. Reply with concise diagnostic feedback and the exact 1-line `receipt` returned by `student.py`. If the event unlocks a new mastery tier or clears an active misconception (`2/2` clean passes) in a `generative_ui`-capable harness, you may embed a compact `< 500px` Milestone Card (`<agent-embed>`) alongside the canonical receipt.

Done when the assessment is persisted and its receipt is shown.

### 4. Overrides & Session Wrap-Up

1. If the learner disputes a grade, hint rung, or misconception, immediately run `python3 scripts/student.py log-override --course <slug>` (`--stdin` or `--input <file>`) and show the updated 1-line `receipt`.
2. At session end, run:
   ```bash
   python3 scripts/student.py status --course <slug>
   python3 scripts/student.py dashboard --course <slug> --out <dashboard_out_path>
   ```
   and report the readiness change, updated next review dates, and refreshed Course Hub.

Done when final status is reported and any pending disputes are logged.

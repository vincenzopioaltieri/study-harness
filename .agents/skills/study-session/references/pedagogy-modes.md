# Pedagogical Modes, Hint Ladder & Assessment Modalities

Reference consulted during `study-session` (and during `R0–R5` hints in `review-queue`).

## 1. Phase Playbooks

### Prober (Diagnostic Bracketing)
- Skip concepts already `proficient` or `mastered` in `student/state.json`.
- For `unseen` or `emerging` targets, ask 1–2 short diagnostic questions to bracket what the learner already knows versus where gaps start.
- Do not lecture during probing.
- Log each diagnostic check with `"mode": "probe"`, `"fsrs_eligible": false`, and `"rubric_commit_id": null`.

### Planner (Validated Prerequisite DAG)
- Construct the minimal prerequisite DAG from known foundations up to the exam target, respecting `EXAMRULES.md` `rigor_level`.
- Express the plan as a Mermaid flowchart using concept IDs (`A --> B` or `A[Label] --> B[Label]`) and validate acyclicity before presenting (`python` on Windows, `--input .scratch/dag.tmp-md` on PowerShell / `cmd.exe`):
  ```bash
  python3 scripts/kb.py validate-dag --course <slug> --stdin
  ```
- Confirm the validated plan with the learner before starting the first node.

### Teacher (`predict -> teach -> check`)
Advance one reasoning step per turn across three stages:
1. **Predict** (`"mode": "teach_predict"`, `"fsrs_eligible": false`, `"rubric_commit_id": null`): Ask the learner to predict the next derivation step, hypothesis requirement, or failure mode.
2. **Teach**: Present a motivated explanation or derivation aligned with professor KB propositions/chains and `EXAMRULES.md`. Prefix any material outside professor notes with `[External context]`.
3. **Check** (`"mode": "teach_check"`, `"fsrs_eligible": true`): Commit a rubric via `student.py commit-rubric`, pose 1 check + optional confidence, grade, and log via `student.py log-assessment`.

### Practitioner (`R0–R5` Hint Ladder & Post-Conclude Pause)
- Run graded practice (`"mode": "practice"`, `"fsrs_eligible": true`) using committed rubrics and past-exam/KB problems where available.
- Escalate hints strictly one rung per turn when the learner stalls:

| Rung | Intervention Level | Guidance Scope |
|---|---|---|
| `R0` | Unassisted | Zero hints; learner solves independently. |
| `R1` | Metacognitive nudge | Prompt to re-check hypotheses, dimensions, signs, or edge cases without naming a theorem. |
| `R2` | Conceptual cue | Name the relevant concept, invariant, or high-level strategy. |
| `R3` | Structural scaffold | Provide the first missing sub-step or key governing equation. |
| `R4` | Worked parallel / partial step | Show the bottleneck step or an isomorphic mini-example; leave final completion to the learner. |
| `R5` | Full worked solution | Reveal the complete solution cleanly, diagnose `miss_class`, and schedule an isomorphic follow-up later. |

- **Post-conclude pause**: Never finish on frustration, and always pause after concluding a problem so the learner can read the diagnosis and worked steps before moving to the next exercise.

## 2. Six Assessment Modalities

| Modality | Target Skill | Grading Anchor (`EXAMRULES.md`-Aligned) |
|---|---|---|
| `recall` | Definitions, hypotheses, theorem statements, formulas | Exact quantifiers, domains, and all required hypotheses present. |
| `explanation` | Conceptual intuition, causal mechanisms, contrasts | Accurate causal chain with no hand-waving or hidden assumptions. |
| `derivation` | Multi-step mathematical proof or formal derivation | Every logical step justified; hypotheses verified before applying theorems. |
| `problem_solving` | Numerical computation, algorithm trace, past-exam exercise | Valid method choice, sound intermediate steps, accurate final result. |
| `application` | Applying theory/algorithms to concrete data or lab cases | Correct setup, edge-case handling, complexity or stability awareness. |
| `transfer` | Perturbed constraints, novel edge cases, counterexamples | Adapts principles unassisted when standard assumptions break. |

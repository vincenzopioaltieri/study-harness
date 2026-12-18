# Assessment Grading Rubric & Student CLI Payloads

Reference consulted when committing rubrics, grading submissions (text, LaTeX, or handwritten photos), logging assessments, or applying overrides.

## 1. Scoring Scales & Enums

- **`quality` (`0..4`)**:
  - `4`: Complete, rigorous, error-free under `EXAMRULES.md` (requires `miss_class == "none"` and `hint_rung in {"R0", "R1"}`).
  - `3`: Substantially correct with minor slip or `R1` nudge (`miss_class != "structural"`).
  - `2`: Partial progress or required `R2`/`R3` conceptual/structural scaffolding (`hint_rung != "R5"`).
  - `1`: Major conceptual/execution breakdown or heavy `R4`/`R5` scaffolding.
  - `0`: Blank, refused, or completely wrong.
- **`hint_rung`**: `"R0"` (`1.00`), `"R1"` (`0.90`), `"R2"` (`0.75`), `"R3"` (`0.55`), `"R4"` (`0.35`), `"R5"` (`0.10`).
- **`confidence`** (optional, nullable): `"idk"` | `"low"` | `"medium"` | `"high"` | `null`.
- **`miss_class`**:
  - `"none"`: No error.
  - `"cue"`: Forgot definition/formula/trigger until cued.
  - `"discrimination"`: Confused two related concepts, methods, or theorems.
  - `"execution"`: Right plan, wrong algebra/algorithmic step.
  - `"careless"`: Minor sign, notation, or arithmetic slip caught immediately.
  - `"structural"`: Fundamental conceptual error, invalid proof logic, or violated theorem hypothesis.
- **`misconception_tags`**: Short stable snake-case tags (e.g., `"wrong_inequality_direction_for_Ax"`). Reuse existing active tag names from `student/state.json` when the same misconception recurs.

## 2. Handwritten Photo Grading Protocol

- Inspect the submitted image via your harness's multimodal file/image reader (`read_file` / `Read` / vision attachment) when a file path or attachment is provided.
- Record `"submission_ref": "handwritten_photo:<filename_or_label>"`.
- Verify every line carefully; if any subscript, exponent, or line is illegible or clipped, ask the learner to confirm what they wrote before deducting credit.

## 3. Hard Validation Invariants (`scripts/student.py`)

Both `log-assessment` and merged post-patch `log-override` records must satisfy:
- `fsrs_eligible == true`: requires a committed `rubric_commit_id` for the same `concept_id` with `rubric.timestamp <= assessment.timestamp`.
- `mode in {"probe", "teach_predict"}`: requires `fsrs_eligible == false`; `rubric_commit_id` may be `null`.
- `hint_rung == "R5"` forbids `quality >= 2`.
- `hint_rung in {"R2", "R3", "R4"}` forbids `quality == 4`.
- `miss_class == "structural"` forbids `quality >= 3`.
- `quality == 4` requires `miss_class == "none"` AND `hint_rung in {"R0", "R1"}`.

## 4. Exact CLI Payloads (`scripts/student.py`)

*(Pass payloads via `--stdin` in POSIX shells, or write `.scratch/<name>.tmp-json`, pass `--input .scratch/<name>.tmp-json`, and delete the temp file on Windows PowerShell / `cmd.exe`.)*

### Pre-Commit Rubric (`student.py commit-rubric --course <slug> --stdin | --input <file>`)

```json
{
  "concept_id": "c_condition_number",
  "modality": "derivation",
  "problem_id": null,
  "prompt_summary": "Derive the relative forward error bound for RHS perturbation db in Ax=b.",
  "expected_criteria": [
    "Start from A(x+dx)=b+db -> dx = A^-1 db",
    "Apply submultiplicativity ||dx|| <= ||A^-1|| ||db||",
    "Use ||b|| <= ||A|| ||x|| to bound 1/||x||",
    "Combine into ||dx||/||x|| <= kappa(A) ||db||/||b|| with A nonsingular stated"
  ],
  "common_traps": [
    "Inverting ||b|| <= ||A|| ||x|| in the wrong direction",
    "Omitting nonsingularity assumption on A"
  ]
}
```

### Log Graded Assessment (`student.py log-assessment --course <slug> --stdin`)

```json
{
  "concept_id": "c_condition_number",
  "prop_ids": ["p_4c89e1a03f12"],
  "problem_id": null,
  "mode": "teach_check",
  "modality": "derivation",
  "rubric_commit_id": "rub_019a2f0011c3",
  "quality": 2,
  "hint_rung": "R2",
  "confidence": "high",
  "miss_class": "execution",
  "misconception_tags": ["wrong_inequality_direction_for_Ax"],
  "submission_ref": "handwritten_photo:note_cond_01.jpg",
  "evidence_summary": "Derived dx = A^-1 db cleanly, then inverted ||b|| <= ||A|| ||x|| before R2 cue.",
  "fsrs_eligible": true
}
```

*(For `"mode": "probe"` or `"teach_predict"`, set `"rubric_commit_id": null` and `"fsrs_eligible": false`. Valid `mode` values: `"probe" | "teach_predict" | "teach_check" | "practice" | "review"`.)*

### Log Grade Override (`student.py log-override --course <slug> --stdin`)

```json
{
  "target_event_id": "evt_019a2f08a410",
  "initiated_by": "student",
  "reason": "Handwritten photo already had ||b|| <= ||A|| ||x|| on the top line; R2 was only notation.",
  "patched_fields": {
    "quality": 3,
    "hint_rung": "R1",
    "miss_class": "careless"
  }
}
```

Override constraints:
- `target_event_id` must reference a primary `assessment` event (never another `assessment_override`).
- `initiated_by`: `"student"` | `"agent"`.
- `patched_fields` keys must stay within `{"quality", "hint_rung", "miss_class", "misconception_tags", "confidence", "fsrs_eligible"}`, and the merged event must still satisfy Section 3 invariants (for example, raising `quality` to `4` also requires patching `hint_rung` to `R0`/`R1` and `miss_class` to `"none"`).

# Antigravity-Native Adaptive University Learning Harness — Implementation Blueprint

> **Status**: Final Implementation Blueprint (v0.1 MVP + v0.2+ Roadmap)  
> **Target Profile**: University STEM / CS hybrid courses (theory, mathematical derivations/proofs, problem solving; written + oral exams; slide PDFs, handwritten notes/photos, Markdown, past exam papers)  
> **Clean-Room Licensing Policy**: Zero source code, config fragments, or prompt wording may be copied from LearnHarness (`AGPL-3.0`). All Antigravity Rules and Skills are authored from scratch. FSRS-6 is implemented clean-room in pure Python from the public open-spaced-repetition FSRS-6 mathematical specification (21 parameters $w_0 \dots w_{20}$), validated in unit tests against reference vectors from MIT-licensed `py-fsrs` / `ts-fsrs`.

---

## Executive Architecture Summary

This harness implements a **model-independent, local-first, Antigravity-native Adaptive Learning System** with zero web server, zero Electron shell, and zero external AI SDK plumbing. All intelligence and multimodal perception come directly from the active Antigravity Gemini model via native Workspace Rules and 3 Skills (`<= 4` Skills); all state integrity, deduplication retrieval, score aggregation, and FSRS-6 scheduling are enforced deterministically by **4 pure-Python scripts** (`scripts/{kb,ingest,student,schedule}.py`).

```mermaid
flowchart TB
    subgraph AGY["Antigravity Layer (.agents/)"]
        RULE["Rule: tutor-core.md (always on)"]
        SK1["Skill: ingest-course"]
        SK2["Skill: study-session"]
        SK3["Skill: review-queue"]
    end

    subgraph CLI["Deterministic Python Scripts (scripts/)"]
        ING["ingest.py + Poppler CLI"]
        KB["kb.py (storage + EXAMRULES + BM25 + DAG + simplify)"]
        STU["student.py (validation + 6-dim rebuild + verify)"]
        SCH["schedule.py (FSRS-6 + capping + priority)"]
    end

    subgraph COURSE["Objective Course Knowledge Model (courses/<slug>/)"]
        EX["EXAMRULES.md"]
        SRC["sources/{professor,exams,external}/ (read-only)"]
        KBD["kb/{ingest_manifest.json, *.jsonl}"]
    end

    subgraph LEARNER["Subjective Student Knowledge Model (courses/<slug>/student/)"]
        LED["Immutable Ledgers: rubrics_committed.jsonl + assessments.jsonl"]
        MAT["Rebuildable Snapshot: state.json"]
    end

    AGY -->|"CLI JSON stdin/stdout"| CLI
    AGY -->|"read_file (bounded chunks / PNGs)"| SRC
    AGY -->|"reads rules & rigor"| EX
    ING -->|"hashes & page-renders"| SRC
    ING -->|"manifest + issues"| KBD
    KB -->|"validates & appends"| KBD
    STU -->|"validates & appends"| LED
    STU -->|"calls FSRS-6 & rebuilds"| MAT
    STU -->|"uses DSR & priority"| SCH
    EX -->|"exam dates, weights, modalities"| SCH
    KBD -->|"prereqs & difficulty"| SCH
    SCH -->|"ranked study queue"| AGY
```

### Locked Design Commitments
1. **Strict Separation of Objective KB vs Subjective Student State**: `kb/` stores reusable domain knowledge and provenance; `student/` stores immutable learner evidence and one derived `state.json`.
2. **Two-Tier Concept + Proposition/Chain Representation**: **Concepts (`~40–120` per course)** are the unit of lesson planning, mastery tracking, and FSRS-6 scheduling with **modality rotation** (`recall`, `explanation`, `derivation`, `problem_solving`, `application`, `transfer`), backed underneath by atomic **propositions**, jointly-entailing **reasoning chains**, and **problem templates**.
3. **Immutable Event Ledger + Lightweight Auto-Persistence**: Graded checks are pre-committed (`rubrics_committed.jsonl`), auto-validated and appended immediately (`assessments.jsonl`) with a 1-line chat receipt, and never mutated; disagreements append immutable `assessment_override` events.
4. **Lightweight Multimodal UX**: Accepts text, LaTeX, or handwritten work photos directly in Antigravity chat (recording optional `submission_ref` metadata on the event), with an unobtrusive 4-level confidence scale (`idk | low | medium | high`, nullable if skipped).
5. **Direct Commit + Anomaly Report Ingestion**: Extracted items commit directly with `review_status: "unverified"`, accompanied by deterministic `issues[]` inside `kb/ingest_manifest.json` and a Markdown Anomaly Report for lazy spot-checking.
6. **Exam-Date-Aware Scheduling from v0.1**: `EXAMRULES.md` defines `exam_dates` and required modalities; FSRS-6 caps intervals only when projected exam-day retrievability drops below target, and sessions open with an auto-recommended study queue.

---

## 1. Final Directory Structure

```text
tutor-studio/
├── GEMINI.md                                  # [v0.1] Workspace conventions, CLI contract, test command
├── .gitignore                                 # [v0.1] Ignores .cache/, __pycache__/, *.tmp-*, .lock
│
├── .agents/
│   ├── rules/
│   │   └── tutor-core.md                      # [v0.1] Always-on pedagogical & script-boundary rule (<6 KB)
│   ├── skills/
│   │   ├── ingest-course/
│   │   │   ├── SKILL.md                       # [v0.1] Multimodal chunked ingestion + BM25 audit workflow
│   │   │   └── references/
│   │   │       └── extraction-rubric.md       # [v0.1] Concept granularity, math/diagram/table & issue rules
│   │   ├── study-session/
│   │   │   ├── SKILL.md                       # [v0.1] Startup queue, Prober -> DAG -> Teacher -> Practice
│   │   │   └── references/
│   │   │       ├── pedagogy-modes.md          # [v0.1] Probing, predict->teach->check, R0-R5 ladder, 6 modalities
│   │   │       └── assessment-rubric.md       # [v0.1] Quality 0-4, miss_class, confidence & override rules
│   │   ├── review-queue/
│   │   │   └── SKILL.md                       # [v0.1] FSRS-6 due review loop + modality rotation
│   │   └── exam-sim/
│   │       └── SKILL.md                       # [v0.2+] Timed written/oral mock exam simulation
│   └── hooks.json                             # [v0.2+] PreToolUse ledger write-guard + SessionStart banner
│
├── scripts/                                   # [v0.1] Exactly 4 pure-Python CLI scripts
│   ├── kb.py                                  # [v0.1] Shared atomic JSON/JSONL + flock I/O, init, EXAMRULES, BM25, DAG, commit
│   ├── ingest.py                              # [v0.1] doctor, SHA-256 scan, 3-call Poppler triage, chunk plan, render, report
│   ├── student.py                             # [v0.1] commit-rubric, log-assessment, log-override, rebuild, status, verify
│   └── schedule.py                            # [v0.1] Clean-room FSRS-6 engine, exam capping, priority recommend/explain, modality
│
├── tests/                                     # [v0.1] 4 matching stdlib unittest suites (`python3 -m unittest discover -s tests`)
│   ├── fixtures/                              # [v0.1] Synthetic Markdown, small generated PDF, sample PNG
│   ├── test_kb.py                             # [v0.1] Atomic I/O, EXAMRULES, BM25, DAG, proof-preserving simplify_chains
│   ├── test_ingest.py                         # [v0.1] SHA-256 dedup, Poppler triage, chunk plan, 100% page coverage, report
│   ├── test_student.py                        # [v0.1] Validation invariants, override replay, 6-dim mastery/misconceptions, verify
│   └── test_schedule.py                       # [v0.1] FSRS-6 parity vectors, exam-day capping, priority ranker, modality + E2E flow
│
└── courses/
    ├── _template/
    │   └── EXAMRULES.md                       # [v0.1] Starter template copied by `kb.py init <slug>`
    │
    └── <course-slug>/                         # [v0.1] 8 durable items per course (+ gitignored .cache/ and .lock)
        ├── EXAMRULES.md                       # [v0.1] Exam governance, exam_dates, modalities, optional priority_weights
        ├── .lock                              # [v0.1] Advisory flock target (gitignored)
        ├── .cache/pages/<sha12>/page-0001.png # [v0.1] Rendered PDF PNGs for multimodal reading (gitignored)
        ├── sources/                           # [v0.1] 1. Read-only original university materials
        │   ├── professor/                     # [v0.1] Slides, lecture notes, handwritten scan PDFs/PNGs
        │   ├── exams/                         # [v0.1] Past exam papers & official solutions
        │   └── external/                      # [v0.1] Textbooks or supplementary external notes
        ├── kb/                                # [v0.1] Objective Course Knowledge Model
        │   ├── ingest_manifest.json           # [v0.1] 2. File hashes, per-page triage, chunk checkpoints, issues[]
        │   ├── concepts.jsonl                 # [v0.1] 3. Concept/skill units (upsert-folded by concept_id)
        │   ├── propositions.jsonl             # [v0.1] 4. Atomic definitions/theorems/formulas
        │   ├── chains.jsonl                   # [v0.1] 5. Jointly-entailing derivation/proof/causal chains
        │   └── problems.jsonl                 # [v0.1] 6. Past-exam & practice problem templates
        └── student/                           # [v0.1] Subjective Student Knowledge Model
            ├── rubrics_committed.jsonl        # [v0.1] 7. Pre-committed expected criteria & traps
            ├── assessments.jsonl              # [v0.1] 8. Immutable `assessment` & `assessment_override` events
            └── state.json                     # [v0.1] 9. Single rebuildable snapshot (6-dim model + FSRS-6 schedule)
```

*(Durable course items: `EXAMRULES.md`, `sources/`, 5 files in `kb/`, and 3 files in `student/` — 8 data/config files + 1 `sources/` dir, cut from 14.)*

### Decision Rationale & Rejected Simpler Alternatives (Section 1)

| Decision | Why It Is Necessary | Simpler Alternative Rejected |
|---|---|---|
| **4 standalone scripts (`scripts/{kb,ingest,student,schedule}.py`)** | Satisfies the `<= 4` script cap while keeping a clean responsibility split (`kb.py` owns shared atomic I/O + `flock` + schemas so zero storage code is duplicated). | **10-module `harness/` package**: introduces package boilerplate, 9 test files, and import indirection that slow down a 4-day MVP. |
| **Per-course isolation (`courses/<slug>/`) in v0.1** | Courses have distinct exam dates, languages, and syllabi; isolating `kb/` and `student/` avoids migration pain on course #2. | **Single global `kb/` + `student/`**: requires rewriting paths and manifests when adding a second course. |
| **Plain Markdown + JSON/JSONL (no SQLite in v0.1)** | At `40–150` concepts and `500–5,000` events, full JSONL rebuild takes `<50 ms`, stays `git diff`-able, and needs zero DB migrations. | **SQLite in v0.1**: adds binary opacity for minimal gain. **v0.2+ trigger**: adopt SQLite strictly as a rebuildable read index only if `>50,000` events or `>500 ms` rebuild. |
| **Unified `student/state.json` & manifest-embedded `issues[]`** | Eliminates redundant `format.json` sidecars, keeps `model` + `schedule` atomically in sync in one write, and avoids drift between page status and page anomalies. | **Separate `model.json`, `schedule.json`, `ingest_issues.jsonl`, and `format.json` x2**: 5 extra files to lock and keep consistent with zero extra capability. |

---

## 2. Exact Responsibilities of Every Component

### 2.1 Antigravity Rules & Skills (`<= 4` Skills)

| Component | Load Mode | Responsibilities | Must NOT Do |
|---|---|---|---|
| `.agents/rules/tutor-core.md` | Always on | Clean-room epistemic voice, professor-vs-external distinction, `EXAMRULES.md` compliance, mandatory `scripts/*.py` CLI calls for all KB/student writes, pre-committed rubrics on FSRS-eligible checks, 1-step cadence, 1-line assessment receipts + override flow. | Must NOT embed bulky rubrics (delegated to Skills); stays `<6 KB`. |
| `.agents/skills/ingest-course/` | On demand | Orchestrates source scanning, chunk planning, bounded multimodal reading (`read_file` on PNGs/MD), optional parallel `research` subagents on large PDFs, serial BM25 audit (`kb.py candidates`), `kb.py commit`, and Anomaly Report presentation. | Must NOT read large raw PDFs in one call or write `kb/*.jsonl` directly. |
| `.agents/skills/study-session/` | On demand | Runs daily startup (`EXAMRULES.md` + `schedule.py recommend`), diagnostic Probing, Mermaid DAG planning + `kb.py validate-dag`, `predict -> teach -> check`, `R0–R5` Practice, rubric commit, assessment logging, and overrides. | Must NOT invent mastery status or overwrite past logs. |
| `.agents/skills/review-queue/` | On demand | Executes prioritized FSRS-6 due queues using modality rotation and active misconception targeting; reports post-session readiness delta. | Must NOT override FSRS intervals manually in prose. |
| `.agents/skills/exam-sim/` `[v0.2+]` | On demand | Timed multi-problem written/oral mock exams strictly following `EXAMRULES.md` timing and partial-credit rubric. | Deferred out of v0.1. |
| `.agents/hooks.json` `[v0.2+]` | Lifecycle | `PreToolUse` guard blocking raw edits to `assessments.jsonl`/`sources/`; `SessionStart` readiness summary injection. | Deferred out of v0.1. |

### 2.2 Python Scripts & Dependency Order

To keep imports acyclic and testable:
- `scripts/kb.py` sits at the base (atomic `fsync` + `os.replace` + POSIX `dir_fd` `fsync`, `fcntl.flock`, `schema_version` checks, `EXAMRULES.md` YAML parser, KB fold, BM25, DAG check, `simplify_chains`).
- `scripts/ingest.py` imports I/O/locking helpers from `kb.py`.
- `scripts/schedule.py` imports `kb.py` (for KB/EXAMRULES) and holds pure FSRS-6 + priority/modality math.
- `scripts/student.py` imports `kb.py` and `schedule.py` (calls `schedule.py` during `rebuild` to populate `fsrs` inside `student/state.json`).

### 2.3 Unified CLI Surface (`python3 scripts/<script>.py`)

| Command | Purpose |
|---|---|
| `python3 scripts/kb.py init <slug>` | Scaffolds `courses/<slug>/` from `courses/_template/EXAMRULES.md` and empty KB/student dirs. |
| `python3 scripts/kb.py candidates --course <slug> --stdin` | Pure-Python BM25 ($k_1=1.2, b=0.75$) returning top-5 existing concept/proposition/problem matches. |
| `python3 scripts/kb.py commit --course <slug> --stdin` | Validates extraction + audit JSON, assigns `p_`/`ch_`/`pr_` IDs, runs proof-preserving `simplify_chains()`, checks concept DAG acyclicity, appends atomically, updates chunk checkpoint. |
| `python3 scripts/kb.py validate-dag --course <slug> [--stdin]` | Checks acyclicity of either `kb/concepts.jsonl` prerequisite graph or a session Mermaid lesson plan. |
| `python3 scripts/kb.py show --course <slug> [--concept <id>]` / `search --query <q>` | Inspects folded concepts, linked propositions/chains/problems, and provenance. |
| `python3 scripts/ingest.py doctor` | Checks Python $\ge 3.12$, `PyYAML`, and Poppler binaries (`pdfinfo`, `pdftotext`, `pdftoppm`, `pdfimages`). |
| `python3 scripts/ingest.py scan --course <slug>` | Walks `sources/`, hashes files (SHA-256), runs 3-call Poppler PDF triage, updates `kb/ingest_manifest.json`. |
| `python3 scripts/ingest.py plan --course <slug>` | Emits bounded extraction chunks (`3–5` visual/math pages or `6–10` clean text pages) excluding completed chunks. |
| `python3 scripts/ingest.py render --course <slug> --source <id> --pages 1-5 [--dpi 200]` | Renders requested pages via `pdftoppm` into `.cache/pages/<sha12>/` and returns image paths. |
| `python3 scripts/ingest.py report --course <slug>` | Asserts 100% page coverage and renders the Markdown Anomaly Report from `kb/ingest_manifest.json` `issues[]`. |
| `python3 scripts/student.py commit-rubric --course <slug> --stdin` | Appends expected criteria & traps to `student/rubrics_committed.jsonl`; returns `rubric_commit_id`. |
| `python3 scripts/student.py log-assessment --course <slug> --stdin` | Validates rubric (when `fsrs_eligible`) & cross-field invariants, appends to `assessments.jsonl`, rebuilds `student/state.json`, prints JSON + 1-line receipt. |
| `python3 scripts/student.py log-override --course <slug> --stdin` | Validates target is a primary `assessment`, validates merged record against all invariants, appends `assessment_override`, rebuilds `student/state.json`. |
| `python3 scripts/student.py rebuild --course <slug>` / `status --course <slug>` | Recomputes `student/state.json` from scratch or prints concise mastery/readiness overview. |
| `python3 scripts/student.py verify --course <slug>` | Audits JSON/JSONL syntax, `schema_version`, referential integrity, DAG acyclicity, source hashes, 100% page coverage, and `rebuild` idempotency. |
| `python3 scripts/schedule.py recommend --course <slug> [--limit 5]` | Returns ranked study queue (due reviews + weak exam-critical + broken prereqs) with selected modality. |
| `python3 scripts/schedule.py explain --course <slug> --concept <id>` | Returns exact 6-factor breakdown ($u_k$, $w_k$, contributions, cap reason). |

### Decision Rationale & Rejected Simpler Alternatives (Section 2)
- **Strict LLM vs Deterministic Script Boundary**: The LLM handles pedagogy, multimodal vision reading, and proposing JSON; Python handles every hash, ID, BM25 query, DAG cycle check, rubric validation, FSRS-6 equation, and atomic write. **Rejected alternative**: letting the agent edit JSON/JSONL files directly — causes silent schema drift, corrupted JSONL lines, and arithmetic hallucinations.

---

## 3. Final Data Schemas and Examples (MVP v0.1 vs Deferred v0.2+)

All examples below follow one STEM/CS hybrid course (`numerical_methods`, bilingual `en`/`it` aliases). Every record carries `"schema_version": 1`; unknown versions **fail closed**.

### 3.1 `EXAMRULES.md` (`[v0.1]` YAML Frontmatter + Markdown)

```markdown
---
schema_version: 1
course_slug: numerical_methods
course_title: Numerical Methods and Linear Algebra
exam_language: en
material_languages: [en, it]
exam_dates:
  - "2027-01-15"
  - "2027-02-10"
modalities_required: [recall, explanation, derivation, problem_solving, application, transfer]
rigor_level: proof_and_computation
allowed_aids:
  - non_programmable_calculator
forbidden_shortcuts:
  - citing_gershgorin_without_diagonal_dominance_proof_when_asked_to_derive
exam_relevance_overrides:
  c_condition_number: 1.0
  c_lu_pivoting: 0.95
desired_retention: 0.90
priority_weights:
  w_memory: 0.30
  w_exam: 0.22
  w_prereq: 0.15
  w_difficulty: 0.08
  w_inconsistency: 0.10
  w_weakness: 0.15
---

# Exam Governance Rules

## 1. Exam Format & Timing
- Written part (120 min): 2 full derivations/proofs + 3 numerical problem-solving exercises.
- Oral part (20 min): blackboard derivation from scratch + transfer questions on edge cases.

## 2. Grading Rubric & Partial Credit
- Correct theorem statement + hypotheses verified before applying: full credit.
- Missing hypothesis check (e.g., applying Cholesky without verifying symmetry & positive definiteness): -40% partial credit penalty.

## 3. Permitted & Forbidden Theorems
- Standard Cauchy-Schwarz and matrix norm submultiplicativity may be cited without re-proving.
- Conditioning bounds for $Ax=b$ must be derived from perturbation equations when asked.

## 4. Known Professor Traps
- Asking whether small residual $\|b - A\tilde{x}\|$ guarantees small forward error $\|x - \tilde{x}\|$ (false when $\kappa(A) \gg 1$).
- Confusing LU existence without pivoting vs LU with partial pivoting.
```

| Field Scope | Keys |
|---|---|
| **MVP `[v0.1]`** | `schema_version`, `course_slug`, `course_title`, `exam_language`, `material_languages`, `exam_dates[]` (ISO `YYYY-MM-DD` strings), `modalities_required[]`, `rigor_level`, `allowed_aids[]`, `forbidden_shortcuts[]`, `exam_relevance_overrides{}`, optional `desired_retention` (default `0.90`), optional `priority_weights` (defaults to `DEFAULTS` in `schedule.py`). |
| **Deferred `[v0.2+]`** | Structured per-exam `scope_tags[]`/`weight`, `oral_time_minutes`, `written_time_minutes`, custom `fsrs_params` calibration metadata. |

### 3.2 Shared `ProvenanceRef` Sub-Schema (`[v0.1]`)

```json
{
  "source_id": "src_a19f02bc1188",
  "rel_path": "sources/professor/lecture_03_conditioning.pdf",
  "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "authority": "professor",
  "locator": {
    "type": "pdf_page",
    "page": 7,
    "section": "2.3 Condition Number of Linear Systems",
    "visual_elements": ["equation", "diagram"]
  },
  "extraction_confidence": "high"
}
```
- `authority`: `"professor" | "professor_exam" | "external"`.
- `locator.type`: `"pdf_page"` (`page`), `"markdown"` (`line_start`, `line_end`, `section`), `"image"` (`width`, `height`).
- **Deferred `[v0.2+]`**: normalized bounding boxes `bbox: [x0, y0, x1, y1]`.

### 3.3 Course KB Files (`courses/<slug>/kb/`)

#### A. `kb/concepts.jsonl` (`[v0.1]`, append-only upsert fold by `concept_id`)
```json
{"schema_version": 1, "concept_id": "c_matrix_norms", "title": "Matrix Norms", "summary": "Induced operator norms ||A|| = sup_{x!=0} ||Ax||/||x|| and submultiplicativity.", "aliases": ["norme matriciali"], "prerequisites": [], "supported_modalities": ["recall", "explanation", "derivation", "problem_solving"], "exam_relevance": 0.80, "difficulty_prior": 0.45, "source_authority": "professor", "review_status": "unverified", "provenance": [{"source_id": "src_a19f02bc1188", "rel_path": "sources/professor/lecture_03_conditioning.pdf", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "authority": "professor", "locator": {"type": "pdf_page", "page": 4, "section": "2.1", "visual_elements": ["equation"]}, "extraction_confidence": "high"}], "created_at": "2026-11-23T18:00:00+01:00", "updated_at": "2026-11-23T18:00:00+01:00"}
{"schema_version": 1, "concept_id": "c_condition_number", "title": "Matrix Condition Number", "summary": "Sensitivity of Ax=b solution to relative perturbations in A and b, bounded by kappa(A) = ||A|| ||A^-1||.", "aliases": ["numero di condizionamento", "kappa(A)"], "prerequisites": ["c_matrix_norms"], "supported_modalities": ["recall", "explanation", "derivation", "problem_solving", "transfer"], "exam_relevance": 0.95, "difficulty_prior": 0.65, "source_authority": "professor", "review_status": "unverified", "provenance": [{"source_id": "src_a19f02bc1188", "rel_path": "sources/professor/lecture_03_conditioning.pdf", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "authority": "professor", "locator": {"type": "pdf_page", "page": 7, "section": "2.3", "visual_elements": ["equation"]}, "extraction_confidence": "high"}], "created_at": "2026-11-23T18:00:00+01:00", "updated_at": "2026-11-23T18:00:00+01:00"}
```

#### B. `kb/propositions.jsonl` (`[v0.1]`, append-only)
```json
{"schema_version": 1, "prop_id": "p_4c89e1a03f12", "concept_ids": ["c_condition_number"], "kind": "theorem", "statement": "For nonsingular A and perturbed RHS A(x + dx) = b + db with b != 0, ||dx||/||x|| <= kappa(A) * (||db||/||b||).", "aliases": ["perturbation bound RHS"], "source_authority": "professor", "review_status": "unverified", "provenance": [{"source_id": "src_a19f02bc1188", "rel_path": "sources/professor/lecture_03_conditioning.pdf", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "authority": "professor", "locator": {"type": "pdf_page", "page": 8, "section": "2.3", "visual_elements": ["equation"]}, "extraction_confidence": "high"}], "created_at": "2026-11-23T18:00:00+01:00"}
```

#### C. `kb/chains.jsonl` (`[v0.1]`, append-only; rewritten atomically only on `simplify_chains`)
```json
{"schema_version": 1, "chain_id": "ch_9f012bc44a7e", "concept_id": "c_condition_number", "kind": "derivation", "premises": ["p_11a0bc9012ef", "p_22d4fe8091ab"], "conclusion": "p_4c89e1a03f12", "justification": "Apply norm submultiplicativity to dx = A^-1 db and ||b|| <= ||A|| ||x||, then multiply.", "source_authority": "professor", "review_status": "unverified", "provenance": [{"source_id": "src_a19f02bc1188", "rel_path": "sources/professor/lecture_03_conditioning.pdf", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "authority": "professor", "locator": {"type": "pdf_page", "page": 8, "section": "2.3", "visual_elements": ["equation"]}, "extraction_confidence": "high"}], "created_at": "2026-11-23T18:00:00+01:00"}
```

#### D. `kb/problems.jsonl` (`[v0.1]`, append-only)
```json
{"schema_version": 1, "problem_id": "pr_7b33a910ce44", "concept_ids": ["c_condition_number"], "modality": "problem_solving", "source_authority": "professor_exam", "exam_date_ref": "2026-01-20", "difficulty_prior": 0.75, "prompt_summary": "Given 2x2 ill-conditioned matrix A_eps and perturbed b, compute kappa_inf(A_eps) and bound relative error.", "solution_outline": "Invert A_eps analytically, compute row-sum norms, show kappa_inf grows as O(1/eps), contrast small residual with large forward error.", "provenance": [{"source_id": "src_9081ff12aa30", "rel_path": "sources/exams/exam_2026_01_20.pdf", "sha256": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08", "authority": "professor_exam", "locator": {"type": "pdf_page", "page": 1, "section": "Ex 2", "visual_elements": ["equation"]}, "extraction_confidence": "high"}], "review_status": "unverified", "created_at": "2026-11-23T18:05:00+01:00"}
```

| KB Schema Field Scope | Details |
|---|---|
| **MVP `[v0.1]`** | `concept_id` (`^c_[a-z0-9_]{2,48}$`), `prop_id` (`^p_[0-9a-f]{12}$`), `chain_id` (`^ch_[0-9a-f]{12}$`), `problem_id` (`^pr_[0-9a-f]{12}$`); `review_status` (`unverified \| verified \| flagged`); `source_authority` (`professor \| professor_exam \| external`). |
| **Deferred `[v0.2+]`** | Optional `merged_into` redirect field on concepts (v0.2+ readers use `.get("merged_into")` so zero v0.1 migration needed), cross-course `external_prereqs[]`, `scope_tags[]`. |

### 3.4 Ingestion Manifest & Embedded Anomaly Log (`kb/ingest_manifest.json`, `[v0.1]`)

```json
{
  "schema_version": 1,
  "sources": {
    "src_a19f02bc1188": {
      "rel_path": "sources/professor/lecture_03_conditioning.pdf",
      "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "file_type": "pdf",
      "authority": "professor",
      "duplicate_paths": [],
      "page_count": 14,
      "pages": {
        "1": {"triage": "blank_or_cover", "char_count": 42, "image_count": 0, "garble_ratio": 0.0, "status": "skipped_blank"},
        "7": {"triage": "visual_or_math_heavy", "char_count": 310, "image_count": 1, "garble_ratio": 0.01, "status": "extracted", "chunk_id": "chk_02"}
      },
      "chunks_completed": ["chk_01", "chk_02"],
      "status": "completed"
    }
  },
  "issues": [
    {
      "issue_id": "iss_51d0e8a21c04",
      "source_id": "src_a19f02bc1188",
      "rel_path": "sources/professor/lecture_03_conditioning.pdf",
      "page": 11,
      "issue_type": "ambiguous_math",
      "severity": "warning",
      "details": "Handwritten superscript in norm bound partially clipped at right margin; re-rendered at 200 DPI but exponent requires student check.",
      "resolved": false,
      "created_at": "2026-11-23T18:06:00+01:00"
    }
  ]
}
```
- `issue_type` enum: `"unreadable_page" | "ambiguous_math" | "truncated_diagram" | "low_confidence_extraction" | "duplicate_source_skipped" | "merged_concepts" | "corrupt_file"`.

### 3.5 Student Knowledge Model & Immutable Ledgers (`courses/<slug>/student/`)

#### A. `student/rubrics_committed.jsonl` (`[v0.1]`, append-only)
```json
{"schema_version": 1, "rubric_commit_id": "rub_019a2f0011c3", "timestamp": "2026-11-23T18:40:00+01:00", "concept_id": "c_condition_number", "modality": "derivation", "problem_id": null, "prompt_summary": "Derive the relative forward error bound for RHS perturbation db in Ax=b.", "expected_criteria": ["Start from A(x+dx)=b+db -> dx = A^-1 db", "Take norms with submultiplicativity ||dx|| <= ||A^-1|| ||db||", "Bound 1/||x|| <= ||A|| / ||b|| from Ax=b", "Combine into ||dx||/||x|| <= kappa(A) ||db||/||b||"], "common_traps": ["Dividing by ||b|| without using ||b|| <= ||A|| ||x||", "Omitting nonsingularity assumption on A"]}
```

#### B. `student/assessments.jsonl` (`[v0.1]`, strictly append-only)
Both primary assessments and overrides live in one chronological event stream:
```json
{"schema_version": 1, "event_type": "assessment", "event_id": "evt_019a2f08a410", "timestamp": "2026-11-23T18:44:12+01:00", "concept_id": "c_condition_number", "prop_ids": ["p_4c89e1a03f12"], "problem_id": null, "mode": "teach_check", "modality": "derivation", "rubric_commit_id": "rub_019a2f0011c3", "quality": 2, "hint_rung": "R2", "confidence": "high", "miss_class": "execution", "misconception_tags": ["wrong_inequality_direction_for_Ax"], "submission_ref": "handwritten_photo:note_cond_01.jpg", "evidence_summary": "Derived dx = A^-1 db cleanly, then inverted ||b|| <= ||A|| ||x|| backwards before R2 hint corrected the step.", "fsrs_eligible": true}
{"schema_version": 1, "event_type": "assessment_override", "event_id": "evt_019a2f12c900", "timestamp": "2026-11-23T18:45:30+01:00", "target_event_id": "evt_019a2f08a410", "initiated_by": "student", "reason": "My handwritten photo had ||b|| <= ||A|| ||x|| on the top line; hint R2 was only about notation.", "patched_fields": {"quality": 3, "hint_rung": "R1", "miss_class": "careless"}}
```

| Assessment Field Scope | Details |
|---|---|
| **MVP `[v0.1]`** | `mode`: `"probe" \| "teach_predict" \| "teach_check" \| "practice" \| "review"`; `modality`: 6-value enum; `rubric_commit_id`: required string if `fsrs_eligible` else `null`; `quality`: `0..4`; `hint_rung`: `R0..R5`; `confidence`: `"idk" \| "low" \| "medium" \| "high" \| null`; `miss_class`: `"none" \| "cue" \| "discrimination" \| "execution" \| "careless" \| "structural"`; `submission_ref: str \| null`; `fsrs_eligible: bool`. |
| **Deferred `[v0.2+]`** | `"exam_sim"` mode, `duration_seconds` (timed mock pacing), binary `submissions/` asset store if needed. |

#### C. `student/state.json` (`[v0.1]`, single deterministic rebuildable snapshot)
Exact worked values computed directly from Sections 7 & 8 for the `concepts.jsonl` + `assessments.jsonl` sample above (at `2026-11-23T18:45:31+01:00`, `days_to_exam = 53`, `c_matrix_norms` unseen, `c_condition_number` having 1 effective `quality=3, R1, confidence="high", 1 active misconception` event):
```json
{
  "schema_version": 1,
  "course_slug": "numerical_methods",
  "rebuilt_at": "2026-11-23T18:45:31+01:00",
  "event_count": 2,
  "course_summary": {
    "total_concepts": 2,
    "mastered": 0,
    "proficient": 0,
    "developing": 0,
    "emerging": 1,
    "unseen": 1,
    "course_exam_readiness": 0.08,
    "next_exam": {"date": "2027-01-15", "days_remaining": 53},
    "top_bottlenecks": ["c_matrix_norms", "c_condition_number"]
  },
  "concepts": {
    "c_matrix_norms": {
      "answer_quality_stats": {"total_graded": 0, "last_quality": null, "last_hint_rung": null, "last_effective_score": null, "mean_effective_score": null},
      "mastery": {"raw_mastery": 0.0, "independent_days": 0, "evidence_factor": 0.0, "mastery_score": 0.0, "tier": "unseen", "by_modality": {}},
      "calibration": {"confidence_coverage_rate": 0.0, "bias": null, "mae": null, "label": "insufficient_history", "overconfident_misses": 0, "underconfident_hits": 0},
      "consistency": {"status": "insufficient_history", "score": null, "volatility": null, "oscillating": false},
      "misconceptions": {"active": [], "resolved": []},
      "exam_readiness": {"score": 0.0, "required_modality_coverage": 0.0, "prereq_readiness": 1.0, "projected_exam_retrievability": 0.0},
      "fsrs": {"state": "new", "stability": 0.0, "difficulty": 0.0, "reps": 0, "lapses": 0, "last_review": null, "last_logical_day": null, "due_date": null, "uncapped_due_date": null, "interval_capped_reason": null, "last_modality": null, "modality_last_tested": {}}
    },
    "c_condition_number": {
      "answer_quality_stats": {
        "total_graded": 1,
        "last_quality": 3,
        "last_hint_rung": "R1",
        "last_effective_score": 0.675,
        "mean_effective_score": 0.675
      },
      "mastery": {
        "raw_mastery": 0.675,
        "independent_days": 1,
        "evidence_factor": 0.3333,
        "mastery_score": 0.225,
        "tier": "emerging",
        "by_modality": {
          "derivation": {"count": 1, "score": 0.675, "last_assessed_at": "2026-11-23T18:44:12+01:00"}
        }
      },
      "calibration": {
        "confidence_coverage_rate": 1.0,
        "bias": 0.245,
        "mae": 0.245,
        "label": "overconfident",
        "overconfident_misses": 0,
        "underconfident_hits": 0
      },
      "consistency": {
        "status": "insufficient_history",
        "score": null,
        "volatility": null,
        "oscillating": false
      },
      "misconceptions": {
        "active": [
          {"tag": "wrong_inequality_direction_for_Ax", "occurrences": 1, "clean_streak": 0, "last_seen": "2026-11-23T18:44:12+01:00"}
        ],
        "resolved": []
      },
      "exam_readiness": {
        "score": 0.1473,
        "required_modality_coverage": 0.2,
        "prereq_readiness": 0.5,
        "projected_exam_retrievability": 0.6145
      },
      "fsrs": {
        "state": "review",
        "stability": 2.3065,
        "difficulty": 2.1181,
        "reps": 1,
        "lapses": 0,
        "last_review": "2026-11-23T18:44:12+01:00",
        "last_logical_day": "2026-11-23",
        "due_date": "2026-11-25T04:00:00+01:00",
        "uncapped_due_date": "2026-11-25T04:00:00+01:00",
        "interval_capped_reason": null,
        "last_modality": "derivation",
        "modality_last_tested": {"derivation": "2026-11-23T18:44:12+01:00"}
      }
    }
  }
}
```

### Decision Rationale & Rejected Simpler Alternatives (Section 3)
- **Human-readable `c_<slug>` for Concepts vs hashes for atomic items**: Concept IDs appear in Mermaid DAGs, `EXAMRULES.md`, and CLI flags, so `c_condition_number` boosts legibility; propositions, chains, problems, and events use deterministic/unique short hashes (`p_`, `ch_`, `pr_`, `evt_`).
- **Two-tier Concept + Proposition/Chain model vs flat LearnHarness proposition graph**: Scheduling 800 flashcards breaks multi-step derivations and transfer; scheduling concepts while anchoring proofs in `propositions.jsonl` + `chains.jsonl` + `problems.jsonl` supports all 6 modalities cleanly.
- **Immutable `assessment_override` events vs in-place edits**: Preserves full audit trail of AI grading vs student corrections.
- **Nullable 4-level confidence enum vs mandatory `0–100` integer**: Matches chat UX without slider friction while still catching confident misses (`high` + `quality <= 1`) and fragile hesitation (`idk|low` + `quality >= 3`).

---

## 4. Skills and Rules Specifications

All Antigravity customizations follow the workspace discovery rules for Antigravity Rules (`.agents/rules/`) and Skills (`.agents/skills/`).

### 4.1 Always-On Rule: `.agents/rules/tutor-core.md` (`[v0.1]`, target `<6 KB`)
- **Discovery**: `.agents/rules/tutor-core.md` (well below the `24 KB`/file and `20,000`-token aggregate rules budget).
- **Clean-room behavioral contract**:
  1. **Epistemic Voice & Rigor**: Direct, concise, zero sycophancy ("Great job!" forbidden when an answer is partial or lucky). Never fabricate citations, proofs, or test results.
  2. **Source Authority Separation**: Treat `authority: "professor"` / `"professor_exam"` as canonical for notation, definitions, and grading standards. Whenever supplementing with outside intuition or theorems, explicitly prefix in chat with `[External context]` and tag persisted KB items `authority: "external"`.
  3. **EXAMRULES First**: Before probing, teaching, planning, or grading in any course, read `courses/<slug>/EXAMRULES.md` and honor its `exam_language`, `rigor_level`, `allowed_aids`, and `forbidden_shortcuts`.
  4. **Deterministic Script Boundary (Hard Invariant)**: NEVER manually create, edit, or patch files under `courses/<slug>/kb/` or `courses/<slug>/student/`. ALL structured reads/writes MUST go through `python3 scripts/*.py`.
  5. **Anti-Hindsight Rubric Rule**: For any `fsrs_eligible` graded check (`teach_check`, `practice`, `review`), run `python3 scripts/student.py commit-rubric` *before* grading or revealing feedback.
  6. **Single-Step Cadence & Evidence Discipline**: Present one reasoning step or question per turn and wait for the learner. Never treat a single correct answer as mastery.
  7. **Transparent Receipt & Override Support**: After every `log-assessment`, print one compact receipt line (e.g., `[Logged evt_... | c_condition_number (derivation) | Q3 R1 | Mastery 0.23 (emerging) | Next review: Nov 25]`). If the learner disputes a grade or hint rung, immediately run `python3 scripts/student.py log-override`—never argue defensively or edit prior lines.

### 4.2 Skill 1: `.agents/skills/ingest-course/` (`[v0.1]`)
- **Frontmatter trigger**: Activate whenever the user wants to add, scan, index, or update course materials (PDFs, PNG/JPEG photos, Markdown notes, past exams) into a course KB.
- **`SKILL.md` workflow**:
  1. Run `python3 scripts/ingest.py scan --course <slug>` and `python3 scripts/ingest.py plan --course <slug>`.
  2. For each pending chunk:
     - If `pdf` pages require rendering, run `python3 scripts/ingest.py render ...`, then inspect rendered PNGs (and clean extracted text if present) using `read_file`.
     - If pending chunks `> 3`, optionally fan out read-only `research` subagents across disjoint chunks using `references/extraction-rubric.md`.
  3. **Serial Audit & Commit**: Sequentially per chunk, run `python3 scripts/kb.py candidates --course <slug> --stdin`, deduplicate (`create_new` vs `merge_into:<id>`) seeing ONLY proposed items + BM25 candidates, then run `python3 scripts/kb.py commit --course <slug> --stdin`.
  4. Run `python3 scripts/ingest.py report --course <slug>` and `python3 scripts/student.py verify --course <slug>`, and present the Anomaly Report summary.

### 4.3 Skill 2: `.agents/skills/study-session/` (`[v0.1]`)
- **Frontmatter trigger**: Activate when the user starts studying, asks to learn a topic, wants guided practice, submits handwritten work, or opens a course session without requesting pure due-queue review.
- **`SKILL.md` workflow**:
  1. **Startup**: Read `courses/<slug>/EXAMRULES.md`, run `python3 scripts/student.py status --course <slug>` and `python3 scripts/schedule.py recommend --course <slug> --limit 5`. Show exam countdown, readiness, and top queue; ask via `ask_question` or direct prompt whether to take #1 or pick another topic.
  2. **Phase Selection (`references/pedagogy-modes.md`)**:
     - New/unknown topic $\rightarrow$ **Prober** (skip concepts already `proficient`/`mastered` in `state.json`; bracket floor/ceiling; log `mode: "probe"`, `fsrs_eligible: false`, `rubric_commit_id: null`).
     - Learning goal established $\rightarrow$ **Planner** (output minimal Mermaid prerequisite DAG; validate via `python3 scripts/kb.py validate-dag`; get learner confirmation).
     - Teaching each DAG node $\rightarrow$ **Teacher** (`predict -> teach -> check`, one step per turn; commit rubric before `teach_check`).
     - Strengthening/exam prep $\rightarrow$ **Practitioner** (`R0–R5` hint ladder, `miss_class` diagnosis, post-conclude pause).
  3. **Submission & Logging (`references/assessment-rubric.md`)**: Accept text, LaTeX, or handwritten photos directly in chat (`submission_ref`), collect optional 4-level confidence (`idk | low | medium | high`), grade against committed rubric, run `python3 scripts/student.py log-assessment`, print 1-line receipt.

### 4.4 Skill 3: `.agents/skills/review-queue/` (`[v0.1]`)
- **Frontmatter trigger**: Activate when the user asks to review due items, drill weak topics, clear their FSRS queue, or prepare for an upcoming exam deadline.
- **`SKILL.md` workflow**:
  1. Run `python3 scripts/schedule.py recommend --course <slug> --limit 10`.
  2. For each queued concept, read its KB record (`kb.py show`), active misconceptions (`state.json`), and `recommended_modality`.
  3. Commit rubric (`commit-rubric`), pose 1 modality-matched prompt (avoiding repeating the exact last prompt), accept text/LaTeX/photo + optional confidence, grade, and persist via `log-assessment` (`mode: "review"`, `fsrs_eligible: true`).
  4. End session with `student.py status` readiness delta and updated due dates.

### 4.5 Deferred `[v0.2+]` Customizations
- **`.agents/skills/exam-sim/SKILL.md`**: Timed written/oral mock exams with delayed grading until the entire paper is submitted, enforcing `EXAMRULES.md` aid restrictions and partial-credit breakdown.
- **`.agents/hooks.json`**: `PreToolUse` hook blocking raw `edit_file`/`write_file` edits to `sources/` or `student/assessments.jsonl`, plus `SessionStart` readiness summary injection.

### Decision Rationale & Rejected Simpler Alternatives (Section 4)
- **3 Skills with `references/` progressive disclosure vs 6+ Skills**: Keeps skill routing accurate while loading detailed pedagogy/extraction rubrics only when activated.
- **Deferring `.agents/hooks.json` to v0.2+**: Synchronous hooks add debugging overhead; `tutor-core.md` + deterministic CLI validation give clean v0.1 safety with zero hook latency.

---

## 5. Ingestion Pipeline

```mermaid
flowchart LR
    SRC["sources/{professor,exams,external}/"] --> SCAN["1. ingest.py scan (SHA-256 + 3-call Poppler triage)"]
    SCAN --> PLAN["2. ingest.py plan (3-5 visual / 6-10 text pages)"]
    PLAN --> REND["3. ingest.py render (pdftoppm 150 DPI PNGs -> .cache/pages/)"]
    REND --> EXT["4. Extractor (Gemini read_file; parallel research subagents if >15p)"]
    EXT --> AUD["5. Serial BM25 Auditor (kb.py candidates: top-5 matches)"]
    AUD --> COM["6. kb.py commit (validate, assign IDs, proof-preserving simplify_chains, DAG check)"]
    COM --> REP["7. ingest.py report (100% page-coverage assert + Anomaly Report)"]
```

### 5.1 Source Preservation, Authority & Incremental Hashing
- Original files in `courses/<slug>/sources/{professor,exams,external}/` are **never modified or deleted**.
- `ingest.py scan` computes SHA-256 for every supported file (`.pdf`, `.png`, `.jpg`, `.jpeg`, `.md`, `.txt`, `.tex`).
  - **Duplicate detection**: Matching SHA-256 appends to `duplicate_paths[]` and records a `duplicate_source_skipped` issue without re-extracting.
  - **Incremental updates**: A modified file receives a new `source_id` and queues only new/changed chunks; existing KB items from untouched sources remain intact.
  - **Authority mapping**: `sources/professor/` $\rightarrow$ `"professor"`, `sources/exams/` $\rightarrow$ `"professor_exam"`, `sources/external/` $\rightarrow$ `"external"`.

### 5.2 Single-Pass Deterministic PDF Inspection & Page Triage (`scripts/ingest.py`)
Poppler CLI tools (`pdfinfo`, `pdftotext`, `pdfimages`, `pdftoppm`) triage **every page $1 \dots N$** in **3 subprocesses per PDF** (not $2N + 1$):
1. Run `pdfinfo <file>` once to obtain exact `page_count` and catch encrypted/corrupt PDFs (emitting `corrupt_file` immediately).
2. Run `pdftotext <file> -` once and split pages on ASCII form-feed `\f` (validating `len(pages) >= page_count`) to compute per-page `char_count` and `garble_ratio` (fraction of `\ufffd`, private-use glyphs, or broken CID tokens).
3. Run `pdfimages -list <file>` once and group column-1 1-based page numbers to get per-page `image_count`.
4. Classify each page deterministically:
   - `blank_or_cover`: `char_count < 30` AND `image_count == 0` (marked `skipped_blank`).
   - `visual_or_math_heavy`: `image_count > 0` OR `char_count < 80` OR `garble_ratio > 0.05`.
   - `digital_text_clean`: `char_count >= 80`, `image_count == 0`, `garble_ratio <= 0.05`.

### 5.3 Chunking & Multimodal Strategy (Never Read a Large PDF in One Shot)
- **Visual/math-heavy PDF pages**: **3–5 pages/chunk**, rendered to PNG at **150 DPI** via `pdftoppm -png -r 150` into `.cache/pages/<sha12>/page-NNNN.png` (`ingest.py render --dpi 200` on blurry subscripts/handwriting).
- **Clean digital text PDFs**: **6–10 pages/chunk** (extracted text + selective PNG renders for equation/table pages).
- **Standalone PNG/JPEG images**: Validated magic bytes/dimensions, batched **3–5 images/chunk**, read natively via `read_file`.
- **Markdown / LaTeX notes**: Split along `#` / `##` headings into **2,500–4,000-word chunks** without breaking fenced code or `$$...$$` display math blocks.
- **Parallelism**: For PDFs `> 15` pages, optionally fan out read-only `research` subagents on disjoint chunks, then run BM25 audit + commit **strictly serially** under `.lock`.

### 5.4 Math, Diagrams, Tables & Anti-Hallucination Rules
- **Math notation**: Transcribe formulas into clean LaTeX preserving exact professor symbols and quantifiers.
- **Tables**: Summarize structured comparisons into Markdown tables inside propositions/summaries with boundary invariants.
- **Diagrams & Plots**: Describe nodes, directed edges, axes, asymptotes, and qualitative behavior explicitly in prose.
- **No guessing on unreadable regions**: Emit explicit `page_issues` (`unreadable_page`, `ambiguous_math`, or `truncated_diagram`) into `kb/ingest_manifest.json` rather than inventing missing terms.

### 5.5 Two-Stage Extractor $\rightarrow$ BM25 Auditor $\rightarrow$ Proof-Preserving Commit
1. **Extractor** proposes candidate `concepts`, `propositions`, `chains`, `problems`, and `page_issues` with page locators.
2. **BM25 Auditor**: `kb.py candidates` runs pure-Python BM25 ($k_1=1.2, b=0.75$) over titles/statements + bilingual aliases (`en`/`it`) and returns top-5 matches. The isolated Auditor sees **only** proposed items + BM25 candidates to choose `create_new` vs `merge_into:<id>`.
3. **Proof-Preserving `simplify_chains()`**: Deduplicates identical `(concept_id, sorted(premises), conclusion)` chains by unioning provenance, and removes strictly dominated superset chains *only when* `kind not in {"proof_step", "derivation"}`—preserving every intermediate step of multi-step university proofs.
4. **100% Page-Coverage Gate & Anomaly Report**: `ingest.py report` verifies every page $1 \dots N$ of completed PDFs is accounted for in `extracted`, `skipped_blank`, or `issues[]`, and prints a concise Markdown Anomaly Report for lazy spot-checking.

### Decision Rationale & Rejected Simpler Alternatives (Section 5)
- **3-call Poppler triage + bounded PNG chunks vs whole-PDF `read_file` or `2N` loops**: Whole-PDF reading silently truncates large decks and degrades handwriting; per-page subprocess loops take tens of seconds on textbooks; single-pass Poppler + 3–5 page PNG chunks run in `<1s` scan time with 100% page accountability.
- **Direct commit (`unverified`) + Anomaly Report vs blocking staging gate**: Lets you ingest lecture notes and start studying immediately while flagging only uncertain pages.

---

## 6. Teaching and Assessment Workflows

```mermaid
sequenceDiagram
    participant U as Student (Antigravity Chat)
    participant A as Antigravity Agent (study-session)
    participant CLI as scripts/*.py
    participant FS as courses/<slug>/

    U->>A: "Start study session"
    A->>CLI: schedule.py recommend --limit 5
    CLI-->>A: Ranked queue + modalities + exam countdown
    A->>U: Presents queue; student picks Concept C (modality M)
    A->>CLI: student.py commit-rubric (criteria + traps)
    CLI-->>A: rubric_commit_id
    A->>U: Poses 1 step/question + optional confidence
    U->>A: Submits text / LaTeX / chat photo + confidence
    A->>A: Evaluates strictly against committed rubric (R0-R5 if needed)
    A->>CLI: student.py log-assessment (JSON payload)
    CLI->>FS: Validates invariants -> appends assessments.jsonl -> rebuilds state.json
    CLI-->>A: 1-line receipt
    A->>U: Concise diagnostic feedback + 1-line receipt
    opt Student disputes grade
        U->>A: "Override: my second line had..."
        A->>CLI: student.py log-override (target_event_id + patched_fields)
        CLI->>FS: Validates merged event -> appends override -> rebuilds state.json
    end
```

### 6.1 Daily Session Startup
1. Read `EXAMRULES.md` and run `student.py status` + `schedule.py recommend --limit 5`.
2. Present a 3-line summary: **Days to next exam**, **Course exam readiness**, and **Top 3–5 recommended items** (due status, mastery tier, active misconceptions, recommended modality).
3. Start item #1 on confirmation or switch to any topic the student names.

### 6.2 Probing & Prerequisite Lesson Planning
- **Diagnostic Probing**: Skip concepts already `proficient`/`mastered` in `state.json`. For `unseen`/`emerging` targets, ask 1–2 diagnostic bracket questions (`mode: "probe"`, `fsrs_eligible: false`, `rubric_commit_id: null`) without lecturing.
- **Mermaid DAG Planning**: Build the minimal prerequisite DAG up to the exam target respecting `EXAMRULES.md` rigor, validate acyclicity via `kb.py validate-dag --stdin`, and confirm the plan with the student.

### 6.3 Progressive Teaching (`predict -> teach -> check`)
- **One reasoning step per turn**:
  1. **Predict** (`mode: "teach_predict"`, `fsrs_eligible: false`, `rubric_commit_id: null`): Ask the learner to predict the next step or failure mode.
  2. **Teach**: Present a motivated derivation aligned with `EXAMRULES.md`, marking `[External context]` whenever stepping outside professor notes.
  3. **Check** (`mode: "teach_check"`, `fsrs_eligible: true`): Pre-commit rubric (`commit-rubric`), pose 1 check + optional confidence, grade, and log.

### 6.4 Supported Assessment Modalities (All 6 Required)

| Modality | What It Tests | Typical STEM/CS Prompt | Grading Anchor |
|---|---|---|---|
| `recall` | Definitions, hypotheses, theorem statements, formulas | "State the exact hypotheses of the Spectral Theorem for real matrices." | All hypotheses & quantifiers present (`EXAMRULES.md` strictness). |
| `explanation` | Conceptual intuition, "why" mechanisms, contrast | "Why does a small residual not imply a small forward error?" | Causal chain accurate without hand-waving. |
| `derivation` | Step-by-step mathematical proof or derivation | "Derive $\frac{\|\delta x\|}{\|x\|} \le \kappa(A)\frac{\|\delta b\|}{\|b\|}$ from $A(x+\delta x)=b+\delta b$." | Every step justified; no skipped hypotheses. |
| `problem_solving` | Numerical calculation, algorithm trace, past-exam exercise | "Compute LU with partial pivoting on $A$ and solve $Ax=b$." | Method choice, intermediate steps, final accuracy. |
| `application` | Applying theory/code to concrete data or lab cases | "Trace power iteration and explain slow convergence when $|\lambda_1|\approx|\lambda_2|$." | Setup, edge cases, complexity/stability awareness. |
| `transfer` | Unfamiliar/perturbed problems, edge cases, counterexamples | "What breaks in Cholesky if $A$ is symmetric positive *semidefinite*?" | Adapts principles to novel constraints unassisted. |

### 6.5 Clean-Room `R0–R5` Hint Ladder & Practice Rules
Never conclude a practice item on frustration, and **always pause after concluding** so the learner reads the solution/diagnosis before the next problem:

| Rung | Intervention Level | When Used |
|---|---|---|
| `R0` | **Unassisted** | Student answers with zero hints. |
| `R1` | **Metacognitive nudge** | Tiny prompt to re-check hypotheses, dimensions, signs, or edge cases without naming the theorem. |
| `R2` | **Conceptual cue** | Names the relevant concept, invariant, or general strategy. |
| `R3` | **Structural scaffold** | Breaks the problem into the first missing sub-step or key equation. |
| `R4` | **Worked parallel / partial step** | Shows the bottleneck step or an isomorphic sub-example, leaving completion to the student. |
| `R5` | **Full worked solution** | Student is stuck after `R4`; reveal full solution, diagnose `miss_class`, schedule isomorphic follow-up. |

### 6.6 Deterministic Validation Invariants (`scripts/student.py`)
Before appending any event to `assessments.jsonl`, `student.py` enforces a shared `validate_effective_assessment()` function on BOTH `log-assessment` AND the merged post-patch record in `log-override`:
1. **Rubric gating**: If `fsrs_eligible == true` (`teach_check`, `practice`, `review`), `rubric_commit_id` MUST exist in `rubrics_committed.jsonl` with `rubric.timestamp <= assessment.timestamp`. If `fsrs_eligible == false` (`probe`, `teach_predict`), `rubric_commit_id` MAY be `null`.
2. **Referential integrity**: `concept_id` MUST exist in `kb/concepts.jsonl`.
3. **Cross-field invariants**:
   - `hint_rung == "R5"` forbids `quality >= 2`.
   - `hint_rung in {"R2", "R3", "R4"}` forbids `quality == 4`.
   - `miss_class == "structural"` forbids `quality >= 3`.
   - `quality == 4` requires `miss_class == "none"` and `hint_rung in {"R0", "R1"}`.
4. **Override safety (`log-override`)**: `target_event_id` MUST reference an existing primary `event_type == "assessment"` (never another override); `patched_fields` may ONLY contain keys in `{"quality", "hint_rung", "miss_class", "misconception_tags", "confidence", "fsrs_eligible"}`; the merged record MUST pass steps 1–3 before appending.

### Decision Rationale & Rejected Simpler Alternatives (Section 6)
- **Conditional `rubric_commit_id` (`fsrs_eligible == true` only)**: Prevents blocking lightweight `probe` / `teach_predict` diagnostics while preserving anti-hindsight rigor on every graded mastery check.
- **Re-validating merged overrides**: Prevents partial student overrides (e.g., patching `quality: 4` onto an `R5` event) from corrupting mastery and FSRS state.

---

## 7. Student Knowledge Model Update Logic

`python3 scripts/student.py rebuild --course <slug>` is a **pure deterministic function**:
$$\text{rebuild}(\text{assessments.jsonl},\ \text{kb/},\ \text{EXAMRULES.md}) \rightarrow \text{student/state.json}$$

### Step 0: Override Folding
Events in `assessments.jsonl` are read chronologically. Each `assessment_override` patches only allowlisted `patched_fields` on the in-memory view of its primary `target_event_id`. The raw JSONL file is **never modified**.

### Dimension 1 — Individual Answer Quality
Each effective assessment event $i$ produces $q_i \in \{0,1,2,3,4\}$ and hint-adjusted effective score:
$$e_i = \left(\frac{q_i}{4}\right) \cdot \text{rung\_factor}(r_i)$$
Default `rung_factors` in `DEFAULTS`: `R0: 1.00`, `R1: 0.90`, `R2: 0.75`, `R3: 0.55`, `R4: 0.35`, `R5: 0.10`.

### Dimension 2 — Topic/Concept Mastery (Anti-Single-Answer-Inflation)
Only graded modes (`teach_check`, `practice`, `review`) count toward mastery (`probe` and `teach_predict` do not inflate mastery). For concept $c$ at rebuild time $T$:
1. **Recency-weighted mean**:
   $$\lambda_i = \exp\!\left(-\frac{\ln 2 \cdot \Delta t_i}{\tau_{\text{half}}}\right), \qquad \text{raw\_mastery}(c) = \frac{\sum_i \lambda_i \, e_i}{\sum_i \lambda_i}$$
   where $\Delta t_i = \max(0, T - t_i)$ in days and $\tau_{\text{half}} = 14.0$ days.
2. **Evidence shrinkage (never treat 1 answer as mastery)**:
   Let $n_{\text{indep}}(c)$ be the count of **distinct logical study days** (rollover `04:00`) with $\ge 1$ graded assessment for concept $c$. With $k_{\text{prior}} = 2.0$:
   $$\text{evidence\_factor}(c) = \frac{n_{\text{indep}}(c)}{n_{\text{indep}}(c) + k_{\text{prior}}}, \qquad \text{mastery\_score}(c) = \text{raw\_mastery}(c) \cdot \text{evidence\_factor}(c)$$
   *Sanity check*: One perfect unassisted answer ($e_1 = 1.0$, $n_{\text{indep}} = 1$) yields $\text{mastery\_score} = 0.333$ (`emerging`), never `mastered`.
3. **Per-modality sub-scores**: `by_modality[m]` tracks count, recency-weighted score, and last timestamp.
4. **Mastery Tier Classification**:
   - `unseen`: $0$ graded events.
   - `emerging`: $\text{mastery\_score} < 0.35$.
   - `developing`: $0.35 \le \text{mastery\_score} < 0.60$.
   - `proficient`: $0.60 \le \text{mastery\_score} < 0.75$ (or $\ge 0.75$ without full `mastered` gates).
   - `mastered`: requires ALL five gates: $\text{mastery\_score} \ge 0.75$, $n_{\text{indep}} \ge 3$, at least $\min(2, |\text{required\_modalities}(c)|)$ required modalities tested with sub-score $\ge 0.65$, $0$ active `structural` misconceptions, and current FSRS retrievability $R \ge 0.85$.

### Dimension 3 — Confidence Calibration
Over graded events where `confidence != null` (reporting `confidence_coverage_rate`):
$$p_{\text{conf}} = \{\text{idk}: 0.05,\ \text{low}: 0.30,\ \text{medium}: 0.65,\ \text{high}: 0.92\}$$
- **Calibration Bias**: $\text{bias}(c) = \text{mean}(p_{\text{conf},i} - e_i)$ (`overconfident` if $> +0.20$, `underconfident` if $< -0.20$, else `calibrated`).
- **Calibration MAE**: $\text{mean}(|p_{\text{conf},i} - e_i|)$.
- **High-signal flags**: `overconfident_misses` (`confidence == "high"` AND `quality <= 1`) and `underconfident_hits` (`confidence in {"idk","low"}` AND `quality >= 3` at `R0–R1`).

### Dimension 4 — Historical Consistency
Over the last $W = 5$ chronological graded events for concept $c$ (`"insufficient_history"` if `< 2`):
$$\text{volatility}(c) = \frac{1}{m-1}\sum_{j=2}^{m} |e_j - e_{j-1}|, \qquad \text{consistency\_score}(c) = 1.0 - \min\!\left(1.0,\ \frac{\text{volatility}(c)}{0.50}\right)$$
`oscillating` is `true` if the window contains both a strong success ($e_j \ge 0.70$) and a clear failure ($e_k \le 0.40$).

### Dimension 5 — Recurring Misconceptions
Tracked per `(concept_id, tag)` across chronological graded events:
- **First occurrence**: `active`, `occurrences = 1`, `clean_streak = 0`.
- **Recurrence**: `occurrences += 1`, `clean_streak = 0`, stays/reopens `active`.
- **Clean independent pass**: Subsequent graded assessment on a **distinct logical day or distinct `problem_id`** with `quality >= 3`, `hint_rung in {"R0", "R1"}`, and tag absent $\rightarrow$ `clean_streak += 1`.
- **Resolution**: `resolved` only when `clean_streak >= 2`. Reopens immediately if it recurs later.

### Dimension 6 — Examination Readiness
Per-concept `exam_readiness` uses a transparent unweighted mean of its three core terms (zero arbitrary inner term weights), scaled by prerequisite health and active misconception penalty:
1. **Required modality coverage**: $M_{\text{req}}(c) = \text{supported\_modalities}(c) \cap \text{EXAMRULES.modalities\_required}$, $\text{mod\_cov}(c) = \frac{|\{m \in M_{\text{req}}(c) : \text{by\_modality}[m].\text{score} \ge 0.55\}|}{\max(1, |M_{\text{req}}(c)|)}$.
2. **Projected exam retrievability**: $R_{\text{exam}}(c) = R(\max(0, d_{\text{exam}} - d_{\text{last\_logical}}), S_c)$ on the earliest upcoming exam date (`d_exam > today`), or $R(\text{now}, S_c)$ if none (`0.0` if unseen).
3. **Prerequisite readiness**: $\text{prereq\_factor}(c) = \min_{p \in \text{prereqs}(c)} \bigl(0.5 + 0.5 \cdot \text{mastery\_score}(p)\bigr)$ (`1.0` if no prerequisites).
4. **Penalty**: $\text{penalty}(c) = 0.85^{n_{\text{active\_misconceptions}}}$.
5. **Composite per-concept readiness**:
   $$\text{readiness}(c) = \text{clamp}\!\left(\frac{\text{mastery\_score}(c) + \text{mod\_cov}(c) + R_{\text{exam}}(c)}{3} \cdot \text{prereq\_factor}(c) \cdot \text{penalty}(c),\ 0,\ 1\right)$$
6. **Course-wide Exam Readiness**: `exam_relevance`-weighted average across all concepts (`top_bottlenecks` lists lowest-readiness concepts with `exam_relevance >= 0.60`).

### Decision Rationale & Rejected Simpler Alternatives (Section 7)
- **Full deterministic rebuild vs incremental mutable counters**: Eliminates counter drift and applies overrides retroactively in `<20 ms`.
- **Unweighted 3-term readiness average vs nested magic weights**: Makes readiness transparent and easy to audit without hiding unexplained inner constants.

---

## 8. FSRS-6 Integration and Review Prioritization

### 8.1 Clean-Room FSRS-6 Engine (`scripts/schedule.py`)
Implemented from the open FSRS-6 specification using the 21 standard default parameters $w_0 \dots w_{20}$ in one documented `DEFAULTS` dictionary (with `S_MIN = 0.01`):
- **Power Forgetting Curve & Inverse Interval** (clamping $t = \max(0.0, t)$):
  $$\text{factor} = 0.9^{-1/w_{20}} - 1, \qquad R(t, S) = \left(1 + \text{factor} \cdot \frac{\max(0, t)}{S}\right)^{-w_{20}}, \qquad I(r, S) = \frac{S}{\text{factor}}\left(r^{-1/w_{20}} - 1\right)$$
- **Initial State ($G \in \{1,2,3,4\}$ for `Again, Hard, Good, Easy`)**:
  $$S_0(G) = \max(S_{\text{MIN}},\ w_{G-1}), \qquad D_0(G) = \text{clamp}\!\left(w_4 - \exp\!\bigl(w_5 \cdot (G - 1)\bigr) + 1,\ 1,\ 10\right)$$
- **Difficulty Update (Applies on both same-day and multi-day reviews)**:
  $$\Delta D = -w_6 \cdot (G - 3), \qquad D' = D + \Delta D \cdot \frac{10 - D}{9}, \qquad D_{\text{next}} = \text{clamp}\!\bigl(w_7 \cdot D_0(4) + (1 - w_7) \cdot D',\ 1,\ 10\bigr)$$
- **Stability Update** (always followed by $S_{\text{next}} = \max(S_{\text{MIN}}, S_{\text{next}})$):
  - **Same-day review** ($\Delta t_{\text{logical\_days}} < 1$, `04:00` rollover):
    $$S'_s(S, G) = S \cdot \exp\!\bigl(w_{17} \cdot (G - 3 + w_{18})\bigr) \cdot S^{-w_{19}}$$
    (floored at $\ge S$ when $G \ge 3$).
  - **Long-term recall ($G \in \{2,3,4\}$)**:
    $$S'_r(D, S, R, G) = S \cdot \left(1 + \exp(w_8) \cdot (11 - D) \cdot S^{-w_9} \cdot \bigl(\exp(w_{10}(1 - R)) - 1\bigr) \cdot \begin{cases} w_{15} & G=2 \\ 1 & G=3 \\ w_{16} & G=4 \end{cases}\right)$$
  - **Lapse ($G = 1$)**:
    $$S'_f(D, S, R) = \min\!\left(S,\ w_{11} \cdot D^{-w_{12}} \cdot \bigl((S + 1)^{w_{13}} - 1\bigr) \cdot \exp\!\bigl(w_{14}(1 - R)\bigr)\right)$$
  *(Unit tests in `tests/test_schedule.py` assert parity $\le 10^{-6}$ against MIT `py-fsrs` reference vectors.)*

### 8.2 Deterministic Assessment $\rightarrow$ FSRS Rating Mapping (`fsrs_eligible == true`)
Evaluated strictly **top-to-bottom** (`if / elif` — first matching rule wins, preventing overlapping conditions):

```python
if quality <= 1 or hint_rung in {"R4", "R5"} or miss_class == "structural":
    return 1  # Again
elif quality == 2 or hint_rung in {"R2", "R3"}:
    return 2  # Hard
elif quality == 3 and confidence in {"idk", "low"}:
    return 2  # Hard (fragile hesitant recall)
elif quality == 4 and hint_rung == "R0" and confidence in {"medium", "high", None}:
    return 4  # Easy
else:
    return 3  # Good
```

### 8.3 Exam-Deadline Interval Capping (Retrievability-Grounded)
Given uncapped interval $I_{\text{raw}} = \max(1, \text{round}(I(\text{desired\_retention}, S_{\text{next}})))$ and $d_{\text{raw}}$:
1. Select the earliest **upcoming** exam date from `EXAMRULES.exam_dates` where `d_exam > today` (past exams are ignored so $t_{\text{exam}} \ge 0$ always holds). Let $d_{\text{cap}} = d_{\text{exam}} - \text{final\_buffer\_days}$ (`2` days).
2. Compute projected exam-day retrievability $R_{\text{exam}} = R((d_{\text{exam}} - d_{\text{review\_logical}}).\text{days},\ S_{\text{next}})$.
3. Cap `due_date = min(d_raw, d_cap)` **only if**: `exam_relevance >= 0.60` AND $d_{\text{raw}} > d_{\text{cap}}$ AND ($R_{\text{exam}} < 0.92$ OR an exam-required modality remains untested). Otherwise keep `due_date = d_raw`.

### 8.4 Explainable Composite Priority Score (`scripts/schedule.py`)
Each concept $c$ gets six single-quantity normalized factors in $[0, 1]$ (zero hidden nested sub-weights):
- $u_{\text{memory}}(c) = 1.0 - \min(R_{\text{now}}, R_{\text{exam}})$ for reviewed concepts; `0.35` base discovery priority for unseen concepts.
- $u_{\text{exam}}(c) = \text{exam\_relevance}(c) \cdot \bigl(0.5 + 0.5 \cdot \text{clamp}(1 - \text{days\_to\_exam} / 21.0,\ 0,\ 1)\bigr)$ (or `0.5 * exam_relevance` when no upcoming exam).
- $u_{\text{prereq}}(c)$: Normalized sum of `exam_relevance(d)` across downstream dependents $d$ currently below `proficient`.
- $u_{\text{difficulty}}(c) = \frac{D_c - 1}{9}$ if scheduled, else `difficulty_prior(c)`.
- $u_{\text{inconsistency}}(c) = 1.0 - \text{consistency\_score}(c)$ (`0.2` if `< 2` graded events; floored at `0.75` if `oscillating == true`).
- $u_{\text{weakness}}(c) = \max\bigl(1.0 - \text{mastery\_score}(c),\ 0.85 \text{ if active misconceptions else } 0.0\bigr)$.

$$\text{Priority}(c) = \sum_{k \in \{\text{memory, exam, prereq, difficulty, inconsistency, weakness}\}} w_k \cdot u_k(c)$$

Weights $w_k$ come from `EXAMRULES.md` `priority_weights` or `DEFAULTS`. `schedule.py explain` prints every $u_k$, $w_k$, contribution $w_k u_k$, and any exam cap reason.

### 8.5 Deterministic Modality Rotation
Over $M(c) = \text{supported\_modalities}(c) \cap \text{EXAMRULES.modalities\_required}$:
1. **Mastery band filter**: `< 0.35` or lapsed $\rightarrow$ `{"recall", "explanation"}`; `0.35..0.70` $\rightarrow$ `{"derivation", "problem_solving", "application"}`; `>= 0.70` $\rightarrow$ `{"transfer", "problem_solving", "derivation"}` (fallback to full $M(c)$ if empty).
2. **Active misconception override**: Prefer the modality of the latest active misconception or `"explanation"`/`"derivation"`.
3. **Anti-repeat & oldest-tested tie-breaker**: Exclude `last_modality` if $|M(c)| > 1$, then choose oldest `modality_last_tested` (never-tested first, alphabetical tie-break).

### Decision Rationale & Rejected Simpler Alternatives (Section 8)
- **Clean-room pure-Python FSRS-6 vs `pip install fsrs` or SM-2**: Zero external install needed and provides exact $R(t_{\text{exam}}, S)$ exam-day retention projection.
- **Single `DEFAULTS` dict + optional `EXAMRULES.md` `priority_weights` vs `scheduler_config.json` + 3 presets**: Avoids an extra config file and 20+ tuning knobs nobody configures on Day 1 while remaining 100% configurable.

---

## 9. Testing, Data Integrity Strategy & Unresolved Technical Risks

### 9.1 Data Integrity Invariants
1. **Atomic File Replacement (`scripts/kb.py`)**: All JSON writes and chain-compaction rewrites use `.tmp-<uuid>` (`"wx"`), `f.flush(); os.fsync(f.fileno())`, `os.replace()`, and POSIX `os.fsync(dir_fd)`.
2. **Per-Course Advisory Locking**: Write commands acquire `fcntl.flock(LOCK_EX)` on `courses/<slug>/.lock`; readers acquire `LOCK_SH`.
3. **Fail-Closed Versioning**: `EXAMRULES.md` and every JSON/JSONL record enforce `schema_version == 1`.
4. **Immutability**: `sources/` is strictly read-only; `assessments.jsonl` and `rubrics_committed.jsonl` are append-only.
5. **Audit Command (`student.py verify`)**: Checks JSON/JSONL syntax, ID regexes, referential integrity, concept DAG acyclicity, source hashes, 100% PDF page coverage, and `rebuild` idempotency against `student/state.json`.

### 9.2 Test Suite (`python3 -m unittest discover -s tests`)

| Test File | Critical Invariants Verified |
|---|---|
| `tests/test_kb.py` | Atomic write & traversal guard, `schema_version` fail-closed check, `EXAMRULES.md` parsing, BM25 bilingual (`it`/`en`) recall, DAG cycle rejection, proof-preserving `simplify_chains`. |
| `tests/test_ingest.py` | SHA-256 duplicate detection, 3-call Poppler page triage on synthetic PDF + PNG + MD fixtures, chunk boundaries, 100% page-coverage gate, Anomaly Report output. |
| `tests/test_student.py` | Conditional `rubric_commit_id` (`fsrs_eligible`), `log-override` target & merged-record invariant checks, single-answer mastery ceiling (`0.333` `emerging`), misconception 2-clean-pass resolution, `verify` check. |
| `tests/test_schedule.py` | FSRS-6 parity ($\le 10^{-6}$) against MIT `py-fsrs` reference vectors, `S >= 0.01` lapse floor, past-exam safety ($t \ge 0$), rating priority chain, exam capping, `explain` sum check, modality rotation, plus full E2E course smoke test. |

### 9.3 Unresolved Technical Risks Register

| # | Technical Risk | Impact | Likelihood | v0.1 Mitigation | v0.2+ Follow-Up |
|---|---|---|---|---|---|
| 1 | **VLM transcription variance on dense math, cursive handwriting, and diagrams** | Silent formula errors in `kb/`. | High | Render visual pages at `150` DPI (`200` DPI retry), emit `ambiguous_math`/`truncated_diagram` issues instead of guessing, show Anomaly Report. | Side-by-side page spot-check workflow. |
| 2 | **LLM protocol drift across long chat sessions** | Unlogged checks or biased grading. | Medium | Keep `tutor-core.md` `<6 KB`, require 1-line CLI receipt in chat, enforce rubric & invariant checks in `student.py`. | Add `.agents/hooks.json` `PreToolUse` and `Stop` checks. |
| 3 | **Concept granularity drift across incremental PDFs** | Fragmented FSRS cards. | Medium | Strict extraction rubric (`40–120` concepts/course) + BM25 Auditor deduplication before commit. | Add `kb.py merge-concepts` via optional `.get("merged_into")` folding. |
| 4 | **FSRS-6 default weights on deep university derivations** | Suboptimal spacing on 20-minute problems. | Medium | Exam-day retrievability cap + easy student overrides. | Integrate `fsrs-optimizer` once `>= 400` reviews accumulate. |
| 5 | **Context/token cost scaling on large textbooks (`300+` pages)** | Slow ingestion or context bloat. | High | `ingest.py plan` supports `--source`/`--pages` slicing and parallel `research` subagents. | Auto-slice by table of contents to syllabus chapters. |
| 6 | **Cross-session continuity without a stateful backend** | New chats lack prior dialogue. | Low–Med | `study-session` startup reads `EXAMRULES.md`, `state.json`, and `schedule.py recommend`. | Optional compact `session_handoff.md` summary at session end. |
| 7 | **Poppler CLI portability on non-Linux hosts** | `ingest.py` fails without Poppler. | Low (Linux verified) | `ingest.py doctor` fails fast; Markdown & PNG/JPEG work without Poppler. | Optional `pypdfium2` / `pypdf` adapter. |

---

## 10. Milestone-by-Milestone Implementation Plan (MVP v0.1 First)

### MVP v0.1 — Usable on 1 Real University Course Within 4 Days

| Milestone | Scope & Deliverables | Exit Criteria (Verifiable) |
|---|---|---|
| **M1 (Day 1): Course KB, Storage & Exam Rules** | `scripts/kb.py` (atomic I/O, `flock`, schemas, `init`, `EXAMRULES.md` parser, BM25 `candidates`, `commit`, `validate-dag`, `simplify_chains`, `show`), `courses/_template/EXAMRULES.md`, `.gitignore`, `tests/test_kb.py`. | `kb.py init demo` scaffolds course; `test_kb.py` passes (`python3 -m unittest`). |
| **M2 (Day 2): Multimodal Ingestion Pipeline** | `scripts/ingest.py` (`doctor`, SHA-256 `scan`, 3-call Poppler triage, `plan`, `render`, 100%-coverage `report`), `.agents/skills/ingest-course/`, `tests/test_ingest.py` + synthetic PDF/PNG/MD fixtures. | `ingest.py doctor` passes; synthetic mixed PDF + PNG + MD fixtures ingest cleanly and pass `test_ingest.py`. |
| **M3 (Day 3): Student Model, FSRS-6 & Priority Scheduler** | `scripts/schedule.py` (clean-room FSRS-6, exam capping, 6-factor `recommend`/`explain`, modality rotation), `scripts/student.py` (`commit-rubric`, `log-assessment`, `log-override`, 6-dim `rebuild`, `status`, `verify`), `tests/test_student.py`, `tests/test_schedule.py`. | FSRS-6 matches reference vectors ($\le 10^{-6}$); single check capped at `emerging`; overrides re-validate & fold cleanly; E2E smoke test passes. |
| **M4 (Day 4): Antigravity Rule, Study Skills & Dogfooding** | `.agents/rules/tutor-core.md`, `.agents/skills/study-session/`, `.agents/skills/review-queue/`, `GEMINI.md`, dogfood run on 1 real course (1 lecture PDF + 1 handwritten/photo note + 1 past exam). | Full `unittest` suite green; 1 real course ingested with Anomaly Report reviewed; full `study-session` & `review-queue` flow executed end-to-end. |

### Deferred Roadmap (v0.2+ — Explicitly Out of v0.1 Scope)

| Feature | Trigger / Value | Target Scope Boundary |
|---|---|---|
| **`exam-sim` Skill** | After v0.1 daily study flow stabilizes | Timed written/oral mock exams with delayed grading and partial-credit breakdown (`"exam_sim"` mode). |
| **Antigravity Hooks (`.agents/hooks.json`)** | If LLM protocol drift occurs in practice | `PreToolUse` write-guard on `assessments.jsonl`/`sources/`; `SessionStart` readiness summary. |
| **Concept Merge/Split (`kb.py merge-concepts`)** | When incremental ingestion creates duplicates | Add optional `merged_into` redirect folding across events/chains/problems (zero breaking change to v0.1 files). |
| **Personalized FSRS-6 Optimizer** | Once a student accumulates `>= 400` reviews | Fit course-specific $w_0 \dots w_{20}$ with holdout validation. |
| **Interactive Readiness Dashboard (`generative_ui`)** | Visual inspection | Read-only HTML/SVG visualization of concept DAG mastery, calibration, and exam countdown. |
| **Rebuildable SQLite Read Index** | Only if `> 50,000` events or `> 500 ms` rebuild | Optional `.cache/index.sqlite` derived from canonical JSONL. |
| **Binary Submission Archive & `scope_tags`** | If multi-exam weighting or photo repo needed | `student/submissions/` SHA-256 archive + structured per-exam `scope_tags[]`/`weight`. |

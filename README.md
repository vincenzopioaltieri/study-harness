<p align="center">
  <img src="assets/banner.svg" alt="study-harness — Local-first, deterministic adaptive university learning harness for Google Antigravity" width="100%" />
</p>

<p align="center">
  <a href="#supported-agent-harnesses"><img src="https://img.shields.io/badge/Harnesses-Antigravity_%7C_Codex_%7C_Claude_Code_%7C_OpenCode_%7C_Pi-38BDF8?style=for-the-badge" alt="Multi-Harness Native" /></a>
  <a href="#prerequisites"><img src="https://img.shields.io/badge/OS-Linux_%7C_macOS_%7C_Windows-10B981?style=for-the-badge" alt="Linux, macOS, Windows" /></a>
  <a href="#prerequisites"><img src="https://img.shields.io/badge/Python-3.12%2B-34D399?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12+" /></a>
  <a href="#architecture"><img src="https://img.shields.io/badge/Storage-Zero_External_DB-A78BFA?style=for-the-badge" alt="Zero External DB" /></a>
  <a href="#core-features"><img src="https://img.shields.io/badge/Scheduler-Clean--Room_FSRS--6-FBBF24?style=for-the-badge" alt="FSRS-6 Scheduler" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-E2E8F0?style=for-the-badge" alt="MIT License" /></a>
</p>

<p align="center">
  <strong>Stop chatting with disposable PDF wrappers.</strong><br/>
  <code>study-harness</code> turns your AI coding agent (Google Antigravity, OpenAI Codex, Claude Code, OpenCode, Pi) on Linux, macOS, or Windows into a local-first, exam-governed university tutor backed by an objective Course Knowledge Base, an immutable 6-dimension Student Model, and a clean-room FSRS-6 scheduler — with zero external database.
</p>

<p align="center">
  <a href="#why-study-harness">Why study-harness?</a> ·
  <a href="#core-features">Core Features</a> ·
  <a href="#interactive-course-hub">Course Hub</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#daily-workflows">Daily Workflows</a> ·
  <a href="#inspecting-progress--auditing-integrity">CLI &amp; Auditing</a> ·
  <a href="#credits--licensing">Credits &amp; License</a>
</p>

---

## Why `study-harness`?

Generic "chat with your PDF" assistants forget what you struggled with yesterday, hallucinate grades in hindsight, skip handwritten derivations and diagrams, and ignore when your exam actually happens.

`study-harness` enforces a strict **dual-model architecture** completely on your local filesystem:

1. **Objective Course Knowledge Base (`courses/<slug>/kb/`)** — Concepts, atomic propositions, jointly-entailing proof chains, and past-exam problems extracted with SHA-256 provenance and separated by authority (`professor`, `professor_exam`, `external`).
2. **Immutable Student Knowledge Model (`courses/<slug>/student/`)** — Append-only pre-committed grading rubrics and assessment events deterministically rebuilt into a 6-dimension mastery snapshot and FSRS-6 review schedule.
3. **Exam Governance (`courses/<slug>/EXAMRULES.md`)** — Exam dates, language, rigor level, required modalities, allowed aids, and professor traps loaded before every study, practice, or review turn.

<p align="center">
  <img src="assets/learning-loop.svg" alt="Active university pedagogy loop, 6-dimension student model, and comparison against generic PDF chatbots" width="100%" />
</p>

---

## Core Features

| Pillar | What `study-harness` Enforces |
| :--- | :--- |
| **Multimodal Ingestion** | Ingests `PDF`, `PNG`/`JPEG` handwritten notes, `Markdown`/`LaTeX`, and past exams via 3-call Poppler page triage (`blank_or_cover`, `digital_text_clean`, `visual_or_math_heavy`), bounded chunking, selective PNG rendering, and a **100% page-coverage Anomaly Report**. |
| **Source Authority Separation** | Maps folder provenance strictly (`sources/professor/` → `professor`, `sources/exams/` → `professor_exam`, `sources/external/` → `external`). External intuition is tagged `[External context]` in chat and never silently overrides professor notation or hypotheses. |
| **Course KB & Prerequisite DAG** | Two-tier model (`c_<slug>` concepts + `p_<12hex>` propositions + `ch_<12hex>` reasoning chains + `pr_<12hex>` problems) with pure-Python bilingual BM25 deduplication (`k1=1.2, b=0.75`), proof-preserving chain simplification, and cycle-checked Mermaid prerequisite DAGs. |
| **Active Pedagogy & 6 Modalities** | Structured phases (`Probe → Plan DAG → Predict → Teach → Check → R0–R5 Practice`) operating 1 step per turn across `recall`, `explanation`, `derivation`, `problem_solving`, `application`, and `transfer` — including handwritten photo grading. |
| **Anti-Hindsight Grading & Receipts** | Every FSRS-eligible check locks its criteria and traps into `rubrics_committed.jsonl` **before** grading. Assessments append immutably to `assessments.jsonl`, emit a transparent 1-line receipt, and support instant append-only disputes via `log-override`. |
| **6-Dimension Student Model** | Deterministically rebuilds `student/state.json` across Answer Quality, Evidence-Shrunk Mastery (5 tiers with multi-day independence gates), Confidence Calibration, Consistency/Oscillation, Active Misconceptions, and Exam Readiness. |
| **Clean-Room FSRS-6 + Exam Capping** | Pure-Python 21-parameter FSRS-6 (`04:00` day rollover, `S_MIN = 0.01`, same-day short-term stability) with exam-deadline interval capping (`R(exam) >= 0.92`, final buffer days), 6-factor priority ranking, and anti-repeat modality rotation. |
| **Interactive Course Hub (`generative_ui`)** | Zero-server, read-only single-file HTML/SVG dashboard rendered deterministically by `student.py dashboard` into the Antigravity side pane: interactive Skill Tree DAG, Today's Focus board, FSRS-6 forgetting curves, misconception `clean_streak/2` trackers, anti-spoiler notes, and 1-click **"Copy study prompt"** bridging back to chat. |

> [!IMPORTANT]
> **Hard deterministic boundary**: Your agent harness handles reasoning, vision, and Socratic dialogue via `AGENTS.md` / `CLAUDE.md` / `.agents/` / `.claude/`, while **every write** to `kb/` and `student/` flows exclusively through `scripts/*.py` with atomic cross-platform writes (`fsync` + `os.replace` + POSIX directory `fsync` / Windows lock-retry), per-course `.lock` files (`flock` on POSIX, `msvcrt` on Windows), UTF-8 I/O, and fail-closed `schema_version: 1` checks.

---

## Supported Agent Harnesses

`study-harness` works out-of-the-box across major agentic coding harnesses on **Linux, macOS, and Windows** (zero Unix symlinks required):

| Harness | Auto-Loaded Instructions | Discovered Skills | Course Hub Output |
| :--- | :--- | :--- | :--- |
| **Google Antigravity** (`agy` / IDE) | `AGENTS.md` + `.agents/rules/tutor-core.md` | `.agents/skills/*` (`/ingest-course`, `/study-session`, `/review-queue`) | Side-pane artifact (`<artifact_dir>/course_dashboard.html`) |
| **OpenAI Codex** (`codex` / App) | `AGENTS.md` → `.agents/rules/tutor-core.md` | `.agents/skills/*` (`$ingest-course`, `$study-session`, `$review-queue`) | `courses/<slug>/course_dashboard.html` (`--open`) |
| **Claude Code** (`claude`) | `CLAUDE.md` (`@AGENTS.md` + `@.agents/rules/tutor-core.md`) | `.claude/skills/*` (`/ingest-course`, `/study-session`, `/review-queue`) | `courses/<slug>/course_dashboard.html` (`--open`) |
| **OpenCode** (`opencode`) | `AGENTS.md` → `.agents/rules/tutor-core.md` | `.agents/skills/*` | `courses/<slug>/course_dashboard.html` (`--open`) |
| **Pi** (`pi-coding-agent`) | `AGENTS.md` → `.agents/rules/tutor-core.md` | `.agents/skills/*` (`/skill:ingest-course`, `/skill:study-session`, `/skill:review-queue`) | `courses/<slug>/course_dashboard.html` (`--open`) |

---

## Interactive Course Hub

Instead of staring at raw terminal JSON, every `/ingest-course`, `/study-session`, and `/review-queue` run automatically generates and refreshes a self-contained **Course Hub** (`course_dashboard.html`) via `student.py dashboard` (rendered in the Antigravity side pane, or saved to `courses/<slug>/course_dashboard.html` with optional `--open` in Codex, Claude Code, OpenCode, and Pi) — strictly read-only, with zero external database and zero hallucinated metrics.

### How Students Interact with It
1. **Keep the Course Hub open beside the chat**: inspect exam readiness, countdown ring, 14-day study streak, and the prerequisite **Skill Tree** (hovering traces upstream prerequisites and downstream unlocks; pulsing dots mark due items; `!` marks active misconceptions).
2. **Pick your target without typing slugs**: choose from clickable `ask_question` prompts in chat, or click any node in the Skill Tree / **Today's Focus** board and hit **Copy study prompt** → paste into chat to jump straight into that concept in its FSRS-recommended modality.
3. **Stay honest with active recall**: linked propositions, proof chains, and past-exam solution outlines sit behind an **Anti-Spoiler Quick Study Peek** toggle, and UI labels adapt automatically to `EXAMRULES.md` `exam_language` (`en` / `it`).

---

## Architecture

<p align="center">
  <img src="assets/architecture.svg" alt="study-harness end-to-end deterministic architecture" width="100%" />
</p>

### Repository Layout

```text
study-harness/
├── AGENTS.md                                 # Cross-harness instructions (Antigravity, Codex, OpenCode, Pi)
├── CLAUDE.md                                 # Claude Code instructions (@AGENTS.md + @.agents/rules/tutor-core.md)
├── .agents/
│   ├── rules/
│   │   └── tutor-core.md                     # Core epistemic, authority, rubric & receipt contract
│   └── skills/                               # Canonical Agent Skills (Antigravity, Codex, OpenCode, Pi)
│       ├── ingest-course/                    # Multimodal scan, chunked vision read, BM25 dedup, report
│       ├── study-session/                    # Daily startup, Prober, DAG Planner, Teacher, R0-R5 Practitioner
│       └── review-queue/                     # Prioritized FSRS-6 due queue & modality-rotated revision
├── .claude/
│   └── skills/                               # Windows-safe skill forwarders for Claude Code
├── scripts/
│   ├── ingest.py                             # doctor, scan, plan, render, report (Poppler triage)
│   ├── kb.py                                 # init, commit, candidates, show, search, validate-dag
│   ├── student.py                            # commit-rubric, log-assessment, log-override, rebuild, status, verify, dashboard
│   └── schedule.py                           # recommend, explain (clean-room FSRS-6 + exam capping)
├── assets/
│   └── dashboard.html                        # Read-only Course Hub template (Antigravity generative_ui)
├── courses/
│   ├── _template/EXAMRULES.md                # Starter governance template (tracked)
│   └── <slug>/                               # Local course workspace (gitignored by default)
│       ├── EXAMRULES.md
│       ├── sources/{professor,exams,external}/   # Strictly read-only inputs
│       ├── kb/{ingest_manifest.json,*.jsonl}     # Objective Course Knowledge Base
│       └── student/{rubrics_committed,assessments}.jsonl + state.json
├── tests/                                    # stdlib unittest suite (test_{ingest,kb,schedule,student}.py)
└── docs/BLUEPRINT.md                         # Full schemas, formulas & design specification
```

For full JSONL schemas, 6-dimension math, and FSRS-6 design notes, see [`docs/BLUEPRINT.md`](docs/BLUEPRINT.md).

---

## Quick Start

### Prerequisites

- **Any supported AI agent harness**: **Google Antigravity** (`agy`), **OpenAI Codex** (`codex`), **Claude Code** (`claude`), **OpenCode** (`opencode`), or **Pi** (`pi`).
- **Python 3.12+** with **`PyYAML`** (`python3` on Linux/macOS; `python` or `py -3` on Windows).
- **Poppler CLI utilities**: `pdfinfo`, `pdftotext`, `pdftoppm`, `pdfimages` (on Windows, `scripts/ingest.py` auto-discovers `PATH`, `POPPLER_PATH`, WinGet, Scoop, and Chocolatey installs).

```bash
# Ubuntu / Debian
sudo apt-get update && sudo apt-get install -y poppler-utils python3-yaml

# macOS (Homebrew)
brew install poppler
python3 -m pip install pyyaml
```

```powershell
# Windows (PowerShell via WinGet or Scoop)
winget install Python.Python.3.12 oschwartz10612.Poppler
python -m pip install pyyaml
```

### 1. Clone & Run Preflight

```bash
git clone https://github.com/vincenzopioaltieri/study-harness.git
cd study-harness
python3 scripts/ingest.py doctor   # On Windows: python scripts/ingest.py doctor
```

Confirm `"ok": true` (verifies Python `>= 3.12`, `PyYAML`, and all four Poppler binaries).

### 2. Initialize a Course & Drop Materials

```bash
python3 scripts/kb.py init numerical-analysis
```

This creates `courses/numerical-analysis/` (automatically gitignored by `.gitignore` so personal records and copyrighted lecture materials stay local):

```text
courses/numerical-analysis/
├── EXAMRULES.md
├── sources/
│   ├── professor/    # Official slides, lecture notes, professor handouts
│   ├── exams/        # Past written/oral exam papers & official solutions
│   └── external/     # Textbooks, papers, personal supplementary notes
├── kb/
└── student/
```

### 3. Configure `EXAMRULES.md`

Edit `courses/<slug>/EXAMRULES.md` before your first session to declare exam dates, language, rigor expectations, required modalities, and professor traps.

<details>
<summary><strong>View example <code>EXAMRULES.md</code> frontmatter &amp; sections</strong></summary>

```markdown
---
schema_version: 1
course_slug: numerical-analysis
course_title: Numerical Analysis
exam_language: en
material_languages: [en]
exam_dates: ["2026-06-18", "2026-07-09"]
modalities_required: [recall, explanation, derivation, problem_solving, application, transfer]
rigor_level: proof_and_computation
allowed_aids: []
forbidden_shortcuts: ["citing condition number bounds without verifying invertibility"]
exam_relevance_overrides: {}
desired_retention: 0.90
---

# Exam Governance Rules

## 1. Exam Format & Timing
- 2-hour closed-book written exam (2 proofs + 2 numerical exercises) followed by an oral check.

## 2. Grading Rubric & Partial Credit
- Every theorem invocation requires checking all hypotheses explicitly.

## 3. Permitted & Forbidden Theorems
- Standard norm axioms may be cited; perturbation bounds for Ax = b must be derived in full.

## 4. Known Professor Traps
- Inverting ||b|| <= ||A|| ||x|| in the wrong direction when bounding relative forward error.
```

</details>

---

## Daily Workflows

Open the `study-harness` workspace in **Google Antigravity**, **OpenAI Codex**, **Claude Code**, **OpenCode**, or **Pi** and invoke the three Skills naturally or by skill name:

### 1. Ingest Course Materials (`/ingest-course`)

Drop lecture PDFs, handwritten note photos (`PNG`/`JPEG`), Markdown/LaTeX notes, or past exams into `courses/<slug>/sources/{professor,exams,external}/`, then prompt:

> *"Ingest all new materials in `numerical-analysis` using `/ingest-course`."*

**What happens:**
1. Runs `ingest.py scan` (SHA-256 deduplication + Poppler PDF triage) and `ingest.py plan` (bounded 3–5 visual/math or 6–10 clean-text page chunks).
2. Renders visual/math PDF pages via `ingest.py render` and reads PNGs/photos directly with Antigravity vision — transcribing equations into LaTeX and flagging clipped/illegible regions rather than guessing.
3. Deduplicates serially against existing concepts/propositions using `kb.py candidates` (bilingual BM25) and commits atomically via `kb.py commit`.
4. Runs `ingest.py report --markdown`, `student.py rebuild`, `student.py verify`, and refreshes the **Course Hub** (`student.py dashboard`), presenting a **100% page-coverage Anomaly Report** for spot-checking.

### 2. Guided Study & Practice (`/study-session`)

Start a daily study session or submit a text, LaTeX, or handwritten photo solution:

> *"Start a `/study-session` for `numerical-analysis`."*

**What you see:**
- **Visual startup + Course Hub**: refreshes `course_dashboard.html` in the side pane alongside a concise chat summary (exam countdown, `course_exam_readiness`, mastery tiers, and top recommended concepts by human title) plus clickable `ask_question` topic, confidence, and hint choices.
- **Adaptive phase selection**: diagnostic **Prober** (`fsrs_eligible: false`), cycle-validated Mermaid **Planner** (`kb.py validate-dag`), 1-step-per-turn **Teacher** (`predict -> teach -> check`, with targeted inline `<agent-embed>` concept visuals when helpful), or **Practitioner** (`R0–R5` hint ladder with post-conclude pause).
- **Pre-committed rubric + transparent 1-line receipt** after every graded check:

```text
[evt_019a2f08a410 | c_condition_number (derivation) | q=2 R2 | mastery=0.1450 (emerging) | due=2026-11-26T04:00:00+01:00]
```

- **Instant dispute overrides**: if you disagree with a grade, hint rung, or misconception diagnosis, reply with your reasoning (e.g., *"My photo already stated `||b|| <= ||A|| ||x||` on line 1; that hint was only notation."*). The tutor inspects the evidence and immediately logs an append-only `assessment_override` via `student.py log-override` without mutating historical lines:

```text
[evt_019a2f08a410 | c_condition_number (derivation) | q=3 R1 | mastery=0.2250 (emerging) | due=2026-11-25T04:00:00+01:00]
```

### 3. Spaced-Repetition Exam Revision (`/review-queue`)

Clear due items or drill high-risk exam topics:

> *"Run my `/review-queue` for `numerical-analysis`."*

**What you see:**
- Prioritized FSRS-6 queue ordered by the 6-factor composite score (`memory 0.30`, `exam 0.22`, `prereq 0.15`, `weakness 0.15`, `inconsistency 0.10`, `difficulty 0.08`).
- Automatic **modality rotation** and explicit targeting of active misconceptions so you cannot overfit to a single flashcard phrasing.
- Post-session readiness delta comparing before/after `course_exam_readiness`, updated due dates, and a refreshed **Course Hub** artifact.

> [!TIP]
> You can upload a photo of handwritten math derivations directly in chat during `/study-session` or `/review-queue`. The tutor inspects the image, asks to clarify any smudged symbol before penalizing it, and records the reference in `assessments.jsonl`.

---

## Inspecting Progress & Auditing Integrity

Every state query and integrity check can also be run directly from your terminal:

```bash
# Check overall exam readiness, mastery tiers & due count
python3 scripts/student.py status --course <slug>

# Get the top 5 study/review priorities with target modalities
python3 scripts/schedule.py recommend --course <slug> --limit 5

# Inspect why a concept ranked high or had its interval exam-capped
python3 scripts/schedule.py explain --course <slug> --concept <concept_id>

# Audit full course integrity (schemas, hashes, DAG acyclicity, ledger parity)
python3 scripts/student.py verify --course <slug>

# Deterministically rebuild student/state.json from immutable JSONL ledgers
python3 scripts/student.py rebuild --course <slug>

# Render the read-only interactive Course Hub HTML snapshot (use 'python' on Windows)
python3 scripts/student.py dashboard --course <slug> --out courses/<slug>/course_dashboard.html --open
```

<details>
<summary><strong>Full CLI Reference (all 4 scripts)</strong></summary>

*(All `--course` commands also accept `[--root <courses_dir>]`; on Windows use `python` instead of `python3` and prefer `--input .scratch/payload.tmp-json` over shell-piped `--stdin` in PowerShell / `cmd.exe`.)*

#### `scripts/ingest.py`
| Command | Purpose |
| :--- | :--- |
| `python3 scripts/ingest.py doctor` | Verify Python `>= 3.12`, `PyYAML`, and Poppler (`pdfinfo`, `pdftotext`, `pdftoppm`, `pdfimages`). |
| `python3 scripts/ingest.py scan --course <slug>` | Hash `sources/` (`SHA-256`), assign authority, detect duplicates, and triage PDF pages. |
| `python3 scripts/ingest.py plan --course <slug> [--source <id>] [--pages A-B]` | Emit bounded pending extraction chunks (supports slicing large PDFs). |
| `python3 scripts/ingest.py render --course <slug> --source <id> --pages A-B [--dpi 150]` | Render PDF page range into `courses/<slug>/.cache/pages/`. |
| `python3 scripts/ingest.py report --course <slug> [--markdown]` | Assert 100% page coverage on completed PDFs and format the Anomaly Report. |

#### `scripts/kb.py`
| Command | Purpose |
| :--- | :--- |
| `python3 scripts/kb.py init <slug>` | Scaffold a new course directory from `courses/_template/EXAMRULES.md`. |
| `python3 scripts/kb.py candidates --course <slug> (--stdin \| --input <path>) [--top-k 5]` | Retrieve top-K bilingual BM25 duplicate candidates for proposed KB items. |
| `python3 scripts/kb.py commit --course <slug> (--stdin \| --input <path>)` | Validate schemas, check DAG acyclicity, simplify chains, and commit atomically. |
| `python3 scripts/kb.py show --course <slug> [--concept <id>]` | Inspect course KB counts or a specific concept with its propositions, chains, and problems. |
| `python3 scripts/kb.py search --course <slug> --query "<text>" [--limit 5]` | Search the Course KB via bilingual BM25. |
| `python3 scripts/kb.py validate-dag --course <slug> [--stdin \| --input <path>]` | Validate acyclicity of the Course KB graph or a Mermaid flowchart DAG. |

#### `scripts/student.py`
| Command | Purpose |
| :--- | :--- |
| `python3 scripts/student.py commit-rubric --course <slug> (--stdin \| --input <path>)` | Pre-commit immutable grading criteria and common traps before grading. |
| `python3 scripts/student.py log-assessment --course <slug> (--stdin \| --input <path>) [--now <ISO>]` | Validate cross-field invariants, append assessment, rebuild state, print 1-line receipt. |
| `python3 scripts/student.py log-override --course <slug> (--stdin \| --input <path>) [--now <ISO>]` | Re-validate patched fields, append immutable override, rebuild state, print updated receipt. |
| `python3 scripts/student.py rebuild --course <slug> [--now <ISO>]` | Deterministically replay ledgers into unified 6-dimension `student/state.json`. |
| `python3 scripts/student.py status --course <slug>` | Print exam countdown, `course_exam_readiness`, tier counts, and due summary. |
| `python3 scripts/student.py verify --course <slug>` | Run full course integrity audit (returns exit code `0` iff `"ok": true`). |
| `python3 scripts/student.py dashboard --course <slug> [--out <path>] [--open] [--now <ISO>]` | Render the read-only interactive Course Hub HTML (`--out` writes atomically; `--open` launches browser). |

#### `scripts/schedule.py`
| Command | Purpose |
| :--- | :--- |
| `python3 scripts/schedule.py recommend --course <slug> [--limit N] [--now <ISO>]` | Rank concepts by 6-factor composite priority with recommended modality. |
| `python3 scripts/schedule.py explain --course <slug> --concept <id> [--now <ISO>]` | Print exact 6-factor score breakdown and exam-capping explanation for one concept. |

</details>

### Running the Test Suite

```bash
python3 -m unittest discover -s tests -v
```

*(Also runnable with `pytest -q` if `pytest` is installed.)*

---

## Credits & Licensing

### Pedagogical Inspiration & Clean-Room Statement
- **LearnHarness (`AGPL-3.0`)**: `study-harness` draws conceptual and pedagogical inspiration from LearnHarness's active tutoring ideas (phase separation, pre-committed grading criteria, `R0–R5` hint ladder, miss-class taxonomy, and jointly-entailing reasoning chains). **`study-harness` is an independent clean-room implementation**: all Python scripts, schemas, Antigravity rules, and skill prompts were written from scratch with zero copied source code or literal prompt text from LearnHarness.
- **FSRS-6 Open Specification**: [`scripts/schedule.py`](scripts/schedule.py) implements the 21-parameter **open-spaced-repetition FSRS-6 mathematical specification** clean-room in pure Python, with unit tests in [`tests/test_schedule.py`](tests/test_schedule.py) verifying numerical parity (`<= 1e-6`) against reference vectors from MIT-licensed `py-fsrs`.
- **Ecosystem & Tools**: Built for use with **Google Antigravity**, **Poppler**, and **PyYAML**. *Disclaimer: `study-harness` is an independent open-source project and is not affiliated with, endorsed by, or sponsored by Google.*

### License

Released under the [MIT License](LICENSE). Copyright (c) 2026 `vincenzopioaltieri`.

<p align="center">
  <img src="assets/banner.svg" alt="Study Harness — Local-first, exam-governed university study studio" width="100%" />
</p>

<p align="center">
  <a href="#supported-agent-harnesses"><img src="https://img.shields.io/badge/Harnesses-Antigravity_%7C_Codex_%7C_Claude_Code_%7C_OpenCode_%7C_Pi-4F46E5?style=flat-square" alt="Multi-Harness Native" /></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/OS-Linux_%7C_macOS_%7C_Windows-1E293B?style=flat-square" alt="Linux, macOS, Windows" /></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.12%2B-10B981?style=flat-square" alt="Python 3.12+" /></a>
  <a href="#student-interfaces"><img src="https://img.shields.io/badge/UI-Local_Web_App_%2B_HTML_Hub-4F46E5?style=flat-square" alt="Local Web App and HTML Course Hub" /></a>
  <a href="#architecture"><img src="https://img.shields.io/badge/Scheduler-Clean--Room_FSRS--6-F59E0B?style=flat-square" alt="FSRS-6 Scheduler" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-334155?style=flat-square" alt="MIT License" /></a>
</p>

<p align="center">
  <strong>Stop studying with disposable PDF chatbots.</strong><br/>
  <strong>Study Harness</strong> turns your AI coding harness (Google Antigravity, OpenAI Codex, Claude Code, OpenCode, or Pi) into a local-first, exam-governed university learning studio backed by an objective Course Knowledge Base, an immutable 6-dimension Student Model, clean-room FSRS-6 scheduling, and a distraction-free local web interface.
</p>

<p align="center">
  <a href="#why-study-harness">Why Study Harness</a> ·
  <a href="#student-interfaces">Student Interfaces</a> ·
  <a href="#core-capabilities">Core Capabilities</a> ·
  <a href="#supported-agent-harnesses">Harnesses</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#daily-workflows">Daily Workflows</a> ·
  <a href="#cli--auditing">CLI &amp; Auditing</a>
</p>

---

## Why Study Harness?

Generic "chat with your PDF" tools lose track of what you struggled with yesterday, invent lenient grades in hindsight, gloss over handwritten derivations and diagrams, and ignore when your exam actually happens.

Study Harness enforces a **strict dual-model architecture** entirely on your local filesystem (zero external database, zero cloud lock-in, zero extra API keys):

1. **Objective Course Knowledge Base (`courses/<slug>/kb/`)** — Concepts, atomic propositions, jointly-entailing proof chains, and past-exam problems extracted with SHA-256 provenance and separated by authority (`professor`, `professor_exam`, `external`).
2. **Immutable Student Model (`courses/<slug>/student/`)** — Append-only pre-committed grading rubrics and assessment events deterministically rebuilt into a 6-dimension mastery snapshot and FSRS-6 review schedule.
3. **Exam Governance (`courses/<slug>/EXAMRULES.md`)** — Exam dates, language, rigor level, required modalities, allowed aids, and professor traps loaded before every study, practice, or review turn.

<p align="center">
  <img src="assets/learning-loop.svg" alt="Study Harness active university pedagogy loop and 6-dimension student model" width="100%" />
</p>

---

## Student Interfaces

Study Harness ships **two synchronized local interfaces** powered by the exact same deterministic Python engine — never raw JSON walls or hallucinated metrics:

### 1. Local Web Studio (`web/` — FastAPI + React 19)
Launch `./web/start.sh` and open `http://127.0.0.1:8000` (localhost-only with `TrustedHostMiddleware` + Origin guards):

| Destination | What You Do There |
| :--- | :--- |
| **Oggi** *(Daily Focus)* | Calm status bar (exam readiness, countdown, streak), **one primary CTA** (*Start today's session* via `Enter`), and your top 5 priority topics (expandable to all). |
| **Studia** *(Focus Player)* | Single-column active-recall player with progressive hints (`H`), instant answer reveal (`Space`), **4 natural rating buttons** (`1 Ripeti` · `2 Difficile` · `3 Bene` · `4 Facile`) showing exact FSRS-6 next-review intervals, automatic advance, and 1-click grade correction (`Z`) backed by append-only `log-override`. |
| **Percorso** *(Concept Map & Exam)* | **General Concept Map** with minimalist title-only nodes on a connected vertical roadmap spine, instant switching between **Chronological Order** *(as covered in lectures/chapters)* and **Study Order (`Before → After`)** *(prerequisite sequence)*, hover dependency highlights, non-blocking **Quick-Peek** panel, optional **Full Concept Network** SVG DAG, and a simplified 3-field Exam Setup. |

### 2. Zero-Server Course Hub (`student.py dashboard`)
Prefer zero local processes? Every `/ingest-course`, `/study-session`, and `/review-queue` run automatically renders a self-contained single-file HTML/SVG **Course Hub** (`course_dashboard.html`) — opened directly in the Antigravity side pane or in any browser (`--open`) with the same Chronological / Study-Order roadmap and anti-spoiler notes.

---

## Core Capabilities

| Pillar | What Study Harness Enforces |
| :--- | :--- |
| **Multimodal Ingestion** | Scans `PDF`, handwritten `PNG`/`JPEG` notes, `Markdown`/`LaTeX`, and past exams via 3-call Poppler page triage (`blank_or_cover`, `digital_text_clean`, `visual_or_math_heavy`), bounded chunking, selective PNG rendering, and a **100% page-coverage Anomaly Report**. |
| **Source Authority Separation** | Maps folder provenance strictly (`sources/professor/` → `professor`, `sources/exams/` → `professor_exam`, `sources/external/` → `external`). External intuition is tagged `[External context]` in chat and never silently overrides professor notation. |
| **Course KB & Concept Maps** | Two-tier model (`concepts`, `propositions`, `chains`, `problems`) with pure-Python bilingual BM25 deduplication (`k1=1.2, b=0.75`), proof-preserving chain simplification, cycle-checked DAGs, and automatic chronological module grouping (`7 ± 2` chunking for long slide decks). |
| **Active Pedagogy & 6 Modalities** | One reasoning step per turn across `recall`, `explanation`, `derivation`, `problem_solving`, `application`, and `transfer` — including handwritten photo grading directly in chat. |
| **Anti-Hindsight Grading & Overrides** | Locks expected criteria and traps into `rubrics_committed.jsonl` **before** grading, appends immutable events to `assessments.jsonl`, emits an auditable 1-line receipt, and logs disputes via append-only `log-override`. |
| **Clean-Room FSRS-6 + Exam Capping** | Pure-Python 21-parameter FSRS-6 (`04:00` day rollover, `S_MIN = 0.01`, same-day short-term stability) with exam-deadline interval capping (`R(exam) >= 0.92`, final buffer days), 6-factor priority ranking, and anti-repeat modality rotation. |

> [!IMPORTANT]
> **Hard deterministic boundary**: Your AI harness handles reasoning, vision, and Socratic dialogue via `AGENTS.md` / `CLAUDE.md` / `.agents/` / `.claude/`, while **every state write** to `kb/` and `student/` flows exclusively through `scripts/*.py` with atomic cross-platform writes (`fsync` + `os.replace` + POSIX `dir_fd` `fsync` / Windows lock-retry), per-course `.lock` files (`flock` / `msvcrt`), UTF-8 I/O, and fail-closed `schema_version: 1` checks.

---

## Supported Agent Harnesses

Works out of the box across major agentic coding harnesses on **Linux, macOS, and Windows** (zero Unix symlinks required):

| Harness | Auto-Loaded Instructions | Discovered Skills | Course Hub Output |
| :--- | :--- | :--- | :--- |
| **Google Antigravity** (`agy` / IDE) | `AGENTS.md` + `.agents/rules/tutor-core.md` | `.agents/skills/*` (`/ingest-course`, `/study-session`, `/review-queue`) | Side-pane artifact (`<artifact_dir>/course_dashboard.html`) |
| **OpenAI Codex** (`codex` / App) | `AGENTS.md` → `.agents/rules/tutor-core.md` | `.agents/skills/*` (`$ingest-course`, `$study-session`, `$review-queue`) | `courses/<slug>/course_dashboard.html` (`--open`) |
| **Claude Code** (`claude`) | `CLAUDE.md` (`@AGENTS.md` + `@.agents/rules/tutor-core.md`) | `.claude/skills/*` (`/ingest-course`, `/study-session`, `/review-queue`) | `courses/<slug>/course_dashboard.html` (`--open`) |
| **OpenCode** (`opencode`) | `AGENTS.md` → `.agents/rules/tutor-core.md` | `.agents/skills/*` | `courses/<slug>/course_dashboard.html` (`--open`) |
| **Pi** (`pi-coding-agent`) | `AGENTS.md` → `.agents/rules/tutor-core.md` | `.agents/skills/*` (`/skill:ingest-course`, `/skill:study-session`, `/skill:review-queue`) | `courses/<slug>/course_dashboard.html` (`--open`) |

---

## Architecture

<p align="center">
  <img src="assets/architecture.svg" alt="Study Harness end-to-end deterministic architecture" width="100%" />
</p>

### Repository Layout

```text
study-harness/
├── AGENTS.md                                 # Cross-harness instructions (Antigravity, Codex, OpenCode, Pi)
├── CLAUDE.md                                 # Claude Code instructions (@AGENTS.md + @.agents/rules/tutor-core.md)
├── .agents/
│   ├── rules/tutor-core.md                   # Always-on epistemic, authority, rubric & receipt contract
│   └── skills/                               # Canonical Agent Skills (ingest-course, study-session, review-queue)
├── .claude/skills/                           # Windows-safe skill forwarders for Claude Code
├── scripts/                                  # 4 deterministic pure-Python CLI scripts
│   ├── ingest.py                             # doctor, scan, plan, render, report (Poppler triage)
│   ├── kb.py                                 # init, commit, candidates, show, search, validate-dag
│   ├── student.py                            # commit-rubric, log-assessment, log-override, rebuild, status, verify, dashboard
│   └── schedule.py                           # recommend, explain (clean-room FSRS-6 + exam capping)
├── web/                                      # Optional local Web Studio (FastAPI + React 19 + Tailwind v4)
│   ├── api.py                                # Localhost-only API wrapping scripts/*.py (zero duplicated logic)
│   ├── start.sh                              # Single-command build, launch & clean shutdown (./web/start.sh)
│   └── frontend/                             # React SPA: Oggi, Studia (Focus Player), Percorso (Concept Map + Exam)
├── assets/
│   ├── dashboard.html                        # Zero-server Course Hub HTML/SVG template
│   └── {banner,architecture,learning-loop}.svg
├── courses/
│   ├── _template/EXAMRULES.md                # Starter governance template (tracked)
│   └── <slug>/                               # Local course data (gitignored by default)
├── tests/                                    # unittest / pytest suites (test_{ingest,kb,schedule,student,web_api}.py)
└── docs/BLUEPRINT.md                         # Full schemas, 6-dimension math & FSRS-6 specification
```

---

## Quick Start

### Prerequisites

- **Any supported AI agent harness**: Google Antigravity (`agy`), OpenAI Codex (`codex`), Claude Code (`claude`), OpenCode (`opencode`), or Pi (`pi`).
- **Python 3.12+** with **`PyYAML`** (`python3` on Linux/macOS; `python` or `py -3` on Windows).
- **Poppler CLI utilities**: `pdfinfo`, `pdftotext`, `pdftoppm`, `pdfimages` (auto-discovered on Windows across `PATH`, `POPPLER_PATH`, WinGet, Scoop, and Chocolatey).
- *(Optional, for the Local Web Studio)*: **Node.js 20+** and a `.venv` with `fastapi` + `uvicorn`.

```bash
# Ubuntu / Debian
sudo apt-get update && sudo apt-get install -y poppler-utils python3-yaml

# macOS (Homebrew)
brew install poppler && python3 -m pip install pyyaml
```

```powershell
# Windows (PowerShell)
winget install Python.Python.3.12 oschwartz10612.Poppler
python -m pip install pyyaml
```

### 1. Clone & Verify Environment

```bash
git clone https://github.com/vincenzopioaltieri/study-harness.git
cd study-harness
python3 scripts/ingest.py doctor   # On Windows: python scripts/ingest.py doctor
```

Confirm `"ok": true`.

### 2. Create a Course & Add Materials

```bash
python3 scripts/kb.py init numerical-analysis
```

Drop your materials inside `courses/numerical-analysis/sources/{professor,exams,external}/` (automatically gitignored) and configure `courses/numerical-analysis/EXAMRULES.md` — either directly in Markdown or via the guided **Percorso → Esame & Corso** UI.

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

### 3. *(Optional)* Launch the Local Web Studio

```bash
python3 -m venv .venv
.venv/bin/pip install fastapi uvicorn pyyaml httpx pytest
npm --prefix web/frontend install
./web/start.sh          # Builds frontend if needed and serves http://127.0.0.1:8000
```

Use `./web/start.sh --dev` for Vite HMR + FastAPI `--reload`, and `./web/start.sh --stop` for clean shutdown.

---

## Daily Workflows

Open the repository in your agent harness and invoke the three Skills naturally or by command:

### 1. Ingest Course Materials (`/ingest-course`)
> *"Ingest all new materials in `numerical-analysis` using `/ingest-course`."*

Scans new files by SHA-256, triages PDF pages via Poppler, reads visual/math pages in bounded chunks, deduplicates via bilingual BM25 (`kb.py candidates`), commits atomically, verifies 100% page coverage, and refreshes the Course Hub.

### 2. Guided Study & Photo Grading (`/study-session`)
> *"Start a `/study-session` for `numerical-analysis`."*

Opens with exam countdown, readiness, and clickable topic choices, then guides you one step per turn (`Probe → Plan DAG → Predict → Teach → Check → R0–R5 Practice`). Upload photos of handwritten derivations directly in chat; every graded check pre-commits a rubric and prints an auditable 1-line receipt:

```text
[evt_019a2f08a410 | c_condition_number (derivation) | q=3 R1 | mastery=0.2250 (emerging) | due=2026-11-25T04:00:00+01:00]
```

Dispute any grade or misconception in chat to log an immediate append-only `assessment_override` without mutating history.

### 3. Prioritized Exam Revision (`/review-queue`)
> *"Run my `/review-queue` for `numerical-analysis`."*

Drills overdue and high-priority concepts with automatic **modality rotation**, active misconception targeting, and a post-session readiness delta.

---

## CLI & Auditing

Every query, dashboard snapshot, and integrity check is directly scriptable:

```bash
# Readiness, mastery tiers & due count
python3 scripts/student.py status --course <slug>

# Top 5 study/review priorities & 6-factor score explanation
python3 scripts/schedule.py recommend --course <slug> --limit 5
python3 scripts/schedule.py explain --course <slug> --concept <concept_id>

# Full course integrity audit (schemas, hashes, DAG acyclicity, ledger parity)
python3 scripts/student.py verify --course <slug>

# Render the zero-server Course Hub HTML snapshot
python3 scripts/student.py dashboard --course <slug> --out courses/<slug>/course_dashboard.html --open
```

<details>
<summary><strong>Full CLI Reference (all 4 scripts)</strong></summary>

*(All `--course` commands also accept `[--root <courses_dir>]`; on Windows use `python` and prefer `--input .scratch/payload.tmp-json` over piped `--stdin`.)*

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
| `python3 scripts/kb.py show --course <slug> [--concept <id>]` | Inspect course KB counts or a specific concept with propositions, chains, and problems. |
| `python3 scripts/kb.py search --course <slug> --query "<text>" [--limit 5]` | Search the Course KB via bilingual BM25. |
| `python3 scripts/kb.py validate-dag --course <slug> [--stdin \| --input <path>]` | Validate acyclicity of the Course KB graph or a Mermaid flowchart DAG. |

#### `scripts/student.py`
| Command | Purpose |
| :--- | :--- |
| `python3 scripts/student.py commit-rubric --course <slug> (--stdin \| --input <path>)` | Pre-commit immutable grading criteria and common traps before grading. |
| `python3 scripts/student.py log-assessment --course <slug> (--stdin \| --input <path>) [--now <ISO>]` | Validate invariants, append assessment, rebuild state, print 1-line receipt. |
| `python3 scripts/student.py log-override --course <slug> (--stdin \| --input <path>) [--now <ISO>]` | Re-validate patched fields, append immutable override, rebuild state, print receipt. |
| `python3 scripts/student.py rebuild --course <slug> [--now <ISO>]` | Deterministically replay ledgers into unified 6-dimension `student/state.json`. |
| `python3 scripts/student.py status --course <slug>` | Print exam countdown, `course_exam_readiness`, tier counts, and due summary. |
| `python3 scripts/student.py verify --course <slug>` | Run full course integrity audit (exit code `0` iff `"ok": true`). |
| `python3 scripts/student.py dashboard --course <slug> [--out <path>] [--open] [--now <ISO>]` | Render the read-only Course Hub HTML (`--out` writes atomically; `--open` launches browser). |

#### `scripts/schedule.py`
| Command | Purpose |
| :--- | :--- |
| `python3 scripts/schedule.py recommend --course <slug> [--limit N] [--now <ISO>]` | Rank concepts by 6-factor composite priority with recommended modality. |
| `python3 scripts/schedule.py explain --course <slug> --concept <id> [--now <ISO>]` | Print exact 6-factor score breakdown and exam-capping explanation for one concept. |

</details>

### Running the Test Suite

```bash
# Core stdlib unittest suite
python3 -m unittest discover -s tests -v

# Full suite including FastAPI local web API tests
.venv/bin/pytest -q

# Frontend TypeScript check & production build
npm --prefix web/frontend run typecheck && npm --prefix web/frontend run build
```

---

## Credits & Licensing

- **Clean-Room Pedagogical Inspiration**: Study Harness draws conceptual inspiration from LearnHarness (`AGPL-3.0`) regarding active tutoring phases, pre-committed criteria, `R0–R5` hint ladders, and reasoning chains. **Study Harness is an independent clean-room implementation**: all Python scripts, schemas, web UI, rules, and skills were authored from scratch with zero copied source code or prompt text.
- **FSRS-6 Open Specification**: [`scripts/schedule.py`](scripts/schedule.py) implements the 21-parameter **open-spaced-repetition FSRS-6 specification** clean-room in pure Python, verified in [`tests/test_schedule.py`](tests/test_schedule.py) to `<= 1e-6` parity against MIT-licensed `py-fsrs` reference vectors.
- **License**: Released under the [MIT License](LICENSE). Copyright (c) 2026 `vincenzopioaltieri`.

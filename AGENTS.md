# Tutor Studio Agent Instructions

Antigravity-native adaptive university learning harness. Design specification: [`docs/BLUEPRINT.md`](docs/BLUEPRINT.md).

## Stack & Layout
- **Runtime**: Python 3.12+ (stdlib + `PyYAML` + system Poppler `pdfinfo`, `pdftotext`, `pdftoppm`, `pdfimages`).
- **Antigravity layer**: `.agents/rules/tutor-core.md` (always-on, `<6 KB`) and 3 Skills under `.agents/skills/{ingest-course,study-session,review-queue}/`.
- **Deterministic CLI**: 4 pure-Python scripts under `scripts/{kb,ingest,student,schedule}.py` (no web server, Electron shell, SQLite, or external AI SDK).
- **Tests**: `tests/test_{kb,ingest,student,schedule}.py` written with stdlib `unittest` (runnable via `pytest` or `python3 -m unittest`).
- **Course data**: `courses/<slug>/` holding `EXAMRULES.md`, read-only `sources/{professor,exams,external}/`, `kb/{ingest_manifest.json, concepts.jsonl, propositions.jsonl, chains.jsonl, problems.jsonl}`, and `student/{rubrics_committed.jsonl, assessments.jsonl, state.json}`.

## Test & Verification Commands
- Full test suite: `pytest -q` (fallback when `pytest` is absent: `python3 -m unittest discover -s tests`)
- Single module: `pytest tests/test_kb.py` (or `python3 -m unittest tests/test_kb.py`)
- Environment preflight: `python3 scripts/ingest.py doctor`
- Course integrity audit: `python3 scripts/student.py verify --course <slug>`

## v0.1 Scope & Hard Constraints
- **Minimal footprint (`<= 4` scripts, `<= 4` Skills)**: Keep all deterministic logic inside `scripts/{kb,ingest,student,schedule}.py` and all workflows inside the 3 v0.1 Skills + 1 Rule.
- **Clean-room licensing**: Author all Python code, rules, and prompts from scratch (zero copying from AGPL-3.0 LearnHarness); implement FSRS-6 from the open specification and verify parity ($\le 10^{-6}$) against MIT `py-fsrs` reference vectors.
- **Script-only state writes**: Mutate `kb/` and `student/` exclusively through `scripts/*.py` using atomic writes (`fsync` + `os.replace` + POSIX `dir_fd` `fsync`) and per-course `.lock`. Treat `sources/` as read-only and `student/{rubrics_committed,assessments}.jsonl` as append-only (log corrections via `student.py log-override`).
- **Schema discipline**: Keep `"schema_version": 1` on every record, `student/state.json` unified, and ingestion anomalies inside `kb/ingest_manifest.json` `issues[]`. Defer v0.2+ scope (`exam-sim`, `.agents/hooks.json`, `merged_into`, `scope_tags`, `scheduler_config.json`, `session_state.json`, binary `submissions/` archive, SQLite read index).

## Blueprint Reference Pointer
Read [`docs/BLUEPRINT.md`](docs/BLUEPRINT.md) before editing or implementing when your task touches:
- **Schemas & `EXAMRULES.md` frontmatter**: Section 3 (worked `state.json` parity values, ID regexes, enums).
- **PDF ingestion & BM25 audit**: Section 5 (3-call Poppler triage, 3–5/6–10 page chunking, proof-preserving `simplify_chains`).
- **Assessment invariants & 6-dim mastery**: Sections 6–7 (conditional `rubric_commit_id`, merged override validation, shrinkage & misconception resolution).
- **FSRS-6, exam capping & priority ranking**: Section 8 (`S_MIN = 0.01`, past-exam guard, rating priority chain, modality rotation).
- **Milestones**: Section 10 (M1–M4 v0.1 sequence and exit criteria).

## Agent skills

### Issue tracker

Issues and specs live as local markdown files under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Uses the five default canonical triage labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` and `docs/adr/` at repo root, created lazily). See `docs/agents/domain.md`.

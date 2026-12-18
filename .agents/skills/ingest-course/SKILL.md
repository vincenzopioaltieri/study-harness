---
name: ingest-course
description: >-
  Use when adding, scanning, indexing, or updating course materials (PDFs,
  handwritten photo notes, Markdown/LaTeX files, or past exams) into a
  course Knowledge Base under courses/<slug>/kb/.
---

# Course Ingestion Workflow

Ingest course sources into `courses/<slug>/kb/` using bounded multimodal reading, serial BM25 deduplication, and deterministic CLI commits.

## Operating Guardrails

- Ensure [`.agents/rules/tutor-core.md`](../../rules/tutor-core.md) is loaded in context (read it once if your harness does not auto-inject `.agents/rules/`).
- Treat `courses/<slug>/sources/` as strictly read-only.
- Write to `courses/<slug>/kb/` and `courses/<slug>/student/` exclusively through `scripts/ingest.py`, `scripts/kb.py`, and `scripts/student.py` (use `python3` on Linux/macOS or `python` on Windows; on Windows PowerShell / `cmd.exe`, pass JSON payloads via `--input <utf8_json_file>` instead of shell-piped `--stdin`).
- Read PDFs strictly in planned page chunks via `ingest.py render` and your harness's multimodal image/file reader (`read_file` / `Read` / vision tool) on cached PNGs (plus `pdftotext` for clean digital text pages). Keep whole PDFs out of single file-read calls.
- Run `kb.py candidates` and `kb.py commit` strictly serially per course.

## Workflow

### 1. Preflight & Course Context

1. Confirm `courses/<slug>/EXAMRULES.md` exists (if missing, run `python3 scripts/kb.py init <slug>` or `python` on Windows), then read it to note `exam_language`, `material_languages`, and `rigor_level`.
2. Run `python3 scripts/ingest.py doctor` (`python` on Windows) if Poppler availability (`pdfinfo`, `pdftotext`, `pdftoppm`, `pdfimages`) has not been verified in this environment (on Windows, `ingest.py` also checks `POPPLER_PATH` and standard WinGet/Scoop/Chocolatey Poppler paths).

Done when `EXAMRULES.md` is loaded and required CLI tools are confirmed healthy.

### 2. Scan Sources & Plan Bounded Chunks

1. Run `python3 scripts/ingest.py scan --course <slug>` to hash files (`SHA-256`), map source authority by folder, detect duplicates, and triage PDF pages.
2. Run `python3 scripts/ingest.py plan --course <slug>` (use `--source <source_id>` and `--pages A-B` to slice large textbooks).
3. Read `courses/<slug>/kb/ingest_manifest.json` to map each pending `source_id` to its `sha256` and `rel_path` (required for `provenance[]`).

Done when every pending chunk has its `chunk_id`, `source_id`, `sha256`, `rel_path`, and `authority` resolved.

### 3. Bounded Multimodal Extraction

Load [`.agents/skills/ingest-course/references/extraction-rubric.md`](references/extraction-rubric.md) before extracting. Handle each planned chunk by `file_type`:

- **`pdf` chunk**: Run `python3 scripts/ingest.py render --course <slug> --source <source_id> --pages A-B --dpi 150` using the chunk's min–max `pages`, then inspect every rendered PNG via your multimodal file/image reader (`read_file` / `Read`). On blurry subscripts or handwriting, retry with `--dpi 200`. For `triage == "digital_text_clean"` chunks, you may also read extracted text via `pdftotext -f A -l B courses/<slug>/<rel_path> -` (using the `tools.pdftotext` binary path from `ingest.py doctor` if Poppler is outside `PATH` on Windows) and render only equation/table/diagram pages.
- **`image` chunk**: Inspect each `sources[].rel_path` in the batch (`3–5` images) via your multimodal file/image reader.
- **`markdown` chunk**: Read `text`, `line_start`, and `line_end` directly from the `plan` JSON output.

**Optional parallel fan-out (`> 15` pending PDF pages / `> 3` pending chunks)**:
If your harness supports read-only subagents (e.g., Antigravity `research`, Claude Code / OpenCode `Task` subagents), dispatch read-only workers on disjoint chunks with [`.agents/skills/ingest-course/references/extraction-rubric.md`](references/extraction-rubric.md), the chunk JSON, `sha256`, and rendered PNG paths. Subagents return proposed JSON only (`concepts`, `propositions`, `chains`, `problems`, `page_issues`) and perform zero writes. Otherwise extract chunks sequentially in the main session.

Done when every pending chunk has structured extraction JSON with exact `provenance` and explicit `page_issues` for any unreadable or ambiguous regions.

### 4. Isolated Serial BM25 Audit & Commit

Process chunks **one at a time**:

1. **BM25 Candidate Lookup**: Pass only the chunk's proposed items via `--stdin` (POSIX) or `--input <temp_json>` (Windows / multi-line):
   ```bash
   python3 scripts/kb.py candidates --course <slug> --stdin --top-k 5
   ```
2. **Isolated Deduplication**: Compare only the proposed items against the returned top-5 BM25 candidates (`create_new` vs `merge_into:<id>`). When merging into an existing concept, reuse its existing `concept_id` and contribute new `aliases`, `prerequisites`, and `provenance` (`kb.py commit` folds concepts by `concept_id`).
3. **Atomic Commit**: Pass the audited payload with `"review_status": "unverified"` and `"checkpoint"` via `--stdin` or `--input <temp_json>`:
   ```bash
   python3 scripts/kb.py commit --course <slug> --stdin
   ```
   - When a chunk defines both new propositions and chains referencing those new propositions, commit `concepts` + `propositions` first to obtain the returned `prop_ids[]`, then commit `chains` + `checkpoint`.
   - For multi-image `image` batches (`len(sources) > 1`), include one `checkpoint` commit per `source_id` in `sources[]` so every image file marks `"completed"`.

Done when `plan --course <slug>` reports `chunk_count: 0` (or the requested `--source`/`--pages` slice is committed).

### 5. Coverage Gate, State Sync & Anomaly Report

1. Assert 100% page coverage and format the Anomaly Report:
   ```bash
   python3 scripts/ingest.py report --course <slug> --markdown
   ```
2. Rebuild student state, run the full integrity audit, and refresh the Course Hub:
   ```bash
   python3 scripts/student.py rebuild --course <slug>
   python3 scripts/student.py verify --course <slug>
   python3 scripts/student.py dashboard --course <slug> --out <dashboard_out_path>
   ```
   (Use `<artifact_dir>/course_dashboard.html` with `UserFacing: true` in Antigravity, or `courses/<slug>/course_dashboard.html` in Codex, Claude Code, OpenCode, and Pi.)
3. Present a concise summary to the student: committed counts (`concepts`, `propositions`, `chains`, `problems`), page-coverage status (`PASS`/`FAIL`), integrity check status, every open item from the Anomaly Report for spot-checking, and the refreshed `course_dashboard.html` artifact/path.

Done when `report` confirms 100% page coverage, `verify` returns `ok: true`, and the summary is shown to the student.

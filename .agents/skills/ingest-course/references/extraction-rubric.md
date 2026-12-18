# Course KB Extraction & BM25 Audit Rubric

Reference consulted during `ingest-course` extraction and serial deduplication.

## 1. Concept Granularity (`~40–120` Concepts per Course)

- Target one testable skill or theorem family per concept (for example `c_condition_number` or `c_matrix_norms`), never an entire chapter and never a single symbol.
- Use stable lowercase snake-case IDs matching `^c_[a-z0-9_]{2,48}$`.
- Populate bilingual `aliases[]` (e.g., English and Italian terms from `EXAMRULES.md` `material_languages`) so BM25 catches cross-language duplicates.
- Set `prerequisites[]` strictly to foundational concept IDs with zero cycles (`kb.py commit` rejects cycles).
- Set `supported_modalities[]` from `{"recall", "explanation", "derivation", "problem_solving", "application", "transfer"}`.
- Calibrate `exam_relevance` and `difficulty_prior` in `[0.0, 1.0]`.

## 2. Source Authority & Epistemic Fidelity

Map `source_authority` and `provenance[].authority` strictly from the source folder:

| Source Folder | Authority | Extraction Rule |
|---|---|---|
| `sources/professor/` | `"professor"` | Canonical definitions, hypotheses, notation, and proof style. |
| `sources/exams/` | `"professor_exam"` | Canonical exam problems, wording, and grading traps. |
| `sources/external/` | `"external"` | Supplementary intuition/examples; never override professor notation or hypotheses. |

Always commit newly extracted records with `"review_status": "unverified"`.

## 3. Multimodal Transcription & Anti-Hallucination

- **Math notation**: Transcribe formulas into clean LaTeX preserving exact professor symbols, norms, indices, domains, and quantifiers (`\forall`, `\exists`, invertibility/symmetry/positive-definiteness hypotheses).
- **Tables**: Summarize structured comparisons as compact Markdown tables inside concept `summary` or proposition `statement`, recording boundary conditions and column invariants.
- **Diagrams & plots**: Describe nodes, directed edges, axes, scales, asymptotes, monotonicity, and regime transitions in explicit prose.
- **Flag uncertainty instead of guessing**: If handwriting, subscripts, margins, or diagrams remain clipped, smudged, or ambiguous after a `--dpi 200` re-render, omit guessed claims and record a `checkpoint.page_issues[]` entry:
  - `issue_type`: `"unreadable_page"` | `"ambiguous_math"` | `"truncated_diagram"` | `"low_confidence_extraction"`
  - `severity`: `"warning"` | `"error"`
  - `page`: 1-based `int` for PDFs, or `null` for single images/Markdown
  - `details`: exact description of the region and uncertainty for student spot-checking

## 4. Exact CLI Payloads (`scripts/kb.py`)

### `ProvenanceRef` Sub-Schema

Every `concepts[]`, `propositions[]`, `chains[]`, and `problems[]` item requires a non-empty `provenance[]` list:

```json
{
  "source_id": "src_a19f02bc1188",
  "rel_path": "sources/professor/lecture_03.pdf",
  "sha256": "<64-char hex sha256 from kb/ingest_manifest.json>",
  "authority": "professor",
  "locator": {
    "type": "pdf_page",
    "page": 7,
    "section": "2.3",
    "visual_elements": ["equation", "diagram"]
  },
  "extraction_confidence": "high"
}
```

Valid `locator` objects by `type`:
- `"pdf_page"`: `{"type": "pdf_page", "page": 7, "section": "2.3", "visual_elements": ["equation"]}`
- `"markdown"`: `{"type": "markdown", "line_start": 10, "line_end": 42, "section": "## 2.3"}`
- `"image"`: `{"type": "image", "width": 1600, "height": 1200}`

### `kb.py candidates` Input (`--stdin` or `--input .scratch/cand.tmp-json`)

```json
{
  "concepts": [{"title": "Matrix Condition Number", "summary": "...", "aliases": ["numero di condizionamento"]}],
  "propositions": [{"statement": "For nonsingular A, ||dx||/||x|| <= kappa(A) ||db||/||b||.", "aliases": []}],
  "problems": [{"prompt_summary": "Compute kappa_inf(A_eps) and bound relative error."}]
}
```

### `kb.py commit` Input (`--stdin` or `--input .scratch/commit.tmp-json`)

```json
{
  "concepts": [
    {
      "concept_id": "c_condition_number",
      "title": "Matrix Condition Number",
      "summary": "Sensitivity of Ax=b bounded by kappa(A) = ||A|| ||A^-1||.",
      "aliases": ["numero di condizionamento"],
      "prerequisites": ["c_matrix_norms"],
      "supported_modalities": ["recall", "explanation", "derivation", "problem_solving", "transfer"],
      "exam_relevance": 0.95,
      "difficulty_prior": 0.65,
      "source_authority": "professor",
      "review_status": "unverified",
      "provenance": []
    }
  ],
  "propositions": [
    {
      "concept_ids": ["c_condition_number"],
      "kind": "theorem",
      "statement": "For nonsingular A and b != 0, ||dx||/||x|| <= kappa(A) ||db||/||b||.",
      "aliases": ["perturbation bound RHS"],
      "source_authority": "professor",
      "review_status": "unverified",
      "provenance": []
    }
  ],
  "chains": [
    {
      "concept_id": "c_condition_number",
      "kind": "derivation",
      "premises": ["p_11a0bc9012ef", "p_22d4fe8091ab"],
      "conclusion": "p_4c89e1a03f12",
      "justification": "Apply norm submultiplicativity to dx = A^-1 db and ||b|| <= ||A|| ||x||.",
      "source_authority": "professor",
      "review_status": "unverified",
      "provenance": []
    }
  ],
  "problems": [
    {
      "concept_ids": ["c_condition_number"],
      "modality": "problem_solving",
      "source_authority": "professor_exam",
      "exam_date_ref": "2026-01-20",
      "difficulty_prior": 0.75,
      "prompt_summary": "Given 2x2 ill-conditioned A_eps and perturbed b, bound relative forward error.",
      "solution_outline": "Invert A_eps analytically and apply ||A_eps||_inf ||A_eps^-1||_inf.",
      "review_status": "unverified",
      "provenance": []
    }
  ],
  "checkpoint": {
    "source_id": "src_a19f02bc1188",
    "chunk_id": "chk_0123456789ab",
    "pages": [7, 8],
    "page_issues": [
      {
        "page": 8,
        "issue_type": "ambiguous_math",
        "severity": "warning",
        "details": "Exponent on perturbed matrix norm clipped at right margin after 200 DPI re-render."
      }
    ]
  }
}
```

Valid enums:
- `propositions[].kind`: `"definition"` | `"theorem"` | `"formula"` | `"procedure"` | `"fact"` | `"counterexample"`
- `chains[].kind`: `"proof_step"` | `"derivation"` | `"causal"` | `"algorithmic"` (`simplify_chains()` preserves all intermediate `"proof_step"` and `"derivation"` chains)
- `prop_id`, `chain_id`, `problem_id`: optional on input (auto-minted as `p_<12hex>`, `ch_<12hex>`, `pr_<12hex>`); `chains[].premises[]` and `chains[].conclusion` must already be valid `p_<12hex>` IDs (commit new `propositions` first to read minted `prop_ids[]` from the JSON response, then commit `chains` + `checkpoint`).

## 5. BM25 Audit Decision Rules

- **`merge_into:<existing_id>`**: When a BM25 candidate shares the same mathematical definition, theorem, or exam exercise (including `en`/`it` translations), reuse the existing `concept_id` (or omit a duplicate proposition/problem). Updating an existing concept via `kb.py commit` appends new `aliases[]`, `prerequisites[]`, and `provenance[]` automatically.
- **`create_new`**: Only when no candidate matches the same core testable skill or atomic statement.

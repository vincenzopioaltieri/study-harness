"""Unit tests for scripts/kb.py."""

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


class StorageAndLockingTests(unittest.TestCase):
    def test_slug_validation_and_symlink_traversal_rejected(self) -> None:
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            courses_root.mkdir()
            outside = Path(tmp) / "outside"
            outside.mkdir()
            symlink_created = False
            try:
                (courses_root / "escape").symlink_to(outside, target_is_directory=True)
                symlink_created = True
            except OSError as exc:
                if os.name != "nt" or getattr(exc, "winerror", None) != 1314:
                    raise

            self.assertEqual(
                kb.resolve_course_dir(courses_root, "numerical_methods"),
                courses_root.resolve() / "numerical_methods",
            )
            self.assertEqual(
                kb.resolve_course_dir(courses_root, "calcolo-numerico-1"),
                courses_root.resolve() / "calcolo-numerico-1",
            )
            for bad in ("../evil", ".hidden", "a/b", "BadCaps", "_template", ""):
                with self.assertRaises(ValueError):
                    kb.resolve_course_dir(courses_root, bad)
            if symlink_created:
                with self.assertRaises(ValueError):
                    kb.resolve_course_dir(courses_root, "escape")

    def test_atomic_json_and_jsonl_roundtrip_and_fail_closed_version(self) -> None:
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "state.json"
            payload = {"schema_version": 1, "course_slug": "demo", "concepts": {}}
            kb.atomic_write_json(target, payload)

            self.assertEqual(kb.read_json(target), payload)
            leftovers = list(root.glob("*.tmp-*"))
            self.assertEqual(leftovers, [])

            bad_target = root / "future.json"
            kb.atomic_write_json(bad_target, {"schema_version": 2, "x": 1})
            with self.assertRaises(ValueError):
                kb.read_json(bad_target)

            log_path = root / "concepts.jsonl"
            rec = {"schema_version": 1, "concept_id": "c_norms"}
            kb.append_jsonl(log_path, rec)
            self.assertEqual(kb.read_jsonl(log_path), [rec])

            with self.assertRaises(ValueError):
                kb.append_jsonl(log_path, {"schema_version": 2, "concept_id": "c_bad"})

            log_path.write_text(json.dumps({"schema_version": 2}) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                kb.read_jsonl(log_path)

    def test_course_lock_blocks_competing_exclusive_lock(self) -> None:
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            course_dir = Path(tmp) / "demo"
            course_dir.mkdir()
            with kb.course_lock(course_dir, exclusive=True):
                with self.assertRaises(OSError):
                    with kb.try_lock_exclusive_nb(course_dir / ".lock"):
                        pass


class CourseInitTests(unittest.TestCase):
    def test_init_scaffolds_course_and_rejects_duplicates_or_bad_slugs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            courses_root.mkdir()

            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "kb.py"), "init", "numerical_methods", "--root", str(courses_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            receipt = json.loads(proc.stdout)
            self.assertEqual(receipt["course_slug"], "numerical_methods")

            course_dir = courses_root / "numerical_methods"
            for rel in (
                "EXAMRULES.md",
                "sources/professor",
                "sources/exams",
                "sources/external",
                "kb/ingest_manifest.json",
                "student/state.json",
            ):
                self.assertTrue((course_dir / rel).exists(), f"Missing {rel}")

            examrules = (course_dir / "EXAMRULES.md").read_text(encoding="utf-8")
            self.assertIn("course_slug: numerical_methods", examrules)

            dup = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "kb.py"), "init", "numerical_methods", "--root", str(courses_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(dup.returncode, 0)

            bad = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "kb.py"), "init", "../evil", "--root", str(courses_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad.returncode, 0)


class ExamRulesTests(unittest.TestCase):
    def _write_examrules(self, course_dir: Path, frontmatter: str, body: str = "# Rules\n") -> None:
        (course_dir / "EXAMRULES.md").write_text(f"---\n{frontmatter.strip()}\n---\n\n{body}", encoding="utf-8")

    def test_parses_initialized_and_full_examrules_with_helpers(self) -> None:
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("numerical_methods", courses_root=courses_root)
            starter = kb.load_exam_rules(course_dir)
            self.assertEqual(starter["course_slug"], "numerical_methods")
            self.assertEqual(starter["desired_retention"], 0.90)
            self.assertIsNone(kb.next_exam_date(starter, today=dt.date(2026, 11, 23)))

            self._write_examrules(
                course_dir,
                """
schema_version: 1
course_slug: numerical_methods
course_title: Numerical Methods
exam_language: en
material_languages: [en, it]
exam_dates:
  - "2027-02-10"
  - "2027-01-15"
modalities_required: [recall, derivation, problem_solving]
rigor_level: proof_and_computation
exam_relevance_overrides:
  c_condition_number: 1.0
priority_weights:
  w_memory: 0.30
  w_exam: 0.25
  w_prereq: 0.15
  w_difficulty: 0.05
  w_inconsistency: 0.10
  w_weakness: 0.15
""",
            )
            rules = kb.load_exam_rules(course_dir)
            self.assertEqual(rules["exam_dates"], [dt.date(2027, 1, 15), dt.date(2027, 2, 10)])
            self.assertEqual(kb.next_exam_date(rules, today=dt.date(2027, 1, 10)), dt.date(2027, 1, 15))
            self.assertEqual(kb.next_exam_date(rules, today=dt.date(2027, 1, 15)), dt.date(2027, 2, 10))
            self.assertIsNone(kb.next_exam_date(rules, today=dt.date(2027, 2, 10)))
            self.assertEqual(kb.effective_exam_relevance(rules, "c_condition_number"), 1.0)
            self.assertEqual(kb.effective_exam_relevance(rules, "c_unlisted", default=0.5), 0.5)

    def test_rejects_invalid_examrules_fields_and_versions(self) -> None:
        import kb

        base = """
schema_version: {ver}
course_slug: demo
course_title: Demo Course
exam_language: en
exam_dates: {dates}
modalities_required: {mods}
rigor_level: proof_and_computation
desired_retention: {ret}
exam_relevance_overrides: {overrides}
priority_weights: {weights}
"""
        cases = [
            {"ver": 2, "dates": "[]", "mods": "[recall]", "ret": "0.9", "overrides": "{}", "weights": "{}"},
            {"ver": 1, "dates": '["2027-99-99"]', "mods": "[recall]", "ret": "0.9", "overrides": "{}", "weights": "{}"},
            {"ver": 1, "dates": "[]", "mods": "[essay]", "ret": "0.9", "overrides": "{}", "weights": "{}"},
            {"ver": 1, "dates": "[]", "mods": "[recall]", "ret": "1.2", "overrides": "{}", "weights": "{}"},
            {"ver": 1, "dates": "[]", "mods": "[recall]", "ret": "0.9", "overrides": "{c_a: 1.5}", "weights": "{}"},
            {"ver": 1, "dates": "[]", "mods": "[recall]", "ret": "0.9", "overrides": "{}", "weights": "{w_bogus: 1.0}"},
            {"ver": 1, "dates": "[]", "mods": "[recall]", "ret": "0.9", "overrides": "{}", "weights": "{w_memory: -0.1}"},
            {"ver": 1, "dates": "[]", "mods": "[recall]", "ret": "0.9", "overrides": "{}", "weights": "{w_memory: 0.0}"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            course_dir = Path(tmp) / "demo"
            course_dir.mkdir()
            for params in cases:
                self._write_examrules(course_dir, base.format(**params))
                with self.assertRaises(ValueError, msg=f"Should reject {params}"):
                    kb.load_exam_rules(course_dir)


def _prov(page: int = 1, source_id: str = "src_a19f02bc1188") -> dict:
    return {
        "source_id": source_id,
        "rel_path": "sources/professor/lecture_01.pdf",
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "authority": "professor",
        "locator": {
            "type": "pdf_page",
            "page": page,
            "section": "1.1",
            "visual_elements": ["equation"],
        },
        "extraction_confidence": "high",
    }


class KnowledgeBaseCommitTests(unittest.TestCase):
    def test_commit_folds_concepts_validates_rejects_cycles_and_updates_manifest(self) -> None:
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("demo", courses_root=courses_root)

            # Seed manifest with 1 PDF having 2 pending pages
            manifest = {
                "schema_version": 1,
                "sources": {
                    "src_a19f02bc1188": {
                        "rel_path": "sources/professor/lecture_01.pdf",
                        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                        "file_type": "pdf",
                        "authority": "professor",
                        "duplicate_paths": [],
                        "page_count": 2,
                        "pages": {
                            "1": {"triage": "digital_text_clean", "char_count": 120, "image_count": 0, "garble_ratio": 0.0, "status": "pending"},
                            "2": {"triage": "visual_or_math_heavy", "char_count": 60, "image_count": 1, "garble_ratio": 0.0, "status": "pending"},
                        },
                        "chunks_completed": [],
                        "status": "pending",
                    }
                },
                "issues": [],
            }
            kb.atomic_write_json(course_dir / "kb" / "ingest_manifest.json", manifest)

            payload_1 = {
                "concepts": [
                    {
                        "concept_id": "c_matrix_norms",
                        "title": "Matrix Norms",
                        "summary": "Operator norms and submultiplicativity.",
                        "aliases": ["norme matriciali"],
                        "prerequisites": [],
                        "supported_modalities": ["recall", "explanation", "derivation"],
                        "exam_relevance": 0.8,
                        "difficulty_prior": 0.4,
                        "source_authority": "professor",
                        "review_status": "unverified",
                        "provenance": [_prov(1)],
                        "created_at": "2026-11-23T18:00:00+01:00",
                    }
                ],
                "propositions": [
                    {
                        "concept_ids": ["c_matrix_norms"],
                        "kind": "definition",
                        "statement": "Induced norm ||A|| = sup_{x!=0} ||Ax||/||x||.",
                        "aliases": ["norma indotta"],
                        "source_authority": "professor",
                        "review_status": "unverified",
                        "provenance": [_prov(1)],
                    }
                ],
                "chains": [],
                "problems": [
                    {
                        "concept_ids": ["c_matrix_norms"],
                        "modality": "problem_solving",
                        "source_authority": "professor_exam",
                        "exam_date_ref": "2026-01-20",
                        "difficulty_prior": 0.7,
                        "prompt_summary": "Compute ||A||_inf for a 2x2 matrix.",
                        "solution_outline": "Take max absolute row sum.",
                        "provenance": [_prov(1)],
                        "review_status": "unverified",
                    }
                ],
                "checkpoint": {
                    "chunk_id": "chk_001",
                    "source_id": "src_a19f02bc1188",
                    "pages": [1],
                },
            }

            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "kb.py"), "commit", "--course", "demo", "--root", str(courses_root), "--stdin"],
                input=json.dumps(payload_1),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout)
            self.assertTrue(res["ok"])
            self.assertEqual(len(res["prop_ids"]), 1)
            self.assertTrue(res["prop_ids"][0].startswith("p_"))
            self.assertTrue(res["problem_ids"][0].startswith("pr_"))

            # Upsert c_matrix_norms with a second alias & provenance; created_at must stay 18:00:00
            payload_2 = {
                "concepts": [
                    {
                        "concept_id": "c_matrix_norms",
                        "title": "Matrix Norms",
                        "summary": "Operator norms, Frobenius norm, and submultiplicativity.",
                        "aliases": ["operator norm"],
                        "prerequisites": [],
                        "supported_modalities": ["recall", "explanation", "derivation", "problem_solving"],
                        "exam_relevance": 0.85,
                        "difficulty_prior": 0.45,
                        "source_authority": "professor",
                        "review_status": "unverified",
                        "provenance": [_prov(2)],
                        "created_at": "2026-11-23T19:00:00+01:00",
                    }
                ],
                "checkpoint": {
                    "chunk_id": "chk_002",
                    "source_id": "src_a19f02bc1188",
                    "pages": [2],
                    "page_issues": [
                        {"page": 2, "issue_type": "ambiguous_math", "severity": "warning", "details": "Subscript faded."}
                    ],
                },
            }
            kb.commit_kb(course_dir, payload_2)
            folded = kb.load_kb(course_dir)
            c = folded["concepts"]["c_matrix_norms"]
            self.assertEqual(c["created_at"], "2026-11-23T18:00:00+01:00")
            self.assertEqual(c["aliases"], ["norme matriciali", "operator norm"])
            self.assertEqual(len(c["provenance"]), 2)

            updated_manifest = kb.read_json(course_dir / "kb" / "ingest_manifest.json")
            self.assertEqual(updated_manifest["sources"]["src_a19f02bc1188"]["status"], "completed")
            self.assertEqual(len(updated_manifest["issues"]), 1)

            # Reject invalid concept ID and cycle
            with self.assertRaises(ValueError):
                kb.commit_kb(course_dir, {"concepts": [{"concept_id": "BAD", "title": "x", "summary": "y", "supported_modalities": ["recall"], "source_authority": "professor", "review_status": "unverified", "provenance": [_prov(1)]}]})

            cyclic = {
                "concepts": [
                    {"concept_id": "c_a", "title": "A", "summary": "A", "prerequisites": ["c_b"], "supported_modalities": ["recall"], "source_authority": "professor", "review_status": "unverified", "provenance": [_prov(1)]},
                    {"concept_id": "c_b", "title": "B", "summary": "B", "prerequisites": ["c_a"], "supported_modalities": ["recall"], "source_authority": "professor", "review_status": "unverified", "provenance": [_prov(1)]},
                ]
            }
            with self.assertRaises(ValueError):
                kb.commit_kb(course_dir, cyclic)

    def test_simplify_chains_preserves_proof_steps_and_deduplicates(self) -> None:
        import kb

        chains = [
            # Identical pair -> should collapse to 1 with unioned provenance
            {
                "schema_version": 1, "chain_id": "ch_111111111111", "concept_id": "c_cond",
                "kind": "derivation", "premises": ["p_000000000001", "p_000000000002"],
                "conclusion": "p_000000000003", "justification": "Step 1",
                "source_authority": "professor", "review_status": "unverified",
                "provenance": [_prov(1)], "created_at": "2026-11-23T18:00:00+01:00",
            },
            {
                "schema_version": 1, "chain_id": "ch_222222222222", "concept_id": "c_cond",
                "kind": "derivation", "premises": ["p_000000000002", "p_000000000001"],
                "conclusion": "p_000000000003", "justification": "Step 1",
                "source_authority": "professor", "review_status": "unverified",
                "provenance": [_prov(2)], "created_at": "2026-11-23T18:01:00+01:00",
            },
            # Intermediate proof_step must NEVER be pruned even if direct chain exists
            {
                "schema_version": 1, "chain_id": "ch_333333333333", "concept_id": "c_cond",
                "kind": "proof_step", "premises": ["p_000000000003"],
                "conclusion": "p_000000000004", "justification": "Step 2",
                "source_authority": "professor", "review_status": "unverified",
                "provenance": [_prov(2)], "created_at": "2026-11-23T18:02:00+01:00",
            },
            # Dominated causal superset [p1, p2] -> p5 vs [p1] -> p5 must prune the superset
            {
                "schema_version": 1, "chain_id": "ch_444444444444", "concept_id": "c_cond",
                "kind": "causal", "premises": ["p_000000000001"],
                "conclusion": "p_000000000005", "justification": "Direct",
                "source_authority": "professor", "review_status": "unverified",
                "provenance": [_prov(3)], "created_at": "2026-11-23T18:03:00+01:00",
            },
            {
                "schema_version": 1, "chain_id": "ch_555555555555", "concept_id": "c_cond",
                "kind": "causal", "premises": ["p_000000000001", "p_000000000002"],
                "conclusion": "p_000000000005", "justification": "Redundant superset",
                "source_authority": "professor", "review_status": "unverified",
                "provenance": [_prov(3)], "created_at": "2026-11-23T18:04:00+01:00",
            },
        ]

        simplified = kb.simplify_chains(chains)
        ids = [c["chain_id"] for c in simplified]
        self.assertEqual(ids, ["ch_111111111111", "ch_333333333333", "ch_444444444444"])
        self.assertEqual(len(simplified[0]["provenance"]), 2)


class Bm25AndQueryTests(unittest.TestCase):
    def test_bm25_bilingual_candidates_search_and_show(self) -> None:
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("demo", courses_root=courses_root)

            kb.commit_kb(
                course_dir,
                {
                    "concepts": [
                        {
                            "concept_id": "c_condition_number",
                            "title": "Matrix Condition Number",
                            "summary": "Sensitivity of Ax=b solution to relative perturbations.",
                            "aliases": ["numero di condizionamento", "condizionamento matriciale"],
                            "prerequisites": [],
                            "supported_modalities": ["recall", "derivation"],
                            "source_authority": "professor",
                            "review_status": "unverified",
                            "provenance": [_prov(1)],
                        },
                        {
                            "concept_id": "c_eigenvalues",
                            "title": "Eigenvalues and Spectral Radius",
                            "summary": "Characteristic roots and spectral radius of square matrices.",
                            "aliases": ["autovalori", "raggio spettrale"],
                            "prerequisites": [],
                            "supported_modalities": ["recall", "explanation"],
                            "source_authority": "professor",
                            "review_status": "unverified",
                            "provenance": [_prov(2)],
                        },
                    ],
                    "propositions": [
                        {
                            "prop_id": "p_111111111111",
                            "concept_ids": ["c_condition_number"],
                            "kind": "theorem",
                            "statement": "Relative RHS perturbation bound: ||dx||/||x|| <= kappa(A) ||db||/||b||.",
                            "aliases": ["stima perturbazione termine noto"],
                            "source_authority": "professor",
                            "review_status": "unverified",
                            "provenance": [_prov(1)],
                        }
                    ],
                },
            )

            # Query in Italian with accents ("condizionamento" / "termine noto") -> must rank c_condition_number #1
            cand_proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "kb.py"), "candidates", "--course", "demo", "--root", str(courses_root), "--stdin"],
                input=json.dumps(
                    {
                        "concepts": [{"title": "Numero di Condizionamento", "summary": "Sensibilità del sistema lineare"}],
                        "propositions": [{"statement": "Stima della perturbazione del termine noto", "aliases": []}],
                    }
                ),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cand_proc.returncode, 0, cand_proc.stderr)
            cands = json.loads(cand_proc.stdout)
            self.assertEqual(cands["concepts"][0]["matches"][0]["id"], "c_condition_number")
            self.assertEqual(cands["propositions"][0]["matches"][0]["id"], "p_111111111111")

            # search --query "autovalori"
            search_proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "kb.py"), "search", "--course", "demo", "--query", "autovalori", "--root", str(courses_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(search_proc.returncode, 0, search_proc.stderr)
            search_res = json.loads(search_proc.stdout)
            self.assertEqual(search_res["matches"][0]["id"], "c_eigenvalues")

            # show --concept c_condition_number
            show_proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "kb.py"), "show", "--course", "demo", "--concept", "c_condition_number", "--root", str(courses_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(show_proc.returncode, 0, show_proc.stderr)
            show_res = json.loads(show_proc.stdout)
            self.assertEqual(show_res["concept"]["concept_id"], "c_condition_number")
            self.assertEqual(len(show_res["propositions"]), 1)


class DagValidationTests(unittest.TestCase):
    def test_validate_dag_cli_checks_mermaid_stdin_and_kb_graph(self) -> None:
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("demo", courses_root=courses_root)
            kb.commit_kb(
                course_dir,
                {
                    "concepts": [
                        {
                            "concept_id": "c_norms",
                            "title": "Norms",
                            "summary": "Vector and matrix norms.",
                            "prerequisites": [],
                            "supported_modalities": ["recall"],
                            "source_authority": "professor",
                            "review_status": "unverified",
                            "provenance": [_prov(1)],
                        },
                        {
                            "concept_id": "c_cond",
                            "title": "Conditioning",
                            "summary": "Condition number.",
                            "prerequisites": ["c_norms"],
                            "supported_modalities": ["derivation"],
                            "source_authority": "professor",
                            "review_status": "unverified",
                            "provenance": [_prov(2)],
                        },
                    ]
                },
            )

            kb_proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "kb.py"), "validate-dag", "--course", "demo", "--root", str(courses_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(kb_proc.returncode, 0, kb_proc.stderr)
            self.assertTrue(json.loads(kb_proc.stdout)["ok"])

            good_mermaid = 'flowchart TD\n  c_norms["Vector Norms"] --> c_cond["Condition Number"]\n  c_cond --> c_lu\n'
            good_proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "kb.py"), "validate-dag", "--course", "demo", "--stdin", "--root", str(courses_root)],
                input=good_mermaid,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(good_proc.returncode, 0, good_proc.stderr)
            self.assertTrue(json.loads(good_proc.stdout)["ok"])

            bad_mermaid = 'flowchart TD\n  c_norms --> c_cond\n  c_cond --> c_norms\n'
            bad_proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "kb.py"), "validate-dag", "--course", "demo", "--stdin", "--root", str(courses_root)],
                input=bad_mermaid,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad_proc.returncode, 1)
            bad_json = json.loads(bad_proc.stdout)
            self.assertFalse(bad_json["ok"])
            self.assertIsNotNone(bad_json["cycle"])

    def test_windows_portability_input_file_bom_crlf_and_backslash_provenance(self) -> None:
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            courses_root = tmp_path / "courses"
            course_dir = kb.init_course("win_demo", courses_root=courses_root)

            # CRLF line endings + UTF-8 BOM in EXAMRULES.md must parse cleanly
            crlf_rules = (course_dir / "EXAMRULES.md").read_text(encoding="utf-8").replace("\n", "\r\n")
            (course_dir / "EXAMRULES.md").write_bytes(b"\xef\xbb\xbf" + crlf_rules.encode("utf-8"))
            parsed = kb.load_exam_rules(course_dir)
            self.assertEqual(parsed["course_slug"], "win_demo")

            # Read-only commands on non-existent course must fail without creating phantom .lock dir
            missing_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "kb.py"),
                    "show",
                    "--course",
                    "not_initialized_yet",
                    "--root",
                    str(courses_root),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(missing_proc.returncode, 1)
            self.assertFalse((courses_root / "not_initialized_yet").exists())

            # --input with UTF-8 BOM (PowerShell Set-Content -Encoding UTF8) and Windows backslash rel_path
            payload = {
                "concepts": [
                    {
                        "concept_id": "c_cond_num",
                        "title": "Numero di Condizionamento ≤ κ(A)",
                        "summary": "Sensibilità del sistema lineare Ax = b.",
                        "aliases": ["condition number"],
                        "prerequisites": [],
                        "supported_modalities": ["recall", "derivation"],
                        "source_authority": "professor",
                        "review_status": "unverified",
                        "provenance": [
                            {
                                "source_id": "src_112233445566",
                                "rel_path": r"sources\professor\lezione_01.pdf",
                                "sha256": "a" * 64,
                                "authority": "professor",
                                "locator": {"type": "pdf_page", "page": 1},
                            }
                        ],
                    }
                ]
            }
            payload_file = tmp_path / "commit_bom.json"
            payload_file.write_bytes(b"\xef\xbb\xbf" + json.dumps(payload, ensure_ascii=False).encode("utf-8"))

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "kb.py"),
                    "commit",
                    "--course",
                    "win_demo",
                    "--input",
                    str(payload_file),
                    "--root",
                    str(courses_root),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            loaded = kb.load_kb(course_dir)
            stored = loaded["concepts"]["c_cond_num"]
            self.assertEqual(stored["provenance"][0]["rel_path"], "sources/professor/lezione_01.pdf")
            self.assertIn("κ(A)", stored["title"])

    def test_windows_msvcrt_locking_and_replace_retry_simulation(self) -> None:
        import kb
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            course_dir = tmp_path / "win_lock"
            course_dir.mkdir()
            calls: list[tuple[int, int]] = []

            class FakeMsvcrt:
                LK_NBLCK = 2
                LK_UNLCK = 0

                def __init__(self) -> None:
                    self._fail_once = True

                def locking(self, fd: int, mode: int, nbytes: int) -> None:
                    calls.append((mode, nbytes))
                    if mode == self.LK_NBLCK and self._fail_once:
                        self._fail_once = False
                        raise PermissionError("Transient Windows lock contention")

            fake_msvcrt = FakeMsvcrt()
            with mock.patch.object(kb, "fcntl", None), mock.patch.object(kb, "msvcrt", fake_msvcrt):
                with kb.course_lock(course_dir, exclusive=True):
                    pass
            self.assertEqual(
                calls,
                [(FakeMsvcrt.LK_NBLCK, 1), (FakeMsvcrt.LK_NBLCK, 1), (FakeMsvcrt.LK_UNLCK, 1)],
            )

            # Verify _replace_atomic retries transient Windows Defender PermissionError
            target_file = tmp_path / "state.json"
            real_replace = os.replace
            attempts = {"n": 0}

            def flaky_replace(src: Path, dst: Path) -> None:
                attempts["n"] += 1
                if attempts["n"] < 3:
                    raise PermissionError("WinError 32: file in use")
                real_replace(src, dst)

            with mock.patch.object(kb.os, "name", "nt"), mock.patch.object(kb.os, "replace", side_effect=flaky_replace):
                kb.atomic_write_text(target_file, '{"schema_version": 1}\n')
            self.assertEqual(attempts["n"], 3)
            self.assertEqual(target_file.read_text(encoding="utf-8"), '{"schema_version": 1}\n')


if __name__ == "__main__":
    unittest.main()

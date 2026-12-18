"""API tests for web/api.py reusing deterministic scripts/ engine."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

try:
    from fastapi.testclient import TestClient
except ModuleNotFoundError as exc:  # pragma: no cover - stdlib runner outside .venv
    raise unittest.SkipTest(
        "fastapi is not installed in active interpreter; run via .venv/bin/pytest"
    ) from exc

import kb
import student
from web.api import create_app


def _seed_sample_course(courses_root: Path, slug: str = "demo_ai") -> Path:
    course_dir = kb.init_course(slug, courses_root=courses_root)
    src_file = course_dir / "sources" / "professor" / "lec01.md"
    src_file.write_text("# Quantization\n", encoding="utf-8")
    prov = [
        {
            "source_id": "src_a19f02bc1188",
            "rel_path": "sources/professor/lec01.md",
            "sha256": student._sha256_file(src_file),
            "authority": "professor",
            "locator": {"type": "markdown", "heading": "Quantization"},
            "extraction_confidence": "high",
        }
    ]
    kb.commit_kb(
        course_dir,
        {
            "concepts": [
                {
                    "concept_id": "c_quantization_basics",
                    "title": "Quantization Basics",
                    "summary": "Map FP32 tensors to lower bit-width affine integers.",
                    "aliases": ["PTQ"],
                    "prerequisites": [],
                    "supported_modalities": ["recall", "derivation", "problem_solving"],
                    "exam_relevance": 0.9,
                    "difficulty_prior": 0.4,
                    "source_authority": "professor",
                    "review_status": "verified",
                    "provenance": prov,
                },
                {
                    "concept_id": "c_mixed_precision",
                    "title": "Mixed-Precision Deployment",
                    "summary": "Assign per-layer bit-widths under memory and latency budgets.",
                    "aliases": [],
                    "prerequisites": ["c_quantization_basics"],
                    "supported_modalities": ["explanation", "application"],
                    "exam_relevance": 0.8,
                    "difficulty_prior": 0.6,
                    "source_authority": "professor",
                    "review_status": "verified",
                    "provenance": prov,
                },
            ],
            "propositions": [
                {
                    "prop_id": "p_0123456789ab",
                    "concept_ids": ["c_quantization_basics"],
                    "kind": "formula",
                    "statement": "q = clamp(round(x / S) + Z, q_min, q_max)",
                    "source_authority": "professor",
                    "provenance": prov,
                }
            ],
            "chains": [],
            "problems": [
                {
                    "problem_id": "pr_fedcba987654",
                    "concept_ids": ["c_quantization_basics"],
                    "modality": "problem_solving",
                    "exam_date_ref": "2026-01-20",
                    "difficulty_prior": 0.5,
                    "prompt_summary": "Compute scale S and zero-point Z for [-1.2, 2.4] in INT8.",
                    "solution_outline": "S = (2.4 - (-1.2)) / 255.",
                    "source_authority": "professor_exam",
                    "provenance": prov,
                }
            ],
        },
    )
    student.rebuild_state(course_dir)
    return course_dir


class WebApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.courses_root = self.tmp_path / "courses"
        self.courses_root.mkdir(parents=True, exist_ok=True)
        # Copy _template so init_course uses the exact repo template
        tpl_dir = self.courses_root / "_template"
        tpl_dir.mkdir(parents=True, exist_ok=True)
        (tpl_dir / "EXAMRULES.md").write_text(
            kb.DEFAULT_TEMPLATE_EXAMRULES.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        self.course_dir = _seed_sample_course(self.courses_root, "demo_ai")
        self.dist_dir = self.tmp_path / "dist"
        self.app = create_app(courses_root=self.courses_root, dist_dir=self.dist_dir)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_health_and_courses_listing_excludes_template(self) -> None:
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"ok": True, "schema_version": 1})

        courses_res = self.client.get("/api/courses")
        self.assertEqual(courses_res.status_code, 200)
        body = courses_res.json()
        self.assertTrue(body["ok"])
        slugs = [c["slug"] for c in body["courses"]]
        self.assertEqual(slugs, ["demo_ai"])
        self.assertEqual(body["courses"][0]["summary"]["total_concepts"], 2)

    def test_create_course_validates_slug_and_duplicate(self) -> None:
        create_res = self.client.post(
            "/api/courses",
            json={
                "slug": "analisi_1",
                "course_title": "Analisi Matematica I",
                "exam_language": "it",
                "exam_dates": ["2027-02-10"],
                "desired_retention": 0.92,
            },
        )
        self.assertEqual(create_res.status_code, 201)
        data = create_res.json()
        self.assertEqual(data["course_slug"], "analisi_1")
        self.assertEqual(data["exam_rules"]["course_title"], "Analisi Matematica I")
        self.assertEqual(data["exam_rules"]["exam_dates"], ["2027-02-10"])

        audit = student.verify_course(self.courses_root / "analisi_1")
        self.assertTrue(audit["ok"], audit["errors"])

        # Duplicate -> 409
        dup_res = self.client.post("/api/courses", json={"slug": "analisi_1"})
        self.assertEqual(dup_res.status_code, 409)

        # Invalid / traversal slugs -> 422
        for bad_slug in ("../escape", "_hidden", "UpperCase", "a/b"):
            bad_res = self.client.post("/api/courses", json={"slug": bad_slug})
            self.assertEqual(bad_res.status_code, 422)

        # Valid slug with invalid rule field -> 422 AND no orphan directory left on disk
        bad_rules_res = self.client.post(
            "/api/courses",
            json={"slug": "orphan_check", "desired_retention": 1.5},
        )
        self.assertEqual(bad_rules_res.status_code, 422)
        self.assertFalse((self.courses_root / "orphan_check").exists())

    def test_dashboard_returns_ranked_concepts_and_kb_items(self) -> None:
        res = self.client.get("/api/courses/demo_ai/dashboard")
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertEqual(payload["course"]["slug"], "demo_ai")
        self.assertEqual(len(payload["concepts"]), 2)
        first = {c["concept_id"]: c for c in payload["concepts"]}["c_quantization_basics"]
        self.assertEqual(len(first["propositions"]), 1)
        self.assertEqual(len(first["problems"]), 1)
        self.assertEqual(set(first["next_intervals_days"].keys()), {"1", "2", "3", "4"})
        self.assertLessEqual(first["next_intervals_days"]["1"], first["next_intervals_days"]["4"])
        self.assertEqual(payload["recent_assessments"], [])

    def test_self_assess_and_override_maintain_ledger_integrity(self) -> None:
        # Reject invariant violation without writing orphan rubrics
        bad_res = self.client.post(
            "/api/courses/demo_ai/self-assess",
            json={
                "concept_id": "c_quantization_basics",
                "modality": "recall",
                "quality": 3,
                "hint_rung": "R5",
                "confidence": "medium",
            },
        )
        self.assertEqual(bad_res.status_code, 422)
        self.assertFalse((self.course_dir / "student" / "rubrics_committed.jsonl").exists())

        # Valid live FSRS-6 self-assessment
        ok_res = self.client.post(
            "/api/courses/demo_ai/self-assess",
            json={
                "concept_id": "c_quantization_basics",
                "modality": "recall",
                "quality": 4,
                "hint_rung": "R0",
                "confidence": "high",
            },
        )
        self.assertEqual(ok_res.status_code, 200)
        out = ok_res.json()
        self.assertTrue(out["ok"])
        self.assertIn("c_quantization_basics (recall)", out["receipt"])
        self.assertGreater(out["concept_state"]["fsrs"]["stability"], 0.0)
        self.assertEqual(len(out["dashboard"]["recent_assessments"]), 1)
        event_id = out["event_id"]

        # Override the logged assessment append-only
        ov_res = self.client.post(
            "/api/courses/demo_ai/override",
            json={
                "target_event_id": event_id,
                "reason": "Used one formula reminder before answering.",
                "patched_fields": {
                    "quality": 3,
                    "hint_rung": "R1",
                    "miss_class": "careless",
                },
            },
        )
        self.assertEqual(ov_res.status_code, 200)
        ov_out = ov_res.json()
        self.assertIn("q=3 R1", ov_out["receipt"])
        self.assertEqual(ov_out["dashboard"]["recent_assessments"][0]["quality"], 3)

        # Simulate 4-button UX flow: Grade 1 ('structural') overridden cleanly to Grade 4 ('Easy')
        fail_res = self.client.post(
            "/api/courses/demo_ai/self-assess",
            json={
                "concept_id": "c_mixed_precision",
                "modality": "explanation",
                "quality": 1,
                "hint_rung": "R1",
                "confidence": "low",
                "miss_class": "structural",
            },
        )
        self.assertEqual(fail_res.status_code, 200)
        fail_event_id = fail_res.json()["event_id"]

        quick_fix = self.client.post(
            "/api/courses/demo_ai/override",
            json={
                "target_event_id": fail_event_id,
                "reason": "Correzione rapida voto dalla sessione di studio",
                "patched_fields": {
                    "quality": 4,
                    "hint_rung": "R0",
                    "confidence": "high",
                    "miss_class": "none",
                },
            },
        )
        self.assertEqual(quick_fix.status_code, 200)
        self.assertIn("q=4 R0", quick_fix.json()["receipt"])

        audit = student.verify_course(self.course_dir)
        self.assertTrue(audit["ok"], audit["errors"])

    def test_exam_rules_get_and_atomic_put_rebuild_state(self) -> None:
        get_res = self.client.get("/api/courses/demo_ai/exam-rules")
        self.assertEqual(get_res.status_code, 200)
        initial = get_res.json()["exam_rules"]
        self.assertEqual(initial["course_slug"], "demo_ai")

        # Invalid retention -> 422 and on-disk file untouched
        bad_put = self.client.put(
            "/api/courses/demo_ai/exam-rules",
            json={**initial, "desired_retention": 1.5},
        )
        self.assertEqual(bad_put.status_code, 422)

        # Valid update with upcoming exam dates
        put_res = self.client.put(
            "/api/courses/demo_ai/exam-rules",
            json={
                **initial,
                "course_title": "Demo AI Systems",
                "exam_dates": ["2027-06-15", "2027-01-25"],
                "desired_retention": 0.91,
                "allowed_aids": ["Non-programmable calculator"],
                "body": "# Custom Rules\n- Show all units.",
            },
        )
        self.assertEqual(put_res.status_code, 200)
        updated = put_res.json()
        self.assertEqual(updated["exam_rules"]["exam_dates"], ["2027-01-25", "2027-06-15"])
        self.assertEqual(updated["dashboard"]["course"]["next_exam"], "2027-01-25")

        audit = student.verify_course(self.course_dir)
        self.assertTrue(audit["ok"], audit["errors"])

    def test_spa_static_serving_and_traversal_protection(self) -> None:
        (self.dist_dir / "assets").mkdir(parents=True, exist_ok=True)
        (self.dist_dir / "index.html").write_text("<!doctype html><title>TS</title>", encoding="utf-8")
        (self.dist_dir / "assets" / "app.js").write_text("console.log(1);", encoding="utf-8")
        secret_file = self.tmp_path / "secret.txt"
        secret_file.write_text("TOP_SECRET", encoding="utf-8")
        symlink_created = False
        try:
            (self.dist_dir / "leak.txt").symlink_to(secret_file)
            symlink_created = True
        except OSError as exc:
            if os.name != "nt" or getattr(exc, "winerror", None) != 1314:
                raise

        app = create_app(courses_root=self.courses_root, dist_dir=self.dist_dir)
        client = TestClient(app)

        root_res = client.get("/")
        self.assertEqual(root_res.status_code, 200)
        self.assertIn("<title>TS</title>", root_res.text)

        asset_res = client.get("/assets/app.js")
        self.assertEqual(asset_res.status_code, 200)

        # Symlink escaping dist_dir must be blocked
        if symlink_created:
            leak_res = client.get("/leak.txt")
            self.assertEqual(leak_res.status_code, 404)
            self.assertNotIn("TOP_SECRET", leak_res.text)

        missing_api = client.get("/api/nonexistent")
        self.assertEqual(missing_api.status_code, 404)

    def test_dns_rebinding_host_and_origin_guards(self) -> None:
        bad_host = self.client.get("/api/courses", headers={"Host": "evil.attacker.tld"})
        self.assertEqual(bad_host.status_code, 400)

        bad_origin = self.client.post(
            "/api/courses",
            json={"slug": "blocked_course"},
            headers={"Origin": "https://evil.attacker.tld"},
        )
        self.assertEqual(bad_origin.status_code, 403)
        self.assertFalse((self.courses_root / "blocked_course").exists())

        local_origin = self.client.post(
            "/api/courses",
            json={"slug": "allowed_local"},
            headers={"Origin": "http://127.0.0.1:8000"},
        )
        self.assertEqual(local_origin.status_code, 201)

    def test_windows_launcher_pid_identity_verification(self) -> None:
        from unittest import mock

        sys.path.insert(0, str(ROOT / "web"))
        import start as web_start

        fake_explorer = mock.Mock(stdout='"explorer.exe","1234","Console","1","80,000 K"\n', returncode=0)
        fake_uvicorn = mock.Mock(stdout='"uvicorn.exe","1234","Console","1","45,123 K"\n', returncode=0)
        with mock.patch.object(web_start.os, "name", "nt"):
            with mock.patch.object(web_start.subprocess, "run", return_value=fake_explorer):
                self.assertFalse(web_start._is_our_process(1234))
                self.assertFalse(web_start._is_our_process(123))
            with mock.patch.object(web_start.subprocess, "run", return_value=fake_uvicorn):
                self.assertTrue(web_start._is_our_process(1234))


if __name__ == "__main__":
    unittest.main()

"""Unit and E2E tests for scripts/student.py."""

import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def _make_course(tmp_dir: str, *, exam_dates: list[str] | None = None, overrides: dict[str, float] | None = None) -> Path:
    import kb

    courses_root = Path(tmp_dir) / "courses"
    course_dir = kb.init_course("numerical_methods", courses_root=courses_root)
    if exam_dates is not None:
        p = course_dir / "EXAMRULES.md"
        txt = p.read_text(encoding="utf-8")
        dates_yaml = "\n".join(f'  - "{d}"' for d in exam_dates)
        txt = txt.replace("exam_dates: []", f"exam_dates:\n{dates_yaml}" if dates_yaml else "exam_dates: []")
        if overrides:
            ov_yaml = "\n".join(f"  {k}: {v}" for k, v in overrides.items())
            txt = txt.replace("exam_relevance_overrides: {}", f"exam_relevance_overrides:\n{ov_yaml}")
        p.write_text(txt, encoding="utf-8")

    prov = [
        {
            "source_id": "src_a19f02bc1188",
            "rel_path": "sources/professor/lecture_03_conditioning.pdf",
            "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            "authority": "professor",
            "locator": {"type": "pdf_page", "page": 7, "section": "2.3", "visual_elements": ["equation"]},
            "extraction_confidence": "high",
        }
    ]
    kb.commit_kb(
        course_dir,
        {
            "concepts": [
                {
                    "concept_id": "c_matrix_norms",
                    "title": "Matrix Norms",
                    "summary": "Induced operator norms ||A|| and submultiplicativity.",
                    "prerequisites": [],
                    "supported_modalities": ["recall", "explanation", "derivation", "problem_solving"],
                    "exam_relevance": 0.80,
                    "difficulty_prior": 0.45,
                    "source_authority": "professor",
                    "provenance": prov,
                },
                {
                    "concept_id": "c_condition_number",
                    "title": "Matrix Condition Number",
                    "summary": "Sensitivity of Ax=b bounded by kappa(A) = ||A|| ||A^-1||.",
                    "prerequisites": ["c_matrix_norms"],
                    "supported_modalities": ["recall", "explanation", "derivation", "problem_solving", "transfer"],
                    "exam_relevance": 0.95,
                    "difficulty_prior": 0.65,
                    "source_authority": "professor",
                    "provenance": prov,
                },
            ],
            "propositions": [
                {
                    "prop_id": "p_4c89e1a03f12",
                    "concept_ids": ["c_condition_number"],
                    "kind": "theorem",
                    "statement": "Relative error ||dx||/||x|| <= kappa(A) ||db||/||b||.",
                    "source_authority": "professor",
                    "provenance": prov,
                }
            ],
            "problems": [
                {
                    "problem_id": "pr_7b33a910ce44",
                    "concept_ids": ["c_condition_number"],
                    "modality": "problem_solving",
                    "source_authority": "professor_exam",
                    "exam_date_ref": "2026-01-20",
                    "difficulty_prior": 0.75,
                    "prompt_summary": "Compute kappa_inf(A_eps) and bound error.",
                    "solution_outline": "Invert A_eps and bound norm.",
                    "provenance": prov,
                }
            ],
        },
    )
    return course_dir


class RubricAndAssessmentValidationTests(unittest.TestCase):
    def test_commit_rubric_and_conditional_gating_and_diagnostic_modes(self) -> None:
        import kb
        import student

        with tempfile.TemporaryDirectory() as tmp:
            course_dir = _make_course(tmp)
            rub = student.commit_rubric(
                course_dir,
                {
                    "timestamp": "2026-11-23T18:40:00+01:00",
                    "concept_id": "c_condition_number",
                    "modality": "derivation",
                    "problem_id": None,
                    "prompt_summary": "Derive relative forward error bound for RHS perturbation.",
                    "expected_criteria": ["dx = A^-1 db", "submultiplicativity"],
                    "common_traps": ["Missing nonsingularity assumption"],
                },
            )
            self.assertTrue(rub["ok"])
            self.assertRegex(rub["rubric_commit_id"], r"^rub_[0-9a-f]{12}$")
            rub_rows = kb.read_jsonl(course_dir / "student" / "rubrics_committed.jsonl")
            self.assertEqual(len(rub_rows), 1)

            # fsrs_eligible=True without rubric_commit_id -> rejected
            with self.assertRaises(ValueError):
                student.log_assessment(
                    course_dir,
                    {
                        "timestamp": "2026-11-23T18:44:12+01:00",
                        "concept_id": "c_condition_number",
                        "mode": "teach_check",
                        "modality": "derivation",
                        "rubric_commit_id": None,
                        "quality": 3,
                        "hint_rung": "R0",
                        "confidence": "high",
                        "miss_class": "none",
                        "evidence_summary": "Clean derivation.",
                        "fsrs_eligible": True,
                    },
                )

            # Rubric timestamp AFTER assessment timestamp -> rejected
            with self.assertRaises(ValueError):
                student.log_assessment(
                    course_dir,
                    {
                        "timestamp": "2026-11-23T18:39:00+01:00",
                        "concept_id": "c_condition_number",
                        "mode": "teach_check",
                        "modality": "derivation",
                        "rubric_commit_id": rub["rubric_commit_id"],
                        "quality": 3,
                        "hint_rung": "R0",
                        "confidence": "high",
                        "miss_class": "none",
                        "evidence_summary": "Timestamp precedes rubric.",
                        "fsrs_eligible": True,
                    },
                )

            # Rubric concept_id mismatch -> rejected
            with self.assertRaises(ValueError):
                student.log_assessment(
                    course_dir,
                    {
                        "timestamp": "2026-11-23T18:44:12+01:00",
                        "concept_id": "c_matrix_norms",
                        "mode": "teach_check",
                        "modality": "derivation",
                        "rubric_commit_id": rub["rubric_commit_id"],
                        "quality": 3,
                        "hint_rung": "R0",
                        "confidence": "high",
                        "miss_class": "none",
                        "evidence_summary": "Concept mismatch.",
                        "fsrs_eligible": True,
                    },
                )

            # Diagnostic modes (probe / teach_predict) allow rubric_commit_id=None when fsrs_eligible=False
            probe_res = student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-23T18:41:00+01:00",
                    "concept_id": "c_condition_number",
                    "mode": "probe",
                    "modality": "recall",
                    "rubric_commit_id": None,
                    "quality": 2,
                    "hint_rung": "R0",
                    "confidence": "low",
                    "miss_class": "cue",
                    "evidence_summary": "Quick diagnostic probe.",
                    "fsrs_eligible": False,
                },
                now="2026-11-23T18:41:05+01:00",
            )
            self.assertTrue(probe_res["ok"])
            self.assertIn("c_condition_number", probe_res["receipt"])

            # Diagnostic mode with fsrs_eligible=True -> rejected
            with self.assertRaises(ValueError):
                student.log_assessment(
                    course_dir,
                    {
                        "timestamp": "2026-11-23T18:42:00+01:00",
                        "concept_id": "c_condition_number",
                        "mode": "teach_predict",
                        "modality": "recall",
                        "rubric_commit_id": rub["rubric_commit_id"],
                        "quality": 3,
                        "hint_rung": "R0",
                        "confidence": "medium",
                        "miss_class": "none",
                        "evidence_summary": "Predict cannot be FSRS-eligible.",
                        "fsrs_eligible": True,
                    },
                )

    def test_cross_field_invariants_and_referential_checks(self) -> None:
        import student

        with tempfile.TemporaryDirectory() as tmp:
            course_dir = _make_course(tmp)
            rub = student.commit_rubric(
                course_dir,
                {
                    "timestamp": "2026-11-23T18:40:00+01:00",
                    "concept_id": "c_condition_number",
                    "modality": "derivation",
                    "prompt_summary": "Derive bound.",
                    "expected_criteria": ["Step 1"],
                },
            )
            rid = rub["rubric_commit_id"]

            def _base(**overrides: object) -> dict:
                rec = {
                    "timestamp": "2026-11-23T18:44:12+01:00",
                    "concept_id": "c_condition_number",
                    "prop_ids": ["p_4c89e1a03f12"],
                    "problem_id": None,
                    "mode": "teach_check",
                    "modality": "derivation",
                    "rubric_commit_id": rid,
                    "quality": 3,
                    "hint_rung": "R0",
                    "confidence": "high",
                    "miss_class": "none",
                    "misconception_tags": [],
                    "submission_ref": None,
                    "evidence_summary": "Check response.",
                    "fsrs_eligible": True,
                }
                rec.update(overrides)
                return rec

            bad_cases = [
                _base(concept_id="c_nonexistent"),
                _base(prop_ids=["p_000000000000"]),
                _base(prop_ids="p_4c89e1a03f12"),
                _base(prop_ids=123),
                _base(problem_id="pr_000000000000"),
                _base(confidence="sure"),
                _base(quality=True),
                _base(misconception_tags="sign_error"),
                _base(misconception_tags=123),
                _base(hint_rung="R5", quality=2),
                _base(hint_rung="R2", quality=4),
                _base(hint_rung="R4", quality=4),
                _base(miss_class="structural", quality=3),
                _base(quality=4, miss_class="careless", hint_rung="R0"),
            ]
            for bad in bad_cases:
                with self.assertRaises(ValueError):
                    student.log_assessment(course_dir, bad)

            # Finding 1: invalid --now must not append to assessments.jsonl
            with self.assertRaises(ValueError):
                student.log_assessment(course_dir, _base(), now="not-a-timestamp")
            self.assertFalse((course_dir / "student" / "assessments.jsonl").exists())

            ok_res = student.log_assessment(course_dir, _base(), now="2026-11-23T18:45:00+01:00")
            with self.assertRaises(ValueError):
                student.log_override(
                    course_dir,
                    {
                        "target_event_id": ok_res["event_id"],
                        "initiated_by": "student",
                        "reason": "Retry check",
                        "patched_fields": {"quality": 4},
                    },
                    now="bad-now",
                )
            lines = (course_dir / "student" / "assessments.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)


class OverrideTests(unittest.TestCase):
    def test_override_appends_immutably_and_revalidates_merged_record(self) -> None:
        import kb
        import student

        with tempfile.TemporaryDirectory() as tmp:
            course_dir = _make_course(tmp)
            rub = student.commit_rubric(
                course_dir,
                {
                    "timestamp": "2026-11-23T18:40:00+01:00",
                    "concept_id": "c_condition_number",
                    "modality": "derivation",
                    "prompt_summary": "Derive bound.",
                    "expected_criteria": ["dx = A^-1 db", "||b|| <= ||A|| ||x||"],
                },
            )
            primary = student.log_assessment(
                course_dir,
                {
                    "event_id": "evt_019a2f08a410",
                    "timestamp": "2026-11-23T18:44:12+01:00",
                    "concept_id": "c_condition_number",
                    "prop_ids": ["p_4c89e1a03f12"],
                    "mode": "teach_check",
                    "modality": "derivation",
                    "rubric_commit_id": rub["rubric_commit_id"],
                    "quality": 2,
                    "hint_rung": "R2",
                    "confidence": "high",
                    "miss_class": "execution",
                    "misconception_tags": ["wrong_inequality_direction_for_Ax"],
                    "submission_ref": "handwritten_photo:note_cond_01.jpg",
                    "evidence_summary": "Inverted norm inequality before R2 hint.",
                    "fsrs_eligible": True,
                },
                now="2026-11-23T18:44:15+01:00",
            )
            raw_before = (course_dir / "student" / "assessments.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(raw_before), 1)

            # Reject patching quality=4 while hint_rung stays R2 (cross-field contradiction on merged record)
            with self.assertRaises(ValueError):
                student.log_override(
                    course_dir,
                    {
                        "target_event_id": primary["event_id"],
                        "initiated_by": "student",
                        "reason": "Want full marks.",
                        "patched_fields": {"quality": 4},
                    },
                )

            # Reject non-allowlisted field
            with self.assertRaises(ValueError):
                student.log_override(
                    course_dir,
                    {
                        "target_event_id": primary["event_id"],
                        "initiated_by": "student",
                        "reason": "Change concept.",
                        "patched_fields": {"concept_id": "c_matrix_norms"},
                    },
                )

            # Valid override from blueprint Section 3.5 B
            ov = student.log_override(
                course_dir,
                {
                    "event_id": "evt_019a2f12c900",
                    "timestamp": "2026-11-23T18:45:30+01:00",
                    "target_event_id": "evt_019a2f08a410",
                    "initiated_by": "student",
                    "reason": "Handwritten photo had ||b|| <= ||A|| ||x|| on top line.",
                    "patched_fields": {"quality": 3, "hint_rung": "R1", "miss_class": "careless"},
                },
                now="2026-11-23T18:45:31+01:00",
            )
            self.assertTrue(ov["ok"])
            self.assertEqual(ov["merged"]["quality"], 3)
            self.assertEqual(ov["merged"]["hint_rung"], "R1")
            self.assertEqual(ov["merged"]["miss_class"], "careless")

            # Raw primary line is untouched; override was appended
            raw_after = (course_dir / "student" / "assessments.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(raw_after), 2)
            self.assertEqual(raw_after[0], raw_before[0])

            # Reject override targeting another override
            with self.assertRaises(ValueError):
                student.log_override(
                    course_dir,
                    {
                        "target_event_id": "evt_019a2f12c900",
                        "initiated_by": "student",
                        "reason": "Override the override.",
                        "patched_fields": {"quality": 4, "hint_rung": "R0", "miss_class": "none"},
                    },
                )

            # Second override on primary folds chronologically
            ov2 = student.log_override(
                course_dir,
                {
                    "timestamp": "2026-11-23T18:46:00+01:00",
                    "target_event_id": "evt_019a2f08a410",
                    "initiated_by": "agent",
                    "reason": "Confirm no misconception.",
                    "patched_fields": {"misconception_tags": []},
                },
                now="2026-11-23T18:46:01+01:00",
            )
            folded = student.fold_assessments(kb.read_jsonl(course_dir / "student" / "assessments.jsonl"))
            self.assertEqual(len(folded), 1)
            self.assertEqual(folded[0]["quality"], 3)
            self.assertEqual(folded[0]["misconception_tags"], [])
            self.assertEqual(ov2["merged"]["misconception_tags"], [])


class RebuildAndParityTests(unittest.TestCase):
    def test_blueprint_section_35c_worked_parity_values(self) -> None:
        import student

        with tempfile.TemporaryDirectory() as tmp:
            course_dir = _make_course(
                tmp,
                exam_dates=["2027-01-15", "2027-02-10"],
                overrides={"c_condition_number": 1.0, "c_lu_pivoting": 0.95},
            )
            rub = student.commit_rubric(
                course_dir,
                {
                    "rubric_commit_id": "rub_019a2f0011c3",
                    "timestamp": "2026-11-23T18:40:00+01:00",
                    "concept_id": "c_condition_number",
                    "modality": "derivation",
                    "prompt_summary": "Derive relative forward error bound.",
                    "expected_criteria": ["dx = A^-1 db", "||b|| <= ||A|| ||x||"],
                },
            )
            student.log_assessment(
                course_dir,
                {
                    "event_id": "evt_019a2f08a410",
                    "timestamp": "2026-11-23T18:44:12+01:00",
                    "concept_id": "c_condition_number",
                    "prop_ids": ["p_4c89e1a03f12"],
                    "mode": "teach_check",
                    "modality": "derivation",
                    "rubric_commit_id": rub["rubric_commit_id"],
                    "quality": 2,
                    "hint_rung": "R2",
                    "confidence": "high",
                    "miss_class": "execution",
                    "misconception_tags": ["wrong_inequality_direction_for_Ax"],
                    "submission_ref": "handwritten_photo:note_cond_01.jpg",
                    "evidence_summary": "Inverted inequality before R2 hint.",
                    "fsrs_eligible": True,
                },
                now="2026-11-23T18:44:15+01:00",
            )
            student.log_override(
                course_dir,
                {
                    "event_id": "evt_019a2f12c900",
                    "timestamp": "2026-11-23T18:45:30+01:00",
                    "target_event_id": "evt_019a2f08a410",
                    "initiated_by": "student",
                    "reason": "Top line had ||b|| <= ||A|| ||x||.",
                    "patched_fields": {"quality": 3, "hint_rung": "R1", "miss_class": "careless"},
                },
                now="2026-11-23T18:45:31+01:00",
            )
            state = student.rebuild_state(course_dir, now="2026-11-23T18:45:31+01:00")
            self.assertEqual(state["event_count"], 2)
            summary = state["course_summary"]
            self.assertEqual(summary["total_concepts"], 2)
            self.assertEqual(summary["emerging"], 1)
            self.assertEqual(summary["unseen"], 1)
            self.assertEqual(summary["next_exam"], {"date": "2027-01-15", "days_remaining": 53})
            self.assertEqual(round(summary["course_exam_readiness"], 2), 0.08)
            self.assertEqual(summary["top_bottlenecks"], ["c_matrix_norms", "c_condition_number"])

            unseen = state["concepts"]["c_matrix_norms"]
            self.assertEqual(unseen["mastery"]["tier"], "unseen")
            self.assertEqual(unseen["exam_readiness"]["prereq_readiness"], 1.0)
            self.assertEqual(unseen["fsrs"]["state"], "new")

            cond = state["concepts"]["c_condition_number"]
            self.assertEqual(cond["answer_quality_stats"]["last_effective_score"], 0.675)
            self.assertEqual(cond["mastery"]["raw_mastery"], 0.675)
            self.assertEqual(cond["mastery"]["independent_days"], 1)
            self.assertEqual(cond["mastery"]["evidence_factor"], 0.3333)
            self.assertEqual(cond["mastery"]["mastery_score"], 0.225)
            self.assertEqual(cond["mastery"]["tier"], "emerging")
            self.assertEqual(cond["calibration"]["bias"], 0.245)
            self.assertEqual(cond["calibration"]["mae"], 0.245)
            self.assertEqual(cond["calibration"]["label"], "overconfident")
            self.assertEqual(cond["consistency"]["status"], "insufficient_history")
            self.assertEqual(len(cond["misconceptions"]["active"]), 1)
            self.assertEqual(cond["exam_readiness"]["required_modality_coverage"], 0.2)
            self.assertEqual(cond["exam_readiness"]["prereq_readiness"], 0.5)
            self.assertEqual(cond["exam_readiness"]["projected_exam_retrievability"], 0.6145)
            self.assertEqual(cond["exam_readiness"]["score"], 0.1473)
            self.assertEqual(cond["fsrs"]["stability"], 2.3065)
            self.assertEqual(cond["fsrs"]["difficulty"], 2.1181)
            self.assertEqual(cond["fsrs"]["due_date"], "2026-11-25T04:00:00+01:00")

    def test_single_answer_ceiling_mastered_gates_calibration_oscillation_and_misconceptions(self) -> None:
        import student

        with tempfile.TemporaryDirectory() as tmp:
            course_dir = _make_course(tmp, exam_dates=["2027-01-15"])
            rid = student.commit_rubric(
                course_dir,
                {
                    "timestamp": "2026-11-01T09:00:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "modality": "recall",
                    "prompt_summary": "Define operator norm.",
                    "expected_criteria": ["sup_{x!=0} ||Ax||/||x||"],
                },
            )["rubric_commit_id"]

            # Probe does not inflate mastery
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-01T09:05:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "probe",
                    "modality": "recall",
                    "rubric_commit_id": None,
                    "quality": 4,
                    "hint_rung": "R0",
                    "confidence": "high",
                    "miss_class": "none",
                    "evidence_summary": "Probe answered cleanly.",
                    "fsrs_eligible": False,
                },
                now="2026-11-01T09:06:00+01:00",
            )
            st0 = student.rebuild_state(course_dir, now="2026-11-01T09:06:00+01:00")
            self.assertEqual(st0["concepts"]["c_matrix_norms"]["mastery"]["tier"], "unseen")

            # Single perfect graded answer (q=4, R0) -> capped at 0.3333 emerging
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-01T10:00:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "teach_check",
                    "modality": "recall",
                    "rubric_commit_id": rid,
                    "quality": 4,
                    "hint_rung": "R0",
                    "confidence": "low",
                    "miss_class": "none",
                    "evidence_summary": "Perfect recall despite low confidence.",
                    "fsrs_eligible": True,
                },
                now="2026-11-01T10:01:00+01:00",
            )
            st1 = student.rebuild_state(course_dir, now="2026-11-01T10:01:00+01:00")
            mn1 = st1["concepts"]["c_matrix_norms"]
            self.assertEqual(mn1["mastery"]["mastery_score"], 0.3333)
            self.assertEqual(mn1["mastery"]["tier"], "emerging")
            self.assertEqual(mn1["calibration"]["underconfident_hits"], 1)

            # Oscillating failure with structural misconception + high confidence -> overconfident_miss + oscillating
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-02T10:00:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "practice",
                    "modality": "explanation",
                    "rubric_commit_id": rid,
                    "quality": 0,
                    "hint_rung": "R5",
                    "confidence": "high",
                    "miss_class": "structural",
                    "misconception_tags": ["norm_subadditivity_confusion"],
                    "evidence_summary": "Confused triangle inequality with submultiplicativity.",
                    "fsrs_eligible": True,
                },
                now="2026-11-02T10:01:00+01:00",
            )
            st2 = student.rebuild_state(course_dir, now="2026-11-02T10:01:00+01:00")
            mn2 = st2["concepts"]["c_matrix_norms"]
            self.assertEqual(mn2["calibration"]["overconfident_misses"], 1)
            self.assertTrue(mn2["consistency"]["oscillating"])
            self.assertEqual(len(mn2["misconceptions"]["active"]), 1)

            # Same-day pass without distinct problem_id does NOT resolve misconception
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-02T14:00:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "review",
                    "modality": "explanation",
                    "rubric_commit_id": rid,
                    "quality": 4,
                    "hint_rung": "R0",
                    "confidence": "medium",
                    "miss_class": "none",
                    "evidence_summary": "Same day clean pass.",
                    "fsrs_eligible": True,
                },
                now="2026-11-02T14:01:00+01:00",
            )
            st3 = student.rebuild_state(course_dir, now="2026-11-02T14:01:00+01:00")
            self.assertEqual(st3["concepts"]["c_matrix_norms"]["misconceptions"]["active"][0]["clean_streak"], 0)

            # 2+ clean independent passes on distinct days resolve misconception and unlock mastered when 5 gates pass
            clean_days = [
                ("2026-11-03", "derivation"),
                ("2026-11-04", "recall"),
                ("2026-11-05", "explanation"),
                ("2026-11-06", "derivation"),
                ("2026-11-07", "recall"),
                ("2026-11-08", "explanation"),
                ("2026-11-09", "derivation"),
                ("2026-11-10", "recall"),
            ]
            for day_str, mod in clean_days:
                student.log_assessment(
                    course_dir,
                    {
                        "timestamp": f"{day_str}T10:00:00+01:00",
                        "concept_id": "c_matrix_norms",
                        "mode": "review",
                        "modality": mod,
                        "rubric_commit_id": rid,
                        "quality": 4,
                        "hint_rung": "R0",
                        "confidence": "high",
                        "miss_class": "none",
                        "evidence_summary": f"Clean independent pass on {day_str}.",
                        "fsrs_eligible": True,
                    },
                    now=f"{day_str}T10:01:00+01:00",
                )
            st4 = student.rebuild_state(course_dir, now="2026-11-10T10:05:00+01:00")
            mn4 = st4["concepts"]["c_matrix_norms"]
            self.assertEqual(mn4["misconceptions"]["active"], [])
            self.assertEqual(len(mn4["misconceptions"]["resolved"]), 1)
            self.assertGreaterEqual(mn4["mastery"]["mastery_score"], 0.75)
            self.assertEqual(mn4["mastery"]["tier"], "mastered")

            # Recurrence reopens resolved misconception immediately
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-11T10:00:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "review",
                    "modality": "recall",
                    "rubric_commit_id": rid,
                    "quality": 1,
                    "hint_rung": "R3",
                    "confidence": "medium",
                    "miss_class": "structural",
                    "misconception_tags": ["norm_subadditivity_confusion"],
                    "evidence_summary": "Recurred during review.",
                    "fsrs_eligible": True,
                },
                now="2026-11-11T10:01:00+01:00",
            )
            st5 = student.rebuild_state(course_dir, now="2026-11-11T10:01:00+01:00")
            mn5 = st5["concepts"]["c_matrix_norms"]
            self.assertEqual(len(mn5["misconceptions"]["active"]), 1)
            self.assertEqual(mn5["misconceptions"]["active"][0]["occurrences"], 2)
            self.assertEqual(mn5["misconceptions"]["resolved"], [])
            self.assertNotEqual(mn5["mastery"]["tier"], "mastered")

    def test_same_day_distinct_problem_resolution_and_isolated_mastered_gates(self) -> None:
        import kb
        import student

        with tempfile.TemporaryDirectory() as tmp:
            course_dir = _make_course(tmp, exam_dates=["2027-01-15"])
            prov = [
                {
                    "source_id": "src_a19f02bc1188",
                    "rel_path": "sources/professor/lecture_03_conditioning.pdf",
                    "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                    "authority": "professor",
                    "locator": {"type": "pdf_page", "page": 7, "section": "2.3", "visual_elements": []},
                    "extraction_confidence": "high",
                }
            ]
            kb.commit_kb(
                course_dir,
                {
                    "problems": [
                        {
                            "problem_id": "pr_111111111111",
                            "concept_ids": ["c_condition_number"],
                            "modality": "problem_solving",
                            "source_authority": "professor_exam",
                            "prompt_summary": "Problem A",
                            "solution_outline": "Outline A",
                            "provenance": prov,
                        },
                        {
                            "problem_id": "pr_222222222222",
                            "concept_ids": ["c_condition_number"],
                            "modality": "derivation",
                            "source_authority": "professor_exam",
                            "prompt_summary": "Problem B",
                            "solution_outline": "Outline B",
                            "provenance": prov,
                        },
                    ]
                },
            )
            rid = student.commit_rubric(
                course_dir,
                {
                    "timestamp": "2026-11-01T08:00:00+01:00",
                    "concept_id": "c_condition_number",
                    "modality": "problem_solving",
                    "prompt_summary": "Solve conditioning problems.",
                    "expected_criteria": ["Correct bound"],
                },
            )["rubric_commit_id"]

            # Day 1: structural misconception on pr_7b33a910ce44
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-01T09:00:00+01:00",
                    "concept_id": "c_condition_number",
                    "problem_id": "pr_7b33a910ce44",
                    "mode": "practice",
                    "modality": "problem_solving",
                    "rubric_commit_id": rid,
                    "quality": 1,
                    "hint_rung": "R3",
                    "confidence": "high",
                    "miss_class": "structural",
                    "misconception_tags": ["small_residual_fallacy"],
                    "evidence_summary": "Assumed small residual means small error.",
                    "fsrs_eligible": True,
                },
                now="2026-11-01T09:01:00+01:00",
            )
            # Same day pass on pr_111111111111 -> clean_streak = 1
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-01T11:00:00+01:00",
                    "concept_id": "c_condition_number",
                    "problem_id": "pr_111111111111",
                    "mode": "practice",
                    "modality": "problem_solving",
                    "rubric_commit_id": rid,
                    "quality": 4,
                    "hint_rung": "R0",
                    "confidence": "high",
                    "miss_class": "none",
                    "evidence_summary": "Clean pass on problem A.",
                    "fsrs_eligible": True,
                },
                now="2026-11-01T11:01:00+01:00",
            )
            # Same day repeat of pr_111111111111 does NOT advance clean_streak
            st_repeat = student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-01T12:00:00+01:00",
                    "concept_id": "c_condition_number",
                    "problem_id": "pr_111111111111",
                    "mode": "practice",
                    "modality": "problem_solving",
                    "rubric_commit_id": rid,
                    "quality": 4,
                    "hint_rung": "R0",
                    "confidence": "high",
                    "miss_class": "none",
                    "evidence_summary": "Repeated same problem A.",
                    "fsrs_eligible": True,
                },
                now="2026-11-01T12:01:00+01:00",
            )["concept_state"]
            self.assertEqual(st_repeat["misconceptions"]["active"][0]["clean_streak"], 1)

            # Same day pass on distinct pr_222222222222 -> clean_streak = 2 -> resolved!
            st_resolved = student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-01T13:00:00+01:00",
                    "concept_id": "c_condition_number",
                    "problem_id": "pr_222222222222",
                    "mode": "practice",
                    "modality": "derivation",
                    "rubric_commit_id": rid,
                    "quality": 4,
                    "hint_rung": "R0",
                    "confidence": "high",
                    "miss_class": "none",
                    "evidence_summary": "Clean pass on distinct problem B.",
                    "fsrs_eligible": True,
                },
                now="2026-11-01T13:01:00+01:00",
            )["concept_state"]
            self.assertEqual(st_resolved["misconceptions"]["active"], [])
            self.assertEqual(len(st_resolved["misconceptions"]["resolved"]), 1)

            # Isolated mastered gates on c_matrix_norms:
            # Gate test 1: >= 3 days, mastery >= 0.75, R >= 0.85, 0 structural, BUT only 1 modality tested -> proficient
            rid_mn = student.commit_rubric(
                course_dir,
                {
                    "timestamp": "2026-11-01T08:00:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "modality": "recall",
                    "prompt_summary": "Norms.",
                    "expected_criteria": ["Submultiplicativity"],
                },
            )["rubric_commit_id"]
            for day_str in [f"2026-11-{d:02d}" for d in range(1, 9)]:
                student.log_assessment(
                    course_dir,
                    {
                        "timestamp": f"{day_str}T10:00:00+01:00",
                        "concept_id": "c_matrix_norms",
                        "mode": "review",
                        "modality": "recall",
                        "rubric_commit_id": rid_mn,
                        "quality": 4,
                        "hint_rung": "R0",
                        "confidence": "high",
                        "miss_class": "none",
                        "evidence_summary": "Perfect recall.",
                        "fsrs_eligible": True,
                    },
                    now=f"{day_str}T10:01:00+01:00",
                )
            st_one_mod = student.rebuild_state(course_dir, now="2026-11-08T10:05:00+01:00")["concepts"]["c_matrix_norms"]
            self.assertGreaterEqual(st_one_mod["mastery"]["mastery_score"], 0.75)
            self.assertEqual(st_one_mod["mastery"]["tier"], "proficient")

            # Gate test 2: adding 2nd modality promotes to mastered, then stale R_now (< 0.85) blocks mastered -> proficient
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-09T10:00:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "review",
                    "modality": "explanation",
                    "rubric_commit_id": rid_mn,
                    "quality": 4,
                    "hint_rung": "R0",
                    "confidence": "high",
                    "miss_class": "none",
                    "evidence_summary": "Perfect explanation.",
                    "fsrs_eligible": True,
                },
                now="2026-11-09T10:05:00+01:00",
            )
            st_mastered = student.rebuild_state(course_dir, now="2026-11-09T10:05:00+01:00")["concepts"]["c_matrix_norms"]
            self.assertEqual(st_mastered["mastery"]["tier"], "mastered")

            # Gate test 3: far later (2029-01-01), uniform e_i=1.0 preserves mastery_score >= 0.75,
            # so ONLY R_now < 0.85 blocks mastered -> proficient
            st_stale = student.rebuild_state(course_dir, now="2029-01-01T10:05:00+01:00")["concepts"]["c_matrix_norms"]
            self.assertGreaterEqual(st_stale["mastery"]["mastery_score"], 0.75)
            self.assertLess(st_stale["exam_readiness"]["projected_exam_retrievability"], 0.85)
            self.assertEqual(st_stale["mastery"]["tier"], "proficient")

            # Gate test 4: an active structural misconception alone blocks mastered even when
            # mastery_score >= 0.75, indep_days >= 3, >= 2 modalities >= 0.65, and R_now >= 0.85
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-10T10:00:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "review",
                    "modality": "recall",
                    "rubric_commit_id": rid_mn,
                    "quality": 2,
                    "hint_rung": "R2",
                    "confidence": "medium",
                    "miss_class": "structural",
                    "misconception_tags": ["isolated_structural_gate"],
                    "evidence_summary": "Structural miss despite high prior mastery.",
                    "fsrs_eligible": True,
                },
                now="2026-11-10T10:05:00+01:00",
            )
            st_struct = student.rebuild_state(course_dir, now="2026-11-10T10:05:00+01:00")["concepts"]["c_matrix_norms"]
            self.assertGreaterEqual(st_struct["mastery"]["mastery_score"], 0.75)
            self.assertEqual(len(st_struct["misconceptions"]["active"]), 1)
            self.assertEqual(st_struct["mastery"]["tier"], "proficient")


class VerifyTests(unittest.TestCase):
    def test_verify_course_passes_clean_and_catches_all_corruption_classes(self) -> None:
        import hashlib
        import kb
        import student

        with tempfile.TemporaryDirectory() as tmp:
            course_dir = _make_course(tmp, exam_dates=["2027-01-15"])
            src_file = course_dir / "sources" / "professor" / "notes.md"
            src_file.write_text("# Norms\nOperator norm definition.\n", encoding="utf-8")
            sha = hashlib.sha256(src_file.read_bytes()).hexdigest()
            kb.atomic_write_json(
                course_dir / "kb" / "ingest_manifest.json",
                {
                    "schema_version": 1,
                    "sources": {
                        "src_111111111111": {
                            "rel_path": "sources/professor/notes.md",
                            "sha256": sha,
                            "file_type": "markdown",
                            "authority": "professor",
                            "duplicate_paths": [],
                            "status": "completed",
                        }
                    },
                    "issues": [],
                },
            )
            rid = student.commit_rubric(
                course_dir,
                {
                    "timestamp": "2026-11-23T18:40:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "modality": "recall",
                    "prompt_summary": "State submultiplicativity.",
                    "expected_criteria": ["||AB|| <= ||A|| ||B||"],
                },
            )["rubric_commit_id"]
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-23T18:44:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "teach_check",
                    "modality": "recall",
                    "rubric_commit_id": rid,
                    "quality": 4,
                    "hint_rung": "R0",
                    "confidence": "high",
                    "miss_class": "none",
                    "evidence_summary": "Exact statement.",
                    "fsrs_eligible": True,
                },
                now="2026-11-23T18:45:00+01:00",
            )

            clean = student.verify_course(course_dir)
            self.assertTrue(clean["ok"], clean)
            self.assertTrue(all(clean["checks"].values()))

            # 1. Tampered state.json breaks rebuild idempotency
            state_path = course_dir / "student" / "state.json"
            orig_state = json.loads(state_path.read_text(encoding="utf-8"))
            tampered_state = json.loads(json.dumps(orig_state))
            tampered_state["concepts"]["c_matrix_norms"]["mastery"]["mastery_score"] = 0.9999
            kb.atomic_write_json(state_path, tampered_state)
            res_state = student.verify_course(course_dir)
            self.assertFalse(res_state["ok"])
            self.assertFalse(res_state["checks"]["rebuild_idempotency"])
            kb.atomic_write_json(state_path, orig_state)

            # 2. Tampered source hash caught
            src_file.write_text("# Tampered\n", encoding="utf-8")
            res_hash = student.verify_course(course_dir)
            self.assertFalse(res_hash["ok"])
            self.assertFalse(res_hash["checks"]["source_hashes"])
            src_file.write_text("# Norms\nOperator norm definition.\n", encoding="utf-8")

            # 3. Uncovered completed PDF page caught
            manifest_path = course_dir / "kb" / "ingest_manifest.json"
            orig_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            bad_manifest = json.loads(json.dumps(orig_manifest))
            pdf_file = course_dir / "sources" / "professor" / "lec.pdf"
            pdf_file.write_bytes(b"%PDF-1.4\n")
            bad_manifest["sources"]["src_222222222222"] = {
                "rel_path": "sources/professor/lec.pdf",
                "sha256": hashlib.sha256(pdf_file.read_bytes()).hexdigest(),
                "file_type": "pdf",
                "authority": "professor",
                "duplicate_paths": [],
                "page_count": 2,
                "pages": {"1": {"status": "extracted"}, "2": {"status": "pending"}},
                "status": "completed",
            }
            kb.atomic_write_json(manifest_path, bad_manifest)
            res_cov = student.verify_course(course_dir)
            self.assertFalse(res_cov["ok"])
            self.assertFalse(res_cov["checks"]["pdf_page_coverage"])
            kb.atomic_write_json(manifest_path, orig_manifest)

            # 4. Concept DAG cycle caught
            concepts_path = course_dir / "kb" / "concepts.jsonl"
            orig_concepts = concepts_path.read_text(encoding="utf-8")
            cyc_record = json.loads(orig_concepts.splitlines()[0])
            cyc_record["prerequisites"] = ["c_condition_number"]
            concepts_path.write_text(orig_concepts + json.dumps(cyc_record) + "\n", encoding="utf-8")
            res_dag = student.verify_course(course_dir)
            self.assertFalse(res_dag["ok"])
            self.assertFalse(res_dag["checks"]["dag_acyclic"])
            concepts_path.write_text(orig_concepts, encoding="utf-8")

            # 5. Dangling concept reference in propositions.jsonl caught
            props_path = course_dir / "kb" / "propositions.jsonl"
            orig_props = props_path.read_text(encoding="utf-8")
            bad_prop = json.loads(orig_props.splitlines()[0])
            bad_prop["prop_id"] = "p_deadbeef1234"
            bad_prop["concept_ids"] = ["c_missing_concept"]
            props_path.write_text(orig_props + json.dumps(bad_prop) + "\n", encoding="utf-8")
            res_ref = student.verify_course(course_dir)
            self.assertFalse(res_ref["ok"])
            self.assertFalse(res_ref["checks"]["referential_integrity"])
            props_path.write_text(orig_props, encoding="utf-8")

            # 6. Wrong schema_version on state.json marks BOTH syntax_and_schema and rebuild_idempotency False,
            # while unaffected checks (dag_acyclic, source_hashes) still run and pass.
            bad_state = json.loads(json.dumps(orig_state))
            bad_state["schema_version"] = 99
            kb.atomic_write_json(state_path, bad_state)
            res_schema = student.verify_course(course_dir)
            self.assertFalse(res_schema["ok"])
            self.assertFalse(res_schema["checks"]["syntax_and_schema"])
            self.assertFalse(res_schema["checks"]["rebuild_idempotency"])
            self.assertTrue(res_schema["checks"]["dag_acyclic"])
            self.assertTrue(res_schema["checks"]["source_hashes"])
            kb.atomic_write_json(state_path, orig_state)

            # 7. Path-escaping rel_path in manifest rejected without reading outside course_dir
            escape_manifest = json.loads(json.dumps(orig_manifest))
            escape_manifest["sources"]["src_111111111111"]["rel_path"] = "../../etc/passwd"
            kb.atomic_write_json(manifest_path, escape_manifest)
            res_escape = student.verify_course(course_dir)
            self.assertFalse(res_escape["ok"])
            self.assertFalse(res_escape["checks"]["source_hashes"])
            kb.atomic_write_json(manifest_path, orig_manifest)

            # 8. Duplicate rubric_commit_id caught
            rub_path = course_dir / "student" / "rubrics_committed.jsonl"
            orig_rubs = rub_path.read_text(encoding="utf-8")
            rub_path.write_text(orig_rubs + orig_rubs, encoding="utf-8")
            res_dup_rub = student.verify_course(course_dir)
            self.assertFalse(res_dup_rub["ok"])
            self.assertFalse(res_dup_rub["checks"]["id_regexes"])
            rub_path.write_text(orig_rubs, encoding="utf-8")

            # 9. Duplicate override event_id caught
            ass_path = course_dir / "student" / "assessments.jsonl"
            orig_ass = ass_path.read_text(encoding="utf-8")
            first_ev = json.loads(orig_ass.splitlines()[0])
            dup_ov = {
                "schema_version": 1,
                "event_type": "assessment_override",
                "event_id": first_ev["event_id"],
                "timestamp": "2026-11-23T18:45:00+01:00",
                "target_event_id": first_ev["event_id"],
                "initiated_by": "student",
                "reason": "Duplicate event id",
                "patched_fields": {"quality": 4},
            }
            ass_path.write_text(orig_ass + json.dumps(dup_ov) + "\n", encoding="utf-8")
            res_dup_ev = student.verify_course(course_dir)
            self.assertFalse(res_dup_ev["ok"])
            self.assertFalse(res_dup_ev["checks"]["id_regexes"])
            ass_path.write_text(orig_ass, encoding="utf-8")


class CliAndE2ELifecycleTests(unittest.TestCase):
    def _run(self, script: str, args: list[str], stdin_data: dict | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), *args],
            input=json.dumps(stdin_data) if stdin_data is not None else None,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_full_v01_e2e_lifecycle_and_cli_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            courses_root.mkdir()

            # 1. kb.py init
            p_init = self._run("kb.py", ["init", "numerical_methods", "--root", str(courses_root)])
            self.assertEqual(p_init.returncode, 0, p_init.stderr)
            course_dir = courses_root / "numerical_methods"

            # Update EXAMRULES.md with an upcoming exam date
            er_path = course_dir / "EXAMRULES.md"
            er_path.write_text(
                er_path.read_text(encoding="utf-8").replace("exam_dates: []", 'exam_dates:\n  - "2027-01-15"'),
                encoding="utf-8",
            )

            # 2. Add a Markdown professor source -> ingest.py scan & plan
            md_path = course_dir / "sources" / "professor" / "lecture_01.md"
            md_path.write_text("# Matrix Norms\nSubmultiplicativity ||AB|| <= ||A|| ||B||.\n", encoding="utf-8")

            p_scan = self._run("ingest.py", ["scan", "--course", "numerical_methods", "--root", str(courses_root)])
            self.assertEqual(p_scan.returncode, 0, p_scan.stderr)

            p_plan = self._run("ingest.py", ["plan", "--course", "numerical_methods", "--root", str(courses_root)])
            self.assertEqual(p_plan.returncode, 0, p_plan.stderr)
            plan_out = json.loads(p_plan.stdout)
            self.assertEqual(len(plan_out["chunks"]), 1)
            chunk = plan_out["chunks"][0]

            # 3. kb.py commit + ingest.py report
            import hashlib
            sha = hashlib.sha256(md_path.read_bytes()).hexdigest()
            p_commit = self._run(
                "kb.py",
                ["commit", "--course", "numerical_methods", "--root", str(courses_root), "--stdin"],
                stdin_data={
                    "source_id": chunk["source_id"],
                    "chunk_id": chunk["chunk_id"],
                    "concepts": [
                        {
                            "concept_id": "c_matrix_norms",
                            "title": "Matrix Norms",
                            "summary": "Induced norms and submultiplicativity.",
                            "prerequisites": [],
                            "supported_modalities": ["recall", "explanation", "derivation"],
                            "exam_relevance": 0.90,
                            "difficulty_prior": 0.45,
                            "source_authority": "professor",
                            "provenance": [
                                {
                                    "source_id": chunk["source_id"],
                                    "rel_path": "sources/professor/lecture_01.md",
                                    "sha256": sha,
                                    "authority": "professor",
                                    "locator": {"type": "markdown", "line_start": 1, "line_end": 2, "section": "1"},
                                    "extraction_confidence": "high",
                                }
                            ],
                        }
                    ],
                },
            )
            self.assertEqual(p_commit.returncode, 0, p_commit.stderr)

            p_report = self._run("ingest.py", ["report", "--course", "numerical_methods", "--root", str(courses_root)])
            self.assertEqual(p_report.returncode, 0, p_report.stderr)
            self.assertTrue(json.loads(p_report.stdout)["coverage_ok"])

            # 4. student.py commit-rubric
            p_rub = self._run(
                "student.py",
                ["commit-rubric", "--course", "numerical_methods", "--root", str(courses_root), "--stdin"],
                stdin_data={
                    "timestamp": "2026-11-23T18:40:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "modality": "derivation",
                    "prompt_summary": "Prove submultiplicativity.",
                    "expected_criteria": ["||ABx|| <= ||A|| ||Bx|| <= ||A|| ||B|| ||x||"],
                },
            )
            self.assertEqual(p_rub.returncode, 0, p_rub.stderr)
            rid = json.loads(p_rub.stdout)["rubric_commit_id"]

            # 5. student.py log-assessment
            p_assess = self._run(
                "student.py",
                [
                    "log-assessment",
                    "--course",
                    "numerical_methods",
                    "--now",
                    "2026-11-23T18:44:15+01:00",
                    "--root",
                    str(courses_root),
                    "--stdin",
                ],
                stdin_data={
                    "timestamp": "2026-11-23T18:44:12+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "teach_check",
                    "modality": "derivation",
                    "rubric_commit_id": rid,
                    "quality": 2,
                    "hint_rung": "R2",
                    "confidence": "high",
                    "miss_class": "execution",
                    "evidence_summary": "Needed R2 hint on sup step.",
                    "fsrs_eligible": True,
                },
            )
            self.assertEqual(p_assess.returncode, 0, p_assess.stderr)
            assess_out = json.loads(p_assess.stdout)
            self.assertIn("c_matrix_norms", assess_out["receipt"])
            eid = assess_out["event_id"]

            # 6. student.py log-override
            p_ov = self._run(
                "student.py",
                [
                    "log-override",
                    "--course",
                    "numerical_methods",
                    "--now",
                    "2026-11-23T18:45:31+01:00",
                    "--root",
                    str(courses_root),
                    "--stdin",
                ],
                stdin_data={
                    "timestamp": "2026-11-23T18:45:30+01:00",
                    "target_event_id": eid,
                    "initiated_by": "student",
                    "reason": "Supremum step was on previous page.",
                    "patched_fields": {"quality": 3, "hint_rung": "R1", "miss_class": "careless"},
                },
            )
            self.assertEqual(p_ov.returncode, 0, p_ov.stderr)
            self.assertEqual(json.loads(p_ov.stdout)["merged"]["quality"], 3)

            # 7. student.py rebuild & status
            p_reb = self._run(
                "student.py",
                ["rebuild", "--course", "numerical_methods", "--now", "2026-11-23T18:45:31+01:00", "--root", str(courses_root)],
            )
            self.assertEqual(p_reb.returncode, 0, p_reb.stderr)

            p_stat = self._run("student.py", ["status", "--course", "numerical_methods", "--root", str(courses_root)])
            self.assertEqual(p_stat.returncode, 0, p_stat.stderr)
            self.assertEqual(json.loads(p_stat.stdout)["event_count"], 2)

            # 8. schedule.py recommend & explain
            p_rec = self._run(
                "schedule.py",
                ["recommend", "--course", "numerical_methods", "--now", "2026-11-23T18:45:31+01:00", "--root", str(courses_root)],
            )
            self.assertEqual(p_rec.returncode, 0, p_rec.stderr)
            self.assertEqual(json.loads(p_rec.stdout)["recommendations"][0]["concept_id"], "c_matrix_norms")

            p_exp = self._run(
                "schedule.py",
                [
                    "explain",
                    "--course",
                    "numerical_methods",
                    "--concept",
                    "c_matrix_norms",
                    "--now",
                    "2026-11-23T18:45:31+01:00",
                    "--root",
                    str(courses_root),
                ],
            )
            self.assertEqual(p_exp.returncode, 0, p_exp.stderr)
            self.assertTrue(json.loads(p_exp.stdout)["ok"])

            # 9. student.py verify
            p_ver = self._run("student.py", ["verify", "--course", "numerical_methods", "--root", str(courses_root)])
            self.assertEqual(p_ver.returncode, 0, p_ver.stderr)
            ver_out = json.loads(p_ver.stdout)
            self.assertTrue(ver_out["ok"], ver_out)
            self.assertTrue(all(ver_out["checks"].values()))

            # Error CLI exit code on invalid JSON payload and non-list misconception_tags (no traceback)
            p_bad = self._run(
                "student.py",
                ["log-assessment", "--course", "numerical_methods", "--root", str(courses_root), "--stdin"],
                stdin_data={"concept_id": "c_missing"},
            )
            self.assertNotEqual(p_bad.returncode, 0)

            p_bad_tags = self._run(
                "student.py",
                ["log-assessment", "--course", "numerical_methods", "--root", str(courses_root), "--stdin"],
                stdin_data={
                    "timestamp": "2026-11-23T18:50:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "teach_check",
                    "modality": "derivation",
                    "rubric_commit_id": rid,
                    "quality": 3,
                    "hint_rung": "R0",
                    "confidence": "high",
                    "miss_class": "none",
                    "misconception_tags": 123,
                    "evidence_summary": "Non-list tags should return clean JSON error.",
                    "fsrs_eligible": True,
                },
            )
            self.assertEqual(p_bad_tags.returncode, 1)
            self.assertFalse(json.loads(p_bad_tags.stderr)["ok"])


class DashboardTests(unittest.TestCase):
    def _extract_embedded_payload(self, html: str) -> tuple[str, dict]:
        marker = '<script id="tutor-studio-data" type="application/json">'
        start = html.find(marker)
        self.assertNotEqual(start, -1, "Missing embedded JSON script tag")
        start += len(marker)
        end = html.find("</script>", start)
        self.assertNotEqual(end, -1, "Unterminated embedded JSON script tag")
        raw_json = html[start:end]
        return raw_json, json.loads(raw_json)

    def _run_cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "student.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_empty_course_dashboard_renders_cleanly(self) -> None:
        import kb
        import student

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("empty_course", courses_root=courses_root)
            html, payload = student.render_dashboard_html(course_dir, now="2026-11-30T10:00:00+01:00")
            raw_json, decoded = self._extract_embedded_payload(html)

            self.assertEqual(decoded, payload)
            self.assertNotIn(student.DASHBOARD_DATA_PLACEHOLDER, html)
            self.assertNotIn("</script>", raw_json)
            self.assertEqual(decoded["course"]["slug"], "empty_course")
            self.assertEqual(decoded["concepts"], [])
            self.assertEqual(decoded["course"]["due_now"], 0)
            self.assertEqual(len(decoded["activity"]["days_14"]), 14)
            self.assertEqual(decoded["activity"]["streak_days"], 0)

    def test_populated_italian_course_with_dag_misconceptions_and_exam_cap(self) -> None:
        import kb
        import student

        with tempfile.TemporaryDirectory() as tmp:
            course_dir = _make_course(tmp, exam_dates=["2026-12-05"])
            exam_rules_path = course_dir / "EXAMRULES.md"
            exam_rules_path.write_text(
                exam_rules_path.read_text(encoding="utf-8").replace("exam_language: en", "exam_language: it"),
                encoding="utf-8",
            )

            # Add a second proposition and a derivation chain
            prov = [
                {
                    "source_id": "src_a19f02bc1188",
                    "rel_path": "sources/professor/lecture_03_conditioning.pdf",
                    "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                    "authority": "professor",
                    "locator": {"type": "pdf_page", "page": 8, "section": "2.3", "visual_elements": ["equation"]},
                    "extraction_confidence": "high",
                }
            ]
            kb.commit_kb(
                course_dir,
                {
                    "propositions": [
                        {
                            "prop_id": "p_11a0bc9012ef",
                            "concept_ids": ["c_condition_number"],
                            "kind": "formula",
                            "statement": "dx = A^-1 db for nonsingular A.",
                            "source_authority": "professor",
                            "provenance": prov,
                        }
                    ],
                    "chains": [
                        {
                            "chain_id": "ch_9f012bc44a7e",
                            "concept_id": "c_condition_number",
                            "kind": "derivation",
                            "premises": ["p_11a0bc9012ef"],
                            "conclusion": "p_4c89e1a03f12",
                            "justification": "Apply induced norm submultiplicativity.",
                            "source_authority": "professor",
                            "provenance": prov,
                        }
                    ],
                },
            )

            rub_cond = student.commit_rubric(
                course_dir,
                {
                    "timestamp": "2026-11-28T10:00:00+01:00",
                    "concept_id": "c_condition_number",
                    "modality": "derivation",
                    "prompt_summary": "Derive RHS perturbation bound.",
                    "expected_criteria": ["Submultiplicativity", "Norm inversion"],
                    "common_traps": ["Wrong inequality direction"],
                },
            )["rubric_commit_id"]

            # Day 1: introduce active misconception 'trap_active' + 'trap_resolved'
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-28T10:05:00+01:00",
                    "concept_id": "c_condition_number",
                    "mode": "teach_check",
                    "modality": "derivation",
                    "rubric_commit_id": rub_cond,
                    "quality": 2,
                    "hint_rung": "R2",
                    "confidence": "high",
                    "miss_class": "execution",
                    "misconception_tags": ["trap_resolved"],
                    "evidence_summary": "Inverted inequality initially.",
                    "fsrs_eligible": True,
                },
                now="2026-11-28T10:06:00+01:00",
            )
            # Day 2 & Day 3: two clean passes resolve 'trap_resolved'; high rating triggers exam cap before 2026-12-05
            for ts in ("2026-11-29T10:05:00+01:00", "2026-11-30T10:05:00+01:00"):
                student.log_assessment(
                    course_dir,
                    {
                        "timestamp": ts,
                        "concept_id": "c_condition_number",
                        "mode": "review",
                        "modality": "derivation",
                        "rubric_commit_id": rub_cond,
                        "quality": 4,
                        "hint_rung": "R0",
                        "confidence": "high",
                        "miss_class": "none",
                        "misconception_tags": [],
                        "evidence_summary": "Clean derivation without hints.",
                        "fsrs_eligible": True,
                    },
                    now=ts,
                )

            # Add an active misconception on c_matrix_norms
            rub_norm = student.commit_rubric(
                course_dir,
                {
                    "timestamp": "2026-11-30T10:10:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "modality": "recall",
                    "prompt_summary": "State induced operator norm definition.",
                    "expected_criteria": ["Supremum over nonzero x"],
                    "common_traps": ["Frobenius vs spectral confusion"],
                },
            )["rubric_commit_id"]
            student.log_assessment(
                course_dir,
                {
                    "timestamp": "2026-11-30T10:15:00+01:00",
                    "concept_id": "c_matrix_norms",
                    "mode": "review",
                    "modality": "recall",
                    "rubric_commit_id": rub_norm,
                    "quality": 1,
                    "hint_rung": "R3",
                    "confidence": "high",
                    "miss_class": "discrimination",
                    "misconception_tags": ["frobenius_not_induced"],
                    "evidence_summary": "Confused Frobenius with induced 2-norm.",
                    "fsrs_eligible": True,
                },
                now="2026-11-30T10:20:00+01:00",
            )

            html, _ = student.render_dashboard_html(course_dir, now="2026-11-30T10:20:00+01:00")
            _, data = self._extract_embedded_payload(html)

            self.assertEqual(data["course"]["exam_language"], "it")
            self.assertEqual(data["course"]["next_exam"], "2026-12-05")
            self.assertEqual(data["course"]["days_to_exam"], 5)
            self.assertEqual(data["course"]["summary"]["total_concepts"], 2)
            self.assertEqual(data["activity"]["streak_days"], 3)
            self.assertTrue(data["activity"]["studied_today"])
            self.assertAlmostEqual(data["fsrs_config"]["w20"], 0.1542, places=4)

            by_id = {c["concept_id"]: c for c in data["concepts"]}
            self.assertIn("c_condition_number", by_id)
            self.assertIn("c_matrix_norms", by_id)

            cond = by_id["c_condition_number"]
            self.assertEqual(cond["prerequisites"], ["c_matrix_norms"])
            self.assertIsNotNone(cond["interval_capped_reason"])
            self.assertEqual(set(cond["next_intervals_days"].keys()), {"1", "2", "3", "4"})
            self.assertLessEqual(cond["next_intervals_days"]["4"], 3)  # exam-capped at 2026-12-05 - 2d buffer
            self.assertEqual([m["tag"] for m in cond["misconceptions"]["resolved"]], ["trap_resolved"])
            self.assertEqual(len(cond["propositions"]), 2)
            self.assertEqual(len(cond["chains"]), 1)
            self.assertEqual(len(cond["problems"]), 1)

            # Verify 6 priority factor contributions sum to priority
            factor_sum = sum(f["contribution"] for f in cond["factors"].values())
            self.assertAlmostEqual(factor_sum, cond["priority"], places=3)

            norms = by_id["c_matrix_norms"]
            self.assertEqual([m["tag"] for m in norms["misconceptions"]["active"]], ["frobenius_not_induced"])
            self.assertEqual(len(data["active_misconceptions"]), 1)
            self.assertEqual(data["active_misconceptions"][0]["concept_id"], "c_matrix_norms")

            # Verify chronological metadata extraction and source module formatting
            self.assertEqual(norms["chronology"]["order"], 1)
            self.assertEqual(cond["chronology"]["order"], 2)
            self.assertEqual(norms["chronology"]["module_title"], "03 · Conditioning" if norms["chronology"]["module_title"].startswith("03") else "Lecture 03 Conditioning")
            self.assertEqual(
                student._clean_source_module_title("sources/professor/Introduction and Context 3e2f83c3d9b380089913d6be3daba3f8.pdf"),
                "Introduction and Context",
            )
            self.assertEqual(
                student._clean_source_module_title("sources/external/04_hw_optimizations.md"),
                "04 · HW Optimizations",
            )

    def test_xss_escaping_and_unicode_preservation(self) -> None:
        import kb
        import student

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("xss_course", courses_root=courses_root)
            prov = [
                {
                    "source_id": "src_a19f02bc1188",
                    "rel_path": "sources/professor/notes.md",
                    "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                    "authority": "professor",
                    "locator": {"type": "markdown", "line_start": 1, "line_end": 5, "section": "Intro"},
                    "extraction_confidence": "high",
                }
            ]
            malicious_title = "Norms </script><img src=x onerror=alert(1)> & κ(A)"
            malicious_summary = "Check ‖A‖·‖A⁻¹‖ >= 1 && <script>evil()</script> \u2028 line"
            kb.commit_kb(
                course_dir,
                {
                    "concepts": [
                        {
                            "concept_id": "c_xss_test",
                            "title": malicious_title,
                            "summary": malicious_summary,
                            "prerequisites": [],
                            "supported_modalities": ["recall"],
                            "exam_relevance": 0.9,
                            "difficulty_prior": 0.5,
                            "source_authority": "professor",
                            "provenance": prov,
                        }
                    ]
                },
            )
            html, _ = student.render_dashboard_html(course_dir, now="2026-11-30T10:00:00+01:00")
            raw_json, decoded = self._extract_embedded_payload(html)

            self.assertNotIn("</script>", raw_json)
            self.assertNotIn("<img", raw_json)
            self.assertNotIn("<script>", raw_json)
            self.assertNotIn("\u2028", raw_json)
            self.assertEqual(decoded["concepts"][0]["title"], malicious_title)
            self.assertEqual(decoded["concepts"][0]["summary"], malicious_summary)

    def test_cli_out_atomic_write_and_readonly_guarantee(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            course_dir = _make_course(tmp, exam_dates=["2027-01-15"])
            courses_root = course_dir.parent

            def _snapshot_tree(root: Path) -> dict[str, bytes]:
                snap: dict[str, bytes] = {}
                for sub in ("kb", "student"):
                    for p in sorted((root / sub).rglob("*")):
                        if p.is_file():
                            snap[str(p.relative_to(root))] = p.read_bytes()
                return snap

            before = _snapshot_tree(course_dir)
            out_file = Path(tmp) / "artifacts" / "course_dashboard.html"

            # 1. --out mode writes HTML atomically and returns compact JSON summary
            proc_out = self._run_cli(
                [
                    "dashboard",
                    "--course",
                    "numerical_methods",
                    "--out",
                    str(out_file),
                    "--now",
                    "2026-11-30T10:00:00+01:00",
                    "--root",
                    str(courses_root),
                ]
            )
            self.assertEqual(proc_out.returncode, 0, proc_out.stderr)
            summary = json.loads(proc_out.stdout)
            self.assertTrue(summary["ok"])
            self.assertEqual(summary["course_slug"], "numerical_methods")
            self.assertEqual(summary["output_path"], str(out_file))
            self.assertEqual(summary["concepts"], 2)
            self.assertEqual(summary["due_now"], 0)
            self.assertTrue(out_file.exists())

            # 2. stdout mode outputs raw HTML matching --out file
            proc_stdout = self._run_cli(
                [
                    "dashboard",
                    "--course",
                    "numerical_methods",
                    "--now",
                    "2026-11-30T10:00:00+01:00",
                    "--root",
                    str(courses_root),
                ]
            )
            self.assertEqual(proc_stdout.returncode, 0, proc_stdout.stderr)
            self.assertEqual(proc_stdout.stdout, out_file.read_text(encoding="utf-8"))

            # 3. Protected course directory write refusal
            proc_bad_out = self._run_cli(
                [
                    "dashboard",
                    "--course",
                    "numerical_methods",
                    "--out",
                    str(course_dir / "student" / "dashboard.html"),
                    "--root",
                    str(courses_root),
                ]
            )
            self.assertEqual(proc_bad_out.returncode, 1)
            self.assertFalse(json.loads(proc_bad_out.stderr)["ok"])

            # 4. Read-only guarantee: kb/ and student/ untouched
            after = _snapshot_tree(course_dir)
            self.assertEqual(before, after)

    def test_template_and_core_rule_constraints(self) -> None:
        template_text = (ROOT / "assets" / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js", template_text)
        self.assertNotIn(":root", template_text)
        self.assertNotIn("text-[10px]", template_text)
        self.assertNotIn("text-[11px]", template_text)

        rule_bytes = (ROOT / ".agents" / "rules" / "tutor-core.md").read_bytes()
        self.assertLess(len(rule_bytes), 6144)

    def test_input_file_cli_and_multi_harness_layout(self) -> None:
        # 1. Verify CLAUDE.md and .claude/skills/* exist as real regular files (not symlinks) matching .agents/skills/*
        claude_md = ROOT / "CLAUDE.md"
        self.assertTrue(claude_md.is_file())
        self.assertFalse(claude_md.is_symlink())
        self.assertIn("@AGENTS.md", claude_md.read_text(encoding="utf-8"))
        self.assertIn("@.agents/rules/tutor-core.md", claude_md.read_text(encoding="utf-8"))

        for skill_name in ("ingest-course", "study-session", "review-queue"):
            canonical = ROOT / ".agents" / "skills" / skill_name / "SKILL.md"
            claude_shim = ROOT / ".claude" / "skills" / skill_name / "SKILL.md"
            self.assertTrue(canonical.is_file())
            self.assertTrue(claude_shim.is_file())
            self.assertFalse(claude_shim.is_symlink())
            self.assertIn(f".agents/skills/{skill_name}/SKILL.md", claude_shim.read_text(encoding="utf-8"))

        # 2. Verify --input <utf8_bom_file> on student.py commit-rubric and --open validation on dashboard
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            _make_course(tmp)
            courses_root = tmp_path / "courses"

            rubric_payload = {
                "concept_id": "c_condition_number",
                "modality": "derivation",
                "problem_id": None,
                "prompt_summary": "Dimostrare il bound relativo ≤ κ(A).",
                "expected_criteria": ["Usare ||b|| <= ||A|| ||x||"],
                "common_traps": ["Direzione disuguaglianza invertita"],
            }
            rub_file = tmp_path / "rubric_bom.json"
            rub_file.write_bytes(b"\xef\xbb\xbf" + json.dumps(rubric_payload, ensure_ascii=False).encode("utf-8"))

            proc_rub = self._run_cli(
                [
                    "commit-rubric",
                    "--course",
                    "numerical_methods",
                    "--input",
                    str(rub_file),
                    "--root",
                    str(courses_root),
                ]
            )
            self.assertEqual(proc_rub.returncode, 0, proc_rub.stderr)
            self.assertRegex(json.loads(proc_rub.stdout)["rubric_commit_id"], r"^rub_[0-9a-f]{12}$")

            proc_open_err = self._run_cli(
                [
                    "dashboard",
                    "--course",
                    "numerical_methods",
                    "--open",
                    "--root",
                    str(courses_root),
                ]
            )
            self.assertEqual(proc_open_err.returncode, 1)
            self.assertIn("--open requires --out", proc_open_err.stderr)

            # 3. Dashboard --out must refuse overwriting EXAMRULES.md or another course's protected dirs
            for forbidden_out in (
                courses_root / "numerical_methods" / "EXAMRULES.md",
                courses_root / "other_course" / "student" / "state.json",
            ):
                proc_forbidden = self._run_cli(
                    [
                        "dashboard",
                        "--course",
                        "numerical_methods",
                        "--out",
                        str(forbidden_out),
                        "--root",
                        str(courses_root),
                    ]
                )
                self.assertEqual(proc_forbidden.returncode, 1)


if __name__ == "__main__":
    unittest.main()

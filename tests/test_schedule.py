"""Unit tests for scripts/schedule.py."""

import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


class FsrsEngineTests(unittest.TestCase):
    def test_initial_reviews_match_reference_vectors_and_blueprint_worked_example(self) -> None:
        import schedule

        t0 = "2026-11-23T18:44:12+01:00"
        expected = {
            1: (0.2120000000, 6.4133000000, "relearning", 1),
            2: (1.2931000000, 5.1121707056, "review", 0),
            3: (2.3065000000, 2.1181039705, "review", 0),
            4: (8.2956000000, 1.0000000000, "review", 0),
        }
        for rating, (exp_s, exp_d, exp_state, exp_lapses) in expected.items():
            out = schedule.review_fsrs(schedule.empty_fsrs_state(), rating, t0, modality="derivation")
            self.assertAlmostEqual(out["stability"], exp_s, delta=1e-6)
            self.assertAlmostEqual(out["difficulty"], exp_d, delta=1e-6)
            self.assertEqual(out["state"], exp_state)
            self.assertEqual(out["reps"], 1)
            self.assertEqual(out["lapses"], exp_lapses)
            self.assertEqual(out["last_logical_day"], "2026-11-23")

        # Blueprint Section 3.5 C worked example for c_condition_number (Good at 18:44+01:00)
        good_out = schedule.review_fsrs(schedule.empty_fsrs_state(), 3, t0, modality="derivation")
        self.assertEqual(good_out["due_date"], "2026-11-25T04:00:00+01:00")
        self.assertEqual(good_out["uncapped_due_date"], "2026-11-25T04:00:00+01:00")
        self.assertIsNone(good_out["interval_capped_reason"])
        self.assertAlmostEqual(schedule.retrievability(53, good_out["stability"]), 0.6144755920, delta=1e-6)

    def test_multiday_recall_and_lapse_floor_and_negative_elapsed_guard(self) -> None:
        import schedule

        s0 = schedule.review_fsrs(schedule.empty_fsrs_state(), 3, "2026-11-23T18:44:12+01:00")

        # 2 logical days later: Hard / Good / Easy
        t_2d = "2026-11-25T10:00:00+01:00"
        recall_expected = {
            2: (7.5133203668, 4.7586301192, "2026-12-03T04:00:00+01:00"),
            3: (10.9643323358, 2.1169858665, "2026-12-06T04:00:00+01:00"),
            4: (18.5217541818, 1.0000000000, "2026-12-14T04:00:00+01:00"),
        }
        for rating, (exp_s, exp_d, exp_due) in recall_expected.items():
            out = schedule.review_fsrs(s0, rating, t_2d)
            self.assertAlmostEqual(out["stability"], exp_s, delta=1e-6)
            self.assertAlmostEqual(out["difficulty"], exp_d, delta=1e-6)
            self.assertEqual(out["due_date"], exp_due)
            self.assertEqual(out["state"], "review")
            self.assertEqual(out["reps"], 2)

        # 5 logical days later: Lapse (Again)
        lapsed = schedule.review_fsrs(s0, 1, "2026-11-28T10:00:00+01:00")
        self.assertAlmostEqual(lapsed["stability"], 0.6825982500, delta=1e-6)
        self.assertAlmostEqual(lapsed["difficulty"], 7.4002743720, delta=1e-6)
        self.assertEqual(lapsed["state"], "relearning")
        self.assertEqual(lapsed["lapses"], 1)

        # 7 consecutive daily lapses from init(Again) hit S_MIN = 0.01
        cur = schedule.review_fsrs(schedule.empty_fsrs_state(), 1, "2026-11-01T12:00:00+01:00")
        for day in range(2, 9):
            cur = schedule.review_fsrs(cur, 1, f"2026-11-{day:02d}T12:00:00+01:00")
        self.assertEqual(cur["stability"], 0.01)
        self.assertAlmostEqual(cur["difficulty"], 9.9851121473, delta=1e-6)

        # Retrievability guards
        self.assertEqual(schedule.retrievability(-10.0, 2.3065), 1.0)
        self.assertEqual(schedule.retrievability(5.0, 0.0), 0.0)

    def test_same_day_rollover_short_term_stability_and_difficulty_update(self) -> None:
        import schedule

        # 2026-11-23T23:30 and 2026-11-24T02:30 are both logical day 2026-11-23 (< 04:00 rollover)
        self.assertEqual(schedule.logical_day("2026-11-24T02:30:00+01:00"), dt.date(2026, 11, 23))
        self.assertEqual(schedule.logical_day("2026-11-24T04:00:00+01:00"), dt.date(2026, 11, 24))

        s_again = schedule.review_fsrs(schedule.empty_fsrs_state(), 1, "2026-11-23T23:30:00+01:00")
        expected_again = {
            1: (0.0833567171, 8.8120760996),
            2: (0.1433987477, 7.6099813998),
            3: (0.2466891878, 6.4078867000),
            4: (0.4243799639, 5.2057920002),
        }
        for rating, (exp_s, exp_d) in expected_again.items():
            out = schedule.review_fsrs(s_again, rating, "2026-11-24T02:30:00+01:00")
            self.assertAlmostEqual(out["stability"], exp_s, delta=1e-6)
            self.assertAlmostEqual(out["difficulty"], exp_d, delta=1e-6)

        # Same-day Good from init(Good) floors S >= S_prev and still updates difficulty
        s_good = schedule.review_fsrs(schedule.empty_fsrs_state(), 3, "2026-11-23T23:30:00+01:00")
        same_good = schedule.review_fsrs(s_good, 3, "2026-11-24T02:30:00+01:00")
        self.assertAlmostEqual(same_good["stability"], 2.3065000000, delta=1e-6)
        self.assertAlmostEqual(same_good["difficulty"], 2.1169858665, delta=1e-6)


class RatingMappingTests(unittest.TestCase):
    def test_top_to_bottom_priority_chain_and_edge_cases(self) -> None:
        import schedule

        # Rule 1 (Again = 1): quality <= 1 OR R4/R5 OR structural miss
        self.assertEqual(schedule.map_assessment_to_rating(0, "R0", "high", "none"), 1)
        self.assertEqual(schedule.map_assessment_to_rating(1, "R0", "medium", "none"), 1)
        self.assertEqual(schedule.map_assessment_to_rating(4, "R4", "high", "none"), 1)
        self.assertEqual(schedule.map_assessment_to_rating(3, "R5", None, "none"), 1)
        self.assertEqual(schedule.map_assessment_to_rating(4, "R0", "high", "structural"), 1)

        # Rule 2 (Hard = 2): quality == 2 OR R2/R3 (after Rule 1 misses)
        self.assertEqual(schedule.map_assessment_to_rating(2, "R0", "high", "execution"), 2)
        self.assertEqual(schedule.map_assessment_to_rating(4, "R2", "high", "careless"), 2)
        self.assertEqual(schedule.map_assessment_to_rating(3, "R3", None, "cue"), 2)

        # Rule 3 (Hard = 2): hesitant quality == 3 with idk/low confidence
        self.assertEqual(schedule.map_assessment_to_rating(3, "R0", "idk", "none"), 2)
        self.assertEqual(schedule.map_assessment_to_rating(3, "R1", "low", "careless"), 2)

        # Rule 4 (Easy = 4): quality == 4 at R0 with medium/high/None confidence
        self.assertEqual(schedule.map_assessment_to_rating(4, "R0", "medium", "none"), 4)
        self.assertEqual(schedule.map_assessment_to_rating(4, "R0", "high", "none"), 4)
        self.assertEqual(schedule.map_assessment_to_rating(4, "R0", None, "none"), 4)

        # Rule 5 (Good = 3): remaining valid cases, including quality=4 with low/R1 and quality=3 with high/R1
        self.assertEqual(schedule.map_assessment_to_rating(4, "R0", "low", "none"), 3)
        self.assertEqual(schedule.map_assessment_to_rating(4, "R0", "idk", "none"), 3)
        self.assertEqual(schedule.map_assessment_to_rating(4, "R1", "high", "none"), 3)
        self.assertEqual(schedule.map_assessment_to_rating(3, "R1", "high", "careless"), 3)
        self.assertEqual(schedule.map_assessment_to_rating(3, "R0", None, "none"), 3)

    def test_invalid_inputs_rejected(self) -> None:
        import schedule

        for bad_q in (-1, 5, True, "3"):
            with self.assertRaises(ValueError):
                schedule.map_assessment_to_rating(bad_q, "R0", "high", "none")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            schedule.map_assessment_to_rating(3, "R6", "high", "none")
        with self.assertRaises(ValueError):
            schedule.map_assessment_to_rating(3, "R0", "certain", "none")
        with self.assertRaises(ValueError):
            schedule.map_assessment_to_rating(3, "R0", "high", "unknown")


class ExamCappingTests(unittest.TestCase):
    def test_past_and_same_day_exams_ignored_and_cap_triggers(self) -> None:
        import schedule

        rev_day = dt.date(2026, 12, 1)
        uncapped = dt.date(2026, 12, 20)
        # Past exam (2026-11-15) and same-day exam (2026-12-01) must be ignored; 2026-12-15 is earliest upcoming.
        # S = 10.0 over 14 days -> R_exam ~ 0.7798 < 0.92 -> caps to 2026-12-15 - 2 = 2026-12-13.
        res = schedule.apply_exam_cap(
            rev_day,
            uncapped,
            stability=10.0,
            exam_dates=["2026-11-15", "2026-12-01", "2026-12-15"],
            exam_relevance=0.80,
            required_modalities=["derivation"],
            tested_modalities={"derivation"},
        )
        self.assertTrue(res["capped"])
        self.assertEqual(res["due_day"], dt.date(2026, 12, 13))
        self.assertEqual(res["next_exam"], dt.date(2026, 12, 15))
        self.assertIn("r_exam_below_0.92", res["reason"])

        # Only past exams -> no cap
        no_future = schedule.apply_exam_cap(
            rev_day,
            uncapped,
            stability=10.0,
            exam_dates=["2026-11-15", "2026-12-01"],
            exam_relevance=0.95,
        )
        self.assertFalse(no_future["capped"])
        self.assertEqual(no_future["due_day"], uncapped)
        self.assertIsNone(no_future["next_exam"])
        self.assertIsNone(no_future["reason"])

    def test_relevance_threshold_modality_trigger_and_buffer_guard(self) -> None:
        import schedule

        rev_day = dt.date(2026, 12, 1)
        uncapped = dt.date(2026, 12, 20)

        # High stability (R_exam >= 0.92) + all required modalities tested -> NOT capped
        safe = schedule.apply_exam_cap(
            rev_day,
            uncapped,
            stability=200.0,
            exam_dates=["2026-12-15"],
            exam_relevance=0.95,
            required_modalities=["derivation"],
            tested_modalities={"derivation"},
        )
        self.assertFalse(safe["capped"])
        self.assertEqual(safe["due_day"], uncapped)
        self.assertGreaterEqual(safe["projected_exam_retrievability"], 0.92)

        # High stability (R_exam >= 0.92) BUT required modality untested + relevance >= 0.60 -> capped
        untested = schedule.apply_exam_cap(
            rev_day,
            uncapped,
            stability=200.0,
            exam_dates=["2026-12-15"],
            exam_relevance=0.60,
            required_modalities=["derivation", "transfer"],
            tested_modalities={"derivation"},
        )
        self.assertTrue(untested["capped"])
        self.assertEqual(untested["due_day"], dt.date(2026, 12, 13))
        self.assertIn("untested_required_modality", untested["reason"])

        # Low exam_relevance (< 0.60) -> NOT capped even with low R_exam and untested modality
        low_rel = schedule.apply_exam_cap(
            rev_day,
            uncapped,
            stability=5.0,
            exam_dates=["2026-12-15"],
            exam_relevance=0.59,
            required_modalities=["derivation", "transfer"],
            tested_modalities={"derivation"},
        )
        self.assertFalse(low_rel["capped"])
        self.assertEqual(low_rel["due_day"], uncapped)

        # Uncapped due day already <= cap -> NOT capped
        already_early = schedule.apply_exam_cap(
            rev_day,
            dt.date(2026, 12, 10),
            stability=10.0,
            exam_dates=["2026-12-15"],
            exam_relevance=0.90,
        )
        self.assertFalse(already_early["capped"])
        self.assertEqual(already_early["due_day"], dt.date(2026, 12, 10))

        # Inside final buffer (exam 1 day away): never schedule in the past (clamp >= rev_day + 1)
        imminent = schedule.apply_exam_cap(
            dt.date(2026, 12, 14),
            dt.date(2026, 12, 20),
            stability=0.212,
            exam_dates=["2026-12-15"],
            exam_relevance=0.95,
        )
        self.assertTrue(imminent["capped"])
        self.assertEqual(imminent["due_day"], dt.date(2026, 12, 15))

    def test_review_fsrs_populates_capped_and_uncapped_due_dates(self) -> None:
        import schedule

        # Easy on new card gives S=8.2956 -> raw interval 8 days (2026-12-09),
        # while exam on 2026-12-08 has R_exam < 0.92 -> capped to 2026-12-06.
        out = schedule.review_fsrs(
            schedule.empty_fsrs_state(),
            4,
            "2026-12-01T10:00:00+01:00",
            modality="recall",
            exam_dates=["2026-12-08"],
            exam_relevance=0.90,
            required_modalities=["recall"],
        )
        self.assertEqual(out["uncapped_due_date"], "2026-12-09T04:00:00+01:00")
        self.assertEqual(out["due_date"], "2026-12-06T04:00:00+01:00")
        self.assertIsNotNone(out["interval_capped_reason"])


class ModalityRotationTests(unittest.TestCase):
    def test_mastery_bands_lapsed_fallback_and_anti_repeat_rotation(self) -> None:
        import schedule

        req = ["recall", "explanation", "derivation", "problem_solving", "application", "transfer"]
        sup = ["recall", "explanation", "derivation", "problem_solving", "transfer"]

        # Band < 0.35 -> {recall, explanation}, never-tested alphabetical tie-break -> explanation
        m1 = schedule.select_modality(sup, req, mastery_score=0.20)
        self.assertEqual(m1, "explanation")

        # Next selection excludes last_modality ("explanation") -> "recall"
        m2 = schedule.select_modality(
            sup,
            req,
            mastery_score=0.20,
            last_modality="explanation",
            modality_last_tested={"explanation": "2026-11-23T10:00:00+01:00"},
        )
        self.assertEqual(m2, "recall")

        # Lapsed overrides high mastery back to {recall, explanation}
        m_lapsed = schedule.select_modality(
            sup,
            req,
            mastery_score=0.80,
            is_lapsed=True,
            last_modality="transfer",
            modality_last_tested={"transfer": "2026-11-23T10:00:00+01:00"},
        )
        self.assertIn(m_lapsed, {"recall", "explanation"})

        # Band 0.35..0.70 -> {derivation, problem_solving, application} (filtered by sup)
        m_mid = schedule.select_modality(sup, req, mastery_score=0.50)
        self.assertIn(m_mid, {"derivation", "problem_solving"})

        # Band >= 0.70 -> {transfer, problem_solving, derivation}, rotate 4 steps with zero back-to-back repeats
        tested = {}
        last = None
        seq = []
        for idx in range(4):
            chosen = schedule.select_modality(
                sup,
                req,
                mastery_score=0.80,
                last_modality=last,
                modality_last_tested=tested,
            )
            self.assertIn(chosen, {"transfer", "problem_solving", "derivation"})
            if last is not None:
                self.assertNotEqual(chosen, last)
            seq.append(chosen)
            tested[chosen] = f"2026-11-{20 + idx:02d}T10:00:00+01:00"
            last = chosen
        self.assertEqual(set(seq[:3]), {"derivation", "problem_solving", "transfer"})

        # Empty band fallback to M(c) when concept only supports "recall"
        self.assertEqual(schedule.select_modality(["recall"], req, mastery_score=0.85), "recall")

        # |M(c)| == 1 allows repeat
        self.assertEqual(
            schedule.select_modality(
                ["recall"],
                req,
                mastery_score=0.10,
                last_modality="recall",
                modality_last_tested={"recall": "2026-11-23T10:00:00+01:00"},
            ),
            "recall",
        )

    def test_misconception_override_and_utc_chronological_tie_break(self) -> None:
        import schedule

        req = ["recall", "explanation", "derivation", "problem_solving", "transfer"]
        # Misconception with explicit modality overrides high mastery band
        chosen = schedule.select_modality(
            req,
            req,
            mastery_score=0.85,
            active_misconceptions=[
                {"tag": "sign_error", "modality": "recall", "last_seen": "2026-11-23T12:00:00+01:00"}
            ],
            last_modality="transfer",
            modality_last_tested={"transfer": "2026-11-23T11:00:00+01:00"},
        )
        self.assertEqual(chosen, "recall")

        # Misconception without explicit modality prefers explanation/derivation
        chosen2 = schedule.select_modality(
            req,
            req,
            mastery_score=0.85,
            active_misconceptions=[
                {"tag": "hyp_missing", "last_seen": "2026-11-23T12:00:00+01:00"}
            ],
            last_modality="explanation",
            modality_last_tested={"explanation": "2026-11-23T12:00:00+01:00"},
        )
        self.assertEqual(chosen2, "derivation")

        # UTC normalization: 09:30+00:00 is earlier than 10:00+01:00 (09:00 UTC) -> wait: 10:00+01:00 is 09:00 UTC < 09:30 UTC!
        oldest = schedule.select_modality(
            ["derivation", "problem_solving", "transfer"],
            req,
            mastery_score=0.85,
            last_modality="transfer",
            modality_last_tested={
                "derivation": "2026-11-23T10:00:00+01:00",  # 09:00 UTC (older)
                "problem_solving": "2026-11-23T09:30:00+00:00",  # 09:30 UTC (newer)
                "transfer": "2026-11-23T12:00:00+01:00",
            },
        )
        self.assertEqual(oldest, "derivation")


class PriorityAndCliTests(unittest.TestCase):
    def _sample_kb_and_rules(self) -> tuple[dict, dict, dict]:
        rules = {
            "schema_version": 1,
            "course_slug": "numerical_methods",
            "exam_dates": [dt.date(2026, 11, 10), dt.date(2026, 12, 7)],  # 1 past, 14 days from 2026-11-23
            "modalities_required": ["recall", "explanation", "derivation", "problem_solving", "transfer"],
            "exam_relevance_overrides": {"c_cond": 1.0},
            "desired_retention": 0.90,
            "priority_weights": {},
        }
        kb_data = {
            "concepts": {
                "c_norms": {
                    "concept_id": "c_norms",
                    "title": "Matrix Norms",
                    "prerequisites": [],
                    "supported_modalities": ["recall", "explanation", "derivation"],
                    "exam_relevance": 0.70,
                    "difficulty_prior": 0.40,
                },
                "c_cond": {
                    "concept_id": "c_cond",
                    "title": "Condition Number",
                    "prerequisites": ["c_norms"],
                    "supported_modalities": ["recall", "explanation", "derivation", "transfer"],
                    "exam_relevance": 0.90,  # overridden to 1.0 by rules
                    "difficulty_prior": 0.65,
                },
                "c_extra": {
                    "concept_id": "c_extra",
                    "title": "QR Iteration",
                    "prerequisites": ["c_norms"],
                    "supported_modalities": ["recall", "explanation"],
                    "exam_relevance": 0.30,
                    "difficulty_prior": 0.50,
                },
            }
        }
        state = {
            "schema_version": 1,
            "course_slug": "numerical_methods",
            "concepts": {
                "c_norms": {
                    "mastery": {"mastery_score": 0.30, "tier": "emerging"},
                    "consistency": {"status": "ok", "score": 0.90, "oscillating": True},
                    "misconceptions": {"active": [], "resolved": []},
                    "fsrs": {
                        "state": "review",
                        "stability": 2.3065,
                        "difficulty": 5.5,
                        "reps": 2,
                        "lapses": 0,
                        "last_review": "2026-11-21T10:00:00+01:00",
                        "last_logical_day": "2026-11-21",
                        "due_date": "2026-11-23T04:00:00+01:00",
                        "uncapped_due_date": "2026-11-23T04:00:00+01:00",
                        "interval_capped_reason": None,
                        "last_modality": "recall",
                        "modality_last_tested": {"recall": "2026-11-21T10:00:00+01:00"},
                    },
                },
                "c_cond": {
                    "mastery": {"mastery_score": 0.80, "tier": "proficient"},
                    "consistency": {"status": "insufficient_history", "score": None, "oscillating": False},
                    "misconceptions": {
                        "active": [{"tag": "wrong_bound", "occurrences": 1, "clean_streak": 0, "last_seen": "2026-11-22T15:00:00+01:00"}],
                        "resolved": [],
                    },
                    "fsrs": {
                        "state": "review",
                        "stability": 10.0,
                        "difficulty": 2.0,
                        "reps": 3,
                        "lapses": 0,
                        "last_review": "2026-11-22T15:00:00+01:00",
                        "last_logical_day": "2026-11-22",
                        "due_date": "2026-11-26T04:00:00+01:00",
                        "uncapped_due_date": "2026-12-03T04:00:00+01:00",
                        "interval_capped_reason": "r_exam_below_0.92",
                        "last_modality": "derivation",
                        "modality_last_tested": {"derivation": "2026-11-22T15:00:00+01:00"},
                    },
                },
                # c_extra intentionally omitted from state["concepts"] to verify graceful unseen handling
            },
        }
        return kb_data, rules, state

    def test_six_factors_explanation_sum_and_custom_priority_weights(self) -> None:
        import schedule

        kb_data, rules, state = self._sample_kb_and_rules()
        now = "2026-11-23T18:00:00+01:00"

        exp_norms = schedule.explain_concept(kb_data, rules, state, "c_norms", now=now)
        f_norms = exp_norms["factors"]
        # Hand-verified expectations for c_norms:
        # last_day = 2026-11-21, today = 2026-11-23 (t_now=2), next_exam = 2026-12-07 (t_exam=16, days_to_exam=14)
        exp_r_exam = schedule.retrievability(16, 2.3065)
        self.assertAlmostEqual(f_norms["memory"]["u"], 1.0 - exp_r_exam, places=6)
        # exam: 0.70 * (0.5 + 0.5 * (1 - 14/21)) = 0.70 * (0.5 + 1/6) = 0.466666...
        self.assertAlmostEqual(f_norms["exam"]["u"], 0.70 * (0.5 + 0.5 / 3.0), places=6)
        # prereq: c_cond is proficient (0), c_extra is unseen (0.30) -> raw 0.30, max(1.0, 0.30) -> 0.30
        self.assertAlmostEqual(f_norms["prereq"]["u"], 0.30, places=6)
        # difficulty: (5.5 - 1.0) / 9.0 = 0.5
        self.assertAlmostEqual(f_norms["difficulty"]["u"], 0.50, places=6)
        # inconsistency: oscillating=True floors 1 - 0.9 = 0.1 up to 0.75
        self.assertAlmostEqual(f_norms["inconsistency"]["u"], 0.75, places=6)
        # weakness: 1 - 0.30 = 0.70 (no active misconceptions)
        self.assertAlmostEqual(f_norms["weakness"]["u"], 0.70, places=6)
        # Exact sum equality
        self.assertAlmostEqual(
            sum(entry["contribution"] for entry in f_norms.values()),
            exp_norms["priority"],
            delta=1e-12,
        )

        # c_cond: active misconception floors weakness to 0.85, insufficient_history -> 0.20
        exp_cond = schedule.explain_concept(kb_data, rules, state, "c_cond", now=now)
        f_cond = exp_cond["factors"]
        self.assertAlmostEqual(f_cond["weakness"]["u"], 0.85, places=6)
        self.assertAlmostEqual(f_cond["inconsistency"]["u"], 0.20, places=6)
        self.assertEqual(exp_cond["interval_capped_reason"], "r_exam_below_0.92")
        self.assertAlmostEqual(
            sum(entry["contribution"] for entry in f_cond.values()),
            exp_cond["priority"],
            delta=1e-12,
        )

        # c_extra (unseen): u_memory=0.35, u_difficulty=difficulty_prior=0.50, u_weakness=1.0
        exp_extra = schedule.explain_concept(kb_data, rules, state, "c_extra", now=now)
        self.assertAlmostEqual(exp_extra["factors"]["memory"]["u"], 0.35, places=6)
        self.assertAlmostEqual(exp_extra["factors"]["difficulty"]["u"], 0.50, places=6)
        self.assertAlmostEqual(exp_extra["factors"]["weakness"]["u"], 1.0, places=6)
        self.assertAlmostEqual(
            sum(entry["contribution"] for entry in exp_extra["factors"].values()),
            exp_extra["priority"],
            delta=1e-12,
        )

        # No upcoming exams -> u_exam = 0.5 * exam_relevance
        no_exam_rules = dict(rules, exam_dates=[dt.date(2026, 11, 10)])
        exp_no_exam = schedule.explain_concept(kb_data, no_exam_rules, state, "c_cond", now=now)
        self.assertAlmostEqual(exp_no_exam["factors"]["exam"]["u"], 0.50, places=6)
        self.assertIsNone(exp_no_exam["next_exam"])

        # Custom priority_weights in EXAMRULES can invert ranking
        rec_default = schedule.recommend_concepts(kb_data, rules, state, limit=3, now=now)
        self.assertEqual([item["concept_id"] for item in rec_default["recommendations"]], ["c_norms", "c_extra", "c_cond"])

        exam_heavy_rules = dict(
            rules,
            priority_weights={
                "w_memory": 0.01,
                "w_exam": 0.90,
                "w_prereq": 0.01,
                "w_difficulty": 0.01,
                "w_inconsistency": 0.01,
                "w_weakness": 0.06,
            },
        )
        rec_exam = schedule.recommend_concepts(kb_data, exam_heavy_rules, state, limit=3, now=now)
        self.assertEqual(rec_exam["recommendations"][0]["concept_id"], "c_cond")

    def test_cli_recommend_and_explain_against_course_dir(self) -> None:
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("numerical_methods", courses_root=courses_root)

            # Set an upcoming exam date in EXAMRULES.md
            examrules_path = course_dir / "EXAMRULES.md"
            examrules_text = examrules_path.read_text(encoding="utf-8").replace(
                "exam_dates: []",
                'exam_dates:\n  - "2027-01-15"',
            )
            examrules_path.write_text(examrules_text, encoding="utf-8")

            prov = [
                {
                    "source_id": "src_111111111111",
                    "rel_path": "sources/professor/lec1.pdf",
                    "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                    "authority": "professor",
                    "locator": {"type": "pdf_page", "page": 1, "section": "1.1", "visual_elements": []},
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
                            "summary": "Operator norms and submultiplicativity.",
                            "prerequisites": [],
                            "supported_modalities": ["recall", "explanation", "derivation"],
                            "exam_relevance": 0.80,
                            "difficulty_prior": 0.45,
                            "source_authority": "professor",
                            "provenance": prov,
                        },
                        {
                            "concept_id": "c_condition_number",
                            "title": "Condition Number",
                            "summary": "Sensitivity of Ax=b.",
                            "prerequisites": ["c_matrix_norms"],
                            "supported_modalities": ["recall", "explanation", "derivation", "transfer"],
                            "exam_relevance": 0.95,
                            "difficulty_prior": 0.65,
                            "source_authority": "professor",
                            "provenance": prov,
                        },
                    ]
                },
            )

            rec_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "schedule.py"),
                    "recommend",
                    "--course",
                    "numerical_methods",
                    "--limit",
                    "2",
                    "--now",
                    "2026-11-23T18:45:31+01:00",
                    "--root",
                    str(courses_root),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(rec_proc.returncode, 0, rec_proc.stderr)
            rec_json = json.loads(rec_proc.stdout)
            self.assertTrue(rec_json["ok"])
            self.assertEqual(len(rec_json["recommendations"]), 2)
            # c_matrix_norms gets prereq boost from unseen c_condition_number
            self.assertEqual(rec_json["recommendations"][0]["concept_id"], "c_matrix_norms")

            exp_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "schedule.py"),
                    "explain",
                    "--course",
                    "numerical_methods",
                    "--concept",
                    "c_condition_number",
                    "--now",
                    "2026-11-23T18:45:31+01:00",
                    "--root",
                    str(courses_root),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(exp_proc.returncode, 0, exp_proc.stderr)
            exp_json = json.loads(exp_proc.stdout)
            self.assertTrue(exp_json["ok"])
            self.assertAlmostEqual(
                sum(v["contribution"] for v in exp_json["factors"].values()),
                exp_json["priority"],
                delta=1e-12,
            )

            bad_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "schedule.py"),
                    "explain",
                    "--course",
                    "numerical_methods",
                    "--concept",
                    "c_missing",
                    "--root",
                    str(courses_root),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad_proc.returncode, 0)

            bad_limit = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "schedule.py"),
                    "recommend",
                    "--course",
                    "numerical_methods",
                    "--limit",
                    "0",
                    "--root",
                    str(courses_root),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad_limit.returncode, 0)


if __name__ == "__main__":
    unittest.main()

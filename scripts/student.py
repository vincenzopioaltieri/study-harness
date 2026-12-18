"""Student ledger, rubric commits, overrides, 6-dimension rebuild, and integrity audit."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import re
import sys
import uuid
import webbrowser
from pathlib import Path
from typing import Any, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb  # noqa: E402
import schedule  # noqa: E402

RUBRIC_ID_RE = re.compile(r"^rub_[0-9a-f]{12}$")
EVENT_ID_RE = re.compile(r"^evt_[0-9a-f]{12}$")

VALID_MODES = frozenset({"probe", "teach_predict", "teach_check", "practice", "review"})
GRADED_MODES = frozenset({"teach_check", "practice", "review"})
DIAGNOSTIC_MODES = frozenset({"probe", "teach_predict"})
OVERRIDE_ALLOWLIST = frozenset(
    {"quality", "hint_rung", "miss_class", "misconception_tags", "confidence", "fsrs_eligible"}
)
VALID_INITIATED_BY = frozenset({"student", "agent"})

RUNG_FACTORS = {
    "R0": 1.00,
    "R1": 0.90,
    "R2": 0.75,
    "R3": 0.55,
    "R4": 0.35,
    "R5": 0.10,
}
CONFIDENCE_MAP = {
    "idk": 0.05,
    "low": 0.30,
    "medium": 0.65,
    "high": 0.92,
}

MASTERY_HALF_LIFE_DAYS = 14.0
EVIDENCE_PRIOR_K = 2.0
CONSISTENCY_WINDOW = 5
MISCONCEPTION_PENALTY_BASE = 0.85

DEFAULT_DASHBOARD_TEMPLATE = kb.REPO_ROOT / "assets" / "dashboard.html"
DASHBOARD_DATA_PLACEHOLDER = "__TUTOR_STUDIO_DATA__"
_TRAILING_HASH_RE = re.compile(r"[\s_-]+[0-9a-f]{16,64}$", re.IGNORECASE)
_NATURAL_TOKEN_RE = re.compile(r"(\d+)")
_ACRONYMS = {"ai": "AI", "ml": "ML", "hw": "HW", "sw": "SW", "cpu": "CPU", "gpu": "GPU", "iot": "IoT", "isa": "ISA", "ram": "RAM", "fpga": "FPGA", "asic": "ASIC"}


def _to_utc(value: dt.datetime | str) -> dt.datetime:
    ts = schedule.parse_timestamp(value)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=dt.timezone.utc)
    return ts.astimezone(dt.timezone.utc)


def _round4(value: float) -> float:
    return round(float(value), 4)


def _require_non_empty_str(val: Any, field: str) -> str:
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return val.strip()


def _validate_str_list(val: Any, field: str, *, allow_empty: bool = True) -> list[str]:
    if not isinstance(val, list):
        raise ValueError(f"{field} must be a list of strings")
    if not allow_empty and not val:
        raise ValueError(f"{field} must be a non-empty list")
    cleaned: list[str] = []
    for item in val:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{field} entries must be non-empty strings")
        cleaned.append(item.strip())
    return cleaned


def _resolve_id(
    raw_id: Any,
    prefix: str,
    pattern: re.Pattern[str],
    existing_ids: set[str],
    field: str,
) -> str:
    if raw_id is None:
        while True:
            candidate = f"{prefix}_{uuid.uuid4().hex[:12]}"
            if candidate not in existing_ids:
                return candidate
    if not isinstance(raw_id, str) or not pattern.match(raw_id):
        raise ValueError(f"Invalid {field}: {raw_id!r}")
    if raw_id in existing_ids:
        raise ValueError(f"Duplicate {field}: {raw_id!r}")
    return raw_id


def commit_rubric(course_dir: Path, payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and append an immutable grading rubric before an FSRS-eligible check."""
    if not isinstance(payload, Mapping):
        raise ValueError("Rubric payload must be a JSON object")

    with kb.course_lock(course_dir, exclusive=True):
        kb_data = kb.load_kb(course_dir)
        rubrics_path = course_dir / "student" / "rubrics_committed.jsonl"
        existing = kb.read_jsonl(rubrics_path)
        existing_ids = {r["rubric_commit_id"] for r in existing}

        cid = payload.get("concept_id")
        if not isinstance(cid, str) or cid not in kb_data["concepts"]:
            raise ValueError(f"Unknown concept_id in rubric: {cid!r}")

        modality = payload.get("modality")
        if modality not in kb.VALID_MODALITIES:
            raise ValueError(f"Invalid rubric modality: {modality!r}")

        problem_id = payload.get("problem_id")
        if problem_id is not None and (not isinstance(problem_id, str) or problem_id not in kb_data["problems"]):
            raise ValueError(f"Unknown problem_id in rubric: {problem_id!r}")

        prompt_summary = _require_non_empty_str(payload.get("prompt_summary"), "prompt_summary")
        expected_criteria = _validate_str_list(payload.get("expected_criteria"), "expected_criteria", allow_empty=False)
        common_traps = _validate_str_list(payload.get("common_traps", []), "common_traps", allow_empty=True)

        ts_raw = payload.get("timestamp") or kb._now_iso()
        ts = schedule.parse_timestamp(ts_raw)
        rubric_id = _resolve_id(
            payload.get("rubric_commit_id"), "rub", RUBRIC_ID_RE, existing_ids, "rubric_commit_id"
        )

        record = {
            "schema_version": kb.SCHEMA_VERSION,
            "rubric_commit_id": rubric_id,
            "timestamp": ts.isoformat(),
            "concept_id": cid,
            "modality": modality,
            "problem_id": problem_id,
            "prompt_summary": prompt_summary,
            "expected_criteria": expected_criteria,
            "common_traps": common_traps,
        }
        kb.append_jsonl(rubrics_path, record)

    return {"ok": True, "rubric_commit_id": rubric_id, "record": record}


def validate_effective_assessment(
    record: Mapping[str, Any],
    kb_data: Mapping[str, Any],
    rubrics_by_id: Mapping[str, Mapping[str, Any]],
) -> None:
    """Enforce schema, rubric gating, referential integrity, and cross-field invariants."""
    if not isinstance(record, Mapping):
        raise ValueError("Assessment record must be an object")
    if record.get("schema_version") != kb.SCHEMA_VERSION:
        raise ValueError(f"Unsupported schema_version: {record.get('schema_version')!r}")
    if record.get("event_type") != "assessment":
        raise ValueError(f"Invalid event_type: {record.get('event_type')!r}")

    event_id = record.get("event_id")
    if not isinstance(event_id, str) or not EVENT_ID_RE.match(event_id):
        raise ValueError(f"Invalid event_id: {event_id!r}")

    ev_ts = _to_utc(record.get("timestamp"))  # type: ignore[arg-type]

    cid = record.get("concept_id")
    if not isinstance(cid, str) or cid not in kb_data["concepts"]:
        raise ValueError(f"Unknown concept_id: {cid!r}")

    prop_ids = _validate_str_list(record.get("prop_ids", []), "prop_ids", allow_empty=True)
    for pid in prop_ids:
        if pid not in kb_data["propositions"]:
            raise ValueError(f"Unknown prop_id: {pid!r}")

    problem_id = record.get("problem_id")
    if problem_id is not None and (not isinstance(problem_id, str) or problem_id not in kb_data["problems"]):
        raise ValueError(f"Unknown problem_id: {problem_id!r}")

    mode = record.get("mode")
    if mode not in VALID_MODES:
        raise ValueError(f"Invalid assessment mode: {mode!r}")

    modality = record.get("modality")
    if modality not in kb.VALID_MODALITIES:
        raise ValueError(f"Invalid modality: {modality!r}")

    fsrs_eligible = record.get("fsrs_eligible")
    if not isinstance(fsrs_eligible, bool):
        raise ValueError(f"fsrs_eligible must be bool, got {fsrs_eligible!r}")
    if mode in DIAGNOSTIC_MODES and fsrs_eligible:
        raise ValueError(f"Diagnostic mode {mode!r} cannot have fsrs_eligible=True")

    quality = record.get("quality")
    if isinstance(quality, bool) or not isinstance(quality, int) or not (0 <= quality <= 4):
        raise ValueError(f"Invalid quality {quality!r}: expected int in 0..4")

    hint_rung = record.get("hint_rung")
    if hint_rung not in schedule.VALID_HINT_RUNGS:
        raise ValueError(f"Invalid hint_rung: {hint_rung!r}")

    confidence = record.get("confidence")
    if confidence not in schedule.VALID_CONFIDENCE:
        raise ValueError(f"Invalid confidence: {confidence!r}")

    miss_class = record.get("miss_class")
    if miss_class not in schedule.VALID_MISS_CLASSES:
        raise ValueError(f"Invalid miss_class: {miss_class!r}")

    _validate_str_list(record.get("misconception_tags", []), "misconception_tags", allow_empty=True)

    sub_ref = record.get("submission_ref")
    if sub_ref is not None:
        _require_non_empty_str(sub_ref, "submission_ref")
    _require_non_empty_str(record.get("evidence_summary"), "evidence_summary")

    rubric_id = record.get("rubric_commit_id")
    if fsrs_eligible:
        if not isinstance(rubric_id, str) or not rubric_id:
            raise ValueError("fsrs_eligible=True requires a committed rubric_commit_id")
    if rubric_id is not None:
        if not isinstance(rubric_id, str) or rubric_id not in rubrics_by_id:
            raise ValueError(f"Unknown rubric_commit_id: {rubric_id!r}")
        rubric = rubrics_by_id[rubric_id]
        if rubric.get("concept_id") != cid:
            raise ValueError(
                f"Rubric {rubric_id} concept_id {rubric.get('concept_id')!r} != assessment {cid!r}"
            )
        if _to_utc(rubric["timestamp"]) > ev_ts:
            raise ValueError(f"Rubric {rubric_id} timestamp is after assessment timestamp")

    # Cross-field consistency invariants (Blueprint Section 6.6)
    if hint_rung == "R5" and quality >= 2:
        raise ValueError("hint_rung R5 forbids quality >= 2")
    if hint_rung in {"R2", "R3", "R4"} and quality == 4:
        raise ValueError(f"hint_rung {hint_rung} forbids quality == 4")
    if miss_class == "structural" and quality >= 3:
        raise ValueError("miss_class 'structural' forbids quality >= 3")
    if quality == 4 and (miss_class != "none" or hint_rung not in {"R0", "R1"}):
        raise ValueError("quality == 4 requires miss_class == 'none' and hint_rung in {'R0', 'R1'}")


def _format_receipt(event_id: str, cid: str, modality: str, quality: int, hint_rung: str, c_state: Mapping[str, Any]) -> str:
    mastery = c_state.get("mastery") or {}
    fsrs = c_state.get("fsrs") or {}
    due = fsrs.get("due_date") or "unscheduled"
    return (
        f"{event_id} | {cid} ({modality}) | q={quality} {hint_rung} | "
        f"mastery={mastery.get('mastery_score', 0.0):.4f} ({mastery.get('tier', 'unseen')}) | due={due}"
    )


def _normalize_assessment_payload(payload: Mapping[str, Any], existing_ids: set[str]) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise ValueError("Assessment payload must be a JSON object")
    mode = payload.get("mode")
    ts = schedule.parse_timestamp(payload.get("timestamp") or kb._now_iso())
    event_id = _resolve_id(payload.get("event_id"), "evt", EVENT_ID_RE, existing_ids, "event_id")

    fsrs_eligible = payload.get("fsrs_eligible")
    if fsrs_eligible is None:
        fsrs_eligible = mode in GRADED_MODES

    raw_props = payload.get("prop_ids")
    prop_ids = list(raw_props) if isinstance(raw_props, list) else ([] if raw_props is None else raw_props)
    raw_tags = payload.get("misconception_tags")
    misconception_tags = list(raw_tags) if isinstance(raw_tags, list) else ([] if raw_tags is None else raw_tags)

    return {
        "schema_version": kb.SCHEMA_VERSION,
        "event_type": "assessment",
        "event_id": event_id,
        "timestamp": ts.isoformat(),
        "concept_id": payload.get("concept_id"),
        "prop_ids": prop_ids,
        "problem_id": payload.get("problem_id"),
        "mode": mode,
        "modality": payload.get("modality"),
        "rubric_commit_id": payload.get("rubric_commit_id"),
        "quality": payload.get("quality"),
        "hint_rung": payload.get("hint_rung"),
        "confidence": payload.get("confidence"),
        "miss_class": payload.get("miss_class"),
        "misconception_tags": misconception_tags,
        "submission_ref": payload.get("submission_ref"),
        "evidence_summary": payload.get("evidence_summary"),
        "fsrs_eligible": fsrs_eligible,
    }


def log_assessment(
    course_dir: Path,
    payload: Mapping[str, Any],
    *,
    now: dt.datetime | str | None = None,
) -> dict[str, Any]:
    """Validate and append one primary assessment event, then rebuild student/state.json."""
    with kb.course_lock(course_dir, exclusive=True):
        kb_data = kb.load_kb(course_dir)
        rules = kb.load_exam_rules(course_dir)
        rubrics = kb.read_jsonl(course_dir / "student" / "rubrics_committed.jsonl")
        rubrics_by_id = {r["rubric_commit_id"]: r for r in rubrics}
        assessments_path = course_dir / "student" / "assessments.jsonl"
        events = kb.read_jsonl(assessments_path)
        existing_ids = {ev["event_id"] for ev in events}

        record = _normalize_assessment_payload(payload, existing_ids)
        validate_effective_assessment(record, kb_data, rubrics_by_id)

        now_ts = schedule.parse_timestamp(now) if now is not None else schedule.parse_timestamp(kb._now_iso())
        all_events = [*events, record]
        state = compute_student_state(kb_data, rules, all_events, now=now_ts)
        kb.append_jsonl(assessments_path, record)
        kb.atomic_write_json(course_dir / "student" / "state.json", state)

    c_state = state["concepts"][record["concept_id"]]
    receipt = _format_receipt(
        record["event_id"],
        record["concept_id"],
        record["modality"],
        record["quality"],
        record["hint_rung"],
        c_state,
    )
    return {
        "ok": True,
        "event_id": record["event_id"],
        "receipt": receipt,
        "record": record,
        "concept_state": c_state,
    }


def fold_assessments(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Replay assessments and chronological assessment_override patches into memory."""
    primary_order: list[str] = []
    by_id: dict[str, dict[str, Any]] = {}

    for ev in events:
        if not isinstance(ev, Mapping):
            raise ValueError("Assessment event must be an object")
        if ev.get("schema_version") != kb.SCHEMA_VERSION:
            raise ValueError(f"Unsupported schema_version in event: {ev.get('schema_version')!r}")
        etype = ev.get("event_type")
        if etype == "assessment":
            eid = ev.get("event_id")
            if not isinstance(eid, str) or not EVENT_ID_RE.match(eid):
                raise ValueError(f"Invalid primary event_id: {eid!r}")
            if eid in by_id:
                raise ValueError(f"Duplicate primary event_id: {eid!r}")
            copy = dict(ev)
            copy["prop_ids"] = list(ev.get("prop_ids") or [])
            copy["misconception_tags"] = list(ev.get("misconception_tags") or [])
            by_id[eid] = copy
            primary_order.append(eid)
        elif etype == "assessment_override":
            target_id = ev.get("target_event_id")
            if not isinstance(target_id, str) or target_id not in by_id:
                raise ValueError(
                    f"Override target_event_id must reference an existing primary assessment: {target_id!r}"
                )
            patched = ev.get("patched_fields")
            if not isinstance(patched, Mapping) or not patched:
                raise ValueError("patched_fields must be a non-empty object")
            disallowed = set(patched.keys()) - OVERRIDE_ALLOWLIST
            if disallowed:
                raise ValueError(f"Non-allowlisted override fields: {sorted(disallowed)}")
            target = by_id[target_id]
            for k, v in patched.items():
                target[k] = list(v) if k == "misconception_tags" and isinstance(v, list) else v
        else:
            raise ValueError(f"Unknown event_type: {etype!r}")

    return [by_id[eid] for eid in primary_order]


def log_override(
    course_dir: Path,
    payload: Mapping[str, Any],
    *,
    now: dt.datetime | str | None = None,
) -> dict[str, Any]:
    """Validate an append-only override against merged invariants, append, and rebuild state."""
    if not isinstance(payload, Mapping):
        raise ValueError("Override payload must be a JSON object")

    with kb.course_lock(course_dir, exclusive=True):
        kb_data = kb.load_kb(course_dir)
        rules = kb.load_exam_rules(course_dir)
        rubrics = kb.read_jsonl(course_dir / "student" / "rubrics_committed.jsonl")
        rubrics_by_id = {r["rubric_commit_id"]: r for r in rubrics}
        assessments_path = course_dir / "student" / "assessments.jsonl"
        events = kb.read_jsonl(assessments_path)
        existing_ids = {ev["event_id"] for ev in events}
        primary_ids = {ev["event_id"] for ev in events if ev.get("event_type") == "assessment"}

        target_id = payload.get("target_event_id")
        if not isinstance(target_id, str) or target_id not in primary_ids:
            raise ValueError(
                f"Override target_event_id must reference a primary assessment, got {target_id!r}"
            )

        initiated_by = payload.get("initiated_by", "student")
        if initiated_by not in VALID_INITIATED_BY:
            raise ValueError(f"Invalid initiated_by: {initiated_by!r}")
        reason = _require_non_empty_str(payload.get("reason"), "reason")

        patched = payload.get("patched_fields")
        if not isinstance(patched, Mapping) or not patched:
            raise ValueError("patched_fields must be a non-empty JSON object")
        disallowed = set(patched.keys()) - OVERRIDE_ALLOWLIST
        if disallowed:
            raise ValueError(f"Non-allowlisted patched_fields: {sorted(disallowed)}")

        ts = schedule.parse_timestamp(payload.get("timestamp") or kb._now_iso())
        event_id = _resolve_id(
            payload.get("event_id"), "evt", EVENT_ID_RE, existing_ids, "override event_id"
        )

        ov_record = {
            "schema_version": kb.SCHEMA_VERSION,
            "event_type": "assessment_override",
            "event_id": event_id,
            "timestamp": ts.isoformat(),
            "target_event_id": target_id,
            "initiated_by": initiated_by,
            "reason": reason,
            "patched_fields": dict(patched),
        }

        all_events = [*events, ov_record]
        folded = fold_assessments(all_events)
        merged = next(ev for ev in folded if ev["event_id"] == target_id)
        validate_effective_assessment(merged, kb_data, rubrics_by_id)

        now_ts = schedule.parse_timestamp(now) if now is not None else schedule.parse_timestamp(kb._now_iso())
        state = compute_student_state(kb_data, rules, all_events, now=now_ts)
        kb.append_jsonl(assessments_path, ov_record)
        kb.atomic_write_json(course_dir / "student" / "state.json", state)

    c_state = state["concepts"][merged["concept_id"]]
    receipt = _format_receipt(
        ov_record["event_id"],
        merged["concept_id"],
        merged["modality"],
        merged["quality"],
        merged["hint_rung"],
        c_state,
    )
    return {
        "ok": True,
        "event_id": ov_record["event_id"],
        "target_event_id": target_id,
        "receipt": receipt,
        "record": ov_record,
        "merged": merged,
        "concept_state": c_state,
    }


def _serialize_fsrs(fsrs_raw: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(fsrs_raw)
    out["stability"] = _round4(float(out.get("stability", 0.0)))
    out["difficulty"] = _round4(float(out.get("difficulty", 0.0)))
    out["modality_last_tested"] = dict(out.get("modality_last_tested") or {})
    return out


def _track_misconceptions(graded: Sequence[Mapping[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], bool]:
    """Track active/resolved misconception streaks and whether any active one is structural."""
    tracker: dict[str, dict[str, Any]] = {}
    for ev in graded:
        ev_day = schedule.logical_day(ev["timestamp"])
        ev_prob = ev.get("problem_id")
        ev_tags_ordered = list(dict.fromkeys(ev.get("misconception_tags") or []))
        ev_tags_set = set(ev_tags_ordered)

        for tag in ev_tags_ordered:
            if tag not in tracker:
                tracker[tag] = {
                    "tag": tag,
                    "status": "active",
                    "occurrences": 1,
                    "clean_streak": 0,
                    "last_seen": ev["timestamp"],
                    "structural": ev["miss_class"] == "structural",
                    "last_progress_day": ev_day,
                    "used_problem_ids": {ev_prob} if ev_prob else set(),
                }
            else:
                entry = tracker[tag]
                entry["status"] = "active"
                entry["occurrences"] += 1
                entry["clean_streak"] = 0
                entry["last_seen"] = ev["timestamp"]
                entry["structural"] = entry["structural"] or (ev["miss_class"] == "structural")
                entry["last_progress_day"] = ev_day
                entry["used_problem_ids"] = {ev_prob} if ev_prob else set()

        if ev["quality"] >= 3 and ev["hint_rung"] in {"R0", "R1"}:
            for tag, entry in tracker.items():
                if entry["status"] != "active" or tag in ev_tags_set:
                    continue
                distinct_day = ev_day != entry["last_progress_day"]
                distinct_problem = ev_prob is not None and ev_prob not in entry["used_problem_ids"]
                if distinct_day or distinct_problem:
                    entry["clean_streak"] += 1
                    entry["last_progress_day"] = ev_day
                    if ev_prob:
                        entry["used_problem_ids"].add(ev_prob)
                    if entry["clean_streak"] >= 2:
                        entry["status"] = "resolved"
                        entry["structural"] = False

    active = [e for e in tracker.values() if e["status"] == "active"]
    resolved = [e for e in tracker.values() if e["status"] == "resolved"]
    out = {
        "active": [
            {"tag": e["tag"], "occurrences": e["occurrences"], "clean_streak": e["clean_streak"], "last_seen": e["last_seen"]}
            for e in active
        ],
        "resolved": [
            {"tag": e["tag"], "occurrences": e["occurrences"], "clean_streak": e["clean_streak"], "last_seen": e["last_seen"]}
            for e in resolved
        ],
    }
    return out, any(e["structural"] for e in active)


def _compute_concept_pass1(
    cid: str,
    concept: Mapping[str, Any],
    c_events: Sequence[Mapping[str, Any]],
    rules: Mapping[str, Any],
    req_modalities: Sequence[str],
    now_utc: dt.datetime,
    today: dt.date,
) -> dict[str, Any]:
    """Compute FSRS replay and dimensions 1-5 for one concept."""
    ordered = sorted(c_events, key=lambda item: _to_utc(item["timestamp"]))
    graded = [ev for ev in ordered if ev["mode"] in GRADED_MODES]
    fsrs_events = [ev for ev in ordered if ev["fsrs_eligible"] is True]

    exam_rel = kb.effective_exam_relevance(
        dict(rules),
        cid,
        default=float(concept.get("exam_relevance", 0.5)),
    )
    sup_set = set(concept.get("supported_modalities") or ())
    m_req = [m for m in req_modalities if m in sup_set]

    fsrs_raw = schedule.empty_fsrs_state()
    for ev in fsrs_events:
        rating = schedule.map_assessment_to_rating(
            ev["quality"], ev["hint_rung"], ev["confidence"], ev["miss_class"]
        )
        fsrs_raw = schedule.review_fsrs(
            fsrs_raw,
            rating,
            ev["timestamp"],
            modality=ev["modality"],
            desired_retention=float(rules.get("desired_retention", 0.90)),
            exam_dates=rules.get("exam_dates") or (),
            exam_relevance=exam_rel,
            required_modalities=m_req,
        )

    e_scores: list[float] = []
    weights: list[float] = []
    mod_accum: dict[str, dict[str, Any]] = {}
    for ev in graded:
        e_i = (ev["quality"] / 4.0) * RUNG_FACTORS[ev["hint_rung"]]
        dt_days = max(0.0, (now_utc - _to_utc(ev["timestamp"])).total_seconds() / 86400.0)
        lam_i = math.exp(-(math.log(2.0) * dt_days) / MASTERY_HALF_LIFE_DAYS)
        e_scores.append(e_i)
        weights.append(lam_i)

        mod = ev["modality"]
        bucket = mod_accum.setdefault(mod, {"count": 0, "num": 0.0, "den": 0.0, "last": ev["timestamp"]})
        bucket["count"] += 1
        bucket["num"] += lam_i * e_i
        bucket["den"] += lam_i
        if _to_utc(ev["timestamp"]) >= _to_utc(bucket["last"]):
            bucket["last"] = ev["timestamp"]

    mod_scores = {
        mod: {
            "count": b["count"],
            "score": b["num"] / b["den"] if b["den"] > 0.0 else 0.0,
            "last_assessed_at": b["last"],
        }
        for mod, b in sorted(mod_accum.items())
    }

    if graded:
        total_w = sum(weights)
        raw_mastery = (sum(w * e for w, e in zip(weights, e_scores)) / total_w) if total_w > 0.0 else 0.0
        indep_days = len({schedule.logical_day(ev["timestamp"]) for ev in graded})
        evidence_factor = indep_days / (indep_days + EVIDENCE_PRIOR_K)
        mastery_score = raw_mastery * evidence_factor
        last_ev = graded[-1]
        answer_stats = {
            "total_graded": len(graded),
            "last_quality": last_ev["quality"],
            "last_hint_rung": last_ev["hint_rung"],
            "last_effective_score": _round4(e_scores[-1]),
            "mean_effective_score": _round4(sum(e_scores) / len(e_scores)),
        }
    else:
        raw_mastery = 0.0
        indep_days = 0
        evidence_factor = 0.0
        mastery_score = 0.0
        answer_stats = {
            "total_graded": 0,
            "last_quality": None,
            "last_hint_rung": None,
            "last_effective_score": None,
            "mean_effective_score": None,
        }

    conf_pairs = [
        (CONFIDENCE_MAP[ev["confidence"]], e_i)
        for ev, e_i in zip(graded, e_scores)
        if ev.get("confidence") is not None
    ]
    overconfident_misses = sum(1 for ev in graded if ev.get("confidence") == "high" and ev["quality"] <= 1)
    underconfident_hits = sum(
        1
        for ev in graded
        if ev.get("confidence") in {"idk", "low"} and ev["quality"] >= 3 and ev["hint_rung"] in {"R0", "R1"}
    )
    if conf_pairs:
        diffs = [p - e for p, e in conf_pairs]
        bias = sum(diffs) / len(diffs)
        mae = sum(abs(d) for d in diffs) / len(diffs)
        cal_label = "overconfident" if bias > 0.20 else ("underconfident" if bias < -0.20 else "calibrated")
        calibration = {
            "confidence_coverage_rate": _round4(len(conf_pairs) / len(graded)),
            "bias": _round4(bias),
            "mae": _round4(mae),
            "label": cal_label,
            "overconfident_misses": overconfident_misses,
            "underconfident_hits": underconfident_hits,
        }
    else:
        calibration = {
            "confidence_coverage_rate": 0.0,
            "bias": None,
            "mae": None,
            "label": "insufficient_history",
            "overconfident_misses": 0,
            "underconfident_hits": 0,
        }

    window = e_scores[-CONSISTENCY_WINDOW:]
    if len(window) < 2:
        consistency = {"status": "insufficient_history", "score": None, "volatility": None, "oscillating": False}
    else:
        volatility = sum(abs(window[j] - window[j - 1]) for j in range(1, len(window))) / (len(window) - 1)
        consistency = {
            "status": "ok",
            "score": _round4(1.0 - min(1.0, volatility / 0.50)),
            "volatility": _round4(volatility),
            "oscillating": any(x >= 0.70 for x in window) and any(x <= 0.40 for x in window),
        }

    misconceptions, has_structural = _track_misconceptions(graded)

    if not graded:
        tier = "unseen"
    elif mastery_score < 0.35:
        tier = "emerging"
    elif mastery_score < 0.60:
        tier = "developing"
    else:
        req_tested_65 = sum(1 for m in m_req if m in mod_scores and mod_scores[m]["score"] >= 0.65)
        if fsrs_raw["reps"] > 0 and fsrs_raw["last_logical_day"]:
            last_day = dt.date.fromisoformat(fsrs_raw["last_logical_day"])
            r_now = schedule.retrievability(max(0, (today - last_day).days), fsrs_raw["stability"])
        else:
            r_now = 0.0
        if (
            mastery_score >= 0.75
            and indep_days >= 3
            and req_tested_65 >= min(2, len(m_req))
            and not has_structural
            and r_now >= 0.85
        ):
            tier = "mastered"
        else:
            tier = "proficient"

    return {
        "concept": concept,
        "exam_rel": exam_rel,
        "m_req": m_req,
        "answer_quality_stats": answer_stats,
        "raw_mastery": raw_mastery,
        "indep_days": indep_days,
        "evidence_factor": evidence_factor,
        "mastery_score": mastery_score,
        "tier": tier,
        "mod_scores": mod_scores,
        "calibration": calibration,
        "consistency": consistency,
        "misconceptions": misconceptions,
        "fsrs_raw": fsrs_raw,
    }


def compute_student_state(
    kb_data: Mapping[str, Any],
    rules: Mapping[str, Any],
    events: Sequence[Mapping[str, Any]],
    *,
    now: dt.datetime | str | None = None,
) -> dict[str, Any]:
    """Deterministically compute unified 6-dimension student state and FSRS-6 snapshot."""
    now_ts = schedule.parse_timestamp(now) if now is not None else schedule.parse_timestamp(kb._now_iso())
    now_utc = _to_utc(now_ts)
    today = schedule.logical_day(now_ts)
    next_exam = kb.next_exam_date(dict(rules), today=today)
    req_modalities = list(rules.get("modalities_required") or sorted(kb.VALID_MODALITIES))
    concepts = kb_data.get("concepts") or {}

    folded = fold_assessments(events)
    by_concept: dict[str, list[dict[str, Any]]] = {cid: [] for cid in concepts}
    for ev in folded:
        cid = ev.get("concept_id")
        if cid in by_concept:
            by_concept[cid].append(ev)

    pass1: dict[str, dict[str, Any]] = {}
    mastery_raw_map: dict[str, float] = {}
    for cid in sorted(concepts):
        p1 = _compute_concept_pass1(cid, concepts[cid], by_concept[cid], rules, req_modalities, now_utc, today)
        pass1[cid] = p1
        mastery_raw_map[cid] = p1["mastery_score"]

    # Pass 2: Exam readiness (needs prereq mastery) + rounding + course summary
    concepts_out: dict[str, dict[str, Any]] = {}
    tier_counts = {"mastered": 0, "proficient": 0, "developing": 0, "emerging": 0, "unseen": 0}
    readiness_num = 0.0
    readiness_den = 0.0
    bottleneck_candidates: list[tuple[float, float, str]] = []

    for cid, p1 in pass1.items():
        tier = p1["tier"]
        tier_counts[tier] += 1
        m_req = p1["m_req"]
        mod_scores = p1["mod_scores"]
        fsrs_raw = p1["fsrs_raw"]
        exam_rel = p1["exam_rel"]

        mod_cov = sum(1 for m in m_req if m in mod_scores and mod_scores[m]["score"] >= 0.55) / max(1, len(m_req))
        if fsrs_raw["reps"] > 0 and fsrs_raw["stability"] > 0.0 and fsrs_raw["last_logical_day"]:
            last_day = dt.date.fromisoformat(fsrs_raw["last_logical_day"])
            target_day = next_exam if next_exam is not None else today
            r_exam = schedule.retrievability(max(0, (target_day - last_day).days), fsrs_raw["stability"])
        else:
            r_exam = 0.0

        prereqs = [p for p in (p1["concept"].get("prerequisites") or []) if p in concepts]
        prereq_readiness = (
            1.0
            if not prereqs
            else min(0.5 + 0.5 * mastery_raw_map[p] for p in prereqs)
        )
        penalty = MISCONCEPTION_PENALTY_BASE ** len(p1["misconceptions"]["active"])
        readiness_score = min(
            1.0,
            max(0.0, ((p1["mastery_score"] + mod_cov + r_exam) / 3.0) * prereq_readiness * penalty),
        )

        readiness_num += exam_rel * readiness_score
        readiness_den += exam_rel
        if exam_rel >= 0.60:
            bottleneck_candidates.append((readiness_score, -exam_rel, cid))

        by_mod_out = {
            mod: {
                "count": info["count"],
                "score": _round4(info["score"]),
                "last_assessed_at": info["last_assessed_at"],
            }
            for mod, info in mod_scores.items()
        }

        concepts_out[cid] = {
            "answer_quality_stats": p1["answer_quality_stats"],
            "mastery": {
                "raw_mastery": _round4(p1["raw_mastery"]),
                "independent_days": p1["indep_days"],
                "evidence_factor": _round4(p1["evidence_factor"]),
                "mastery_score": _round4(p1["mastery_score"]),
                "tier": tier,
                "by_modality": by_mod_out,
            },
            "calibration": p1["calibration"],
            "consistency": p1["consistency"],
            "misconceptions": p1["misconceptions"],
            "exam_readiness": {
                "score": _round4(readiness_score),
                "required_modality_coverage": _round4(mod_cov),
                "prereq_readiness": _round4(prereq_readiness),
                "projected_exam_retrievability": _round4(r_exam),
            },
            "fsrs": _serialize_fsrs(fsrs_raw),
        }

    bottleneck_candidates.sort()
    course_exam_readiness = _round4(readiness_num / readiness_den) if readiness_den > 0.0 else 0.0
    next_exam_summary = (
        {"date": next_exam.isoformat(), "days_remaining": (next_exam - today).days}
        if next_exam is not None
        else None
    )

    return {
        "schema_version": kb.SCHEMA_VERSION,
        "course_slug": rules["course_slug"],
        "rebuilt_at": now_ts.isoformat(),
        "event_count": len(events),
        "course_summary": {
            "total_concepts": len(concepts),
            "mastered": tier_counts["mastered"],
            "proficient": tier_counts["proficient"],
            "developing": tier_counts["developing"],
            "emerging": tier_counts["emerging"],
            "unseen": tier_counts["unseen"],
            "course_exam_readiness": course_exam_readiness,
            "next_exam": next_exam_summary,
            "top_bottlenecks": [cid for _, _, cid in bottleneck_candidates[:5]],
        },
        "concepts": concepts_out,
    }


def rebuild_state(course_dir: Path, *, now: dt.datetime | str | None = None) -> dict[str, Any]:
    """Deterministically rebuild and atomically persist student/state.json."""
    with kb.course_lock(course_dir, exclusive=True):
        kb_data = kb.load_kb(course_dir)
        rules = kb.load_exam_rules(course_dir)
        events = kb.read_jsonl(course_dir / "student" / "assessments.jsonl")
        state = compute_student_state(kb_data, rules, events, now=now)
        kb.atomic_write_json(course_dir / "student" / "state.json", state)
    return state


def status_summary(course_dir: Path) -> dict[str, Any]:
    """Return a concise course readiness, tier, and due-count summary."""
    with kb.course_lock(course_dir, exclusive=False):
        rules = kb.load_exam_rules(course_dir)
        state = kb.read_json(course_dir / "student" / "state.json")
    summary = state.get("course_summary") or {}
    concepts = state.get("concepts") or {}
    now_ts = dt.datetime.now().astimezone()
    due_now = 0
    for c_state in concepts.values():
        fsrs = c_state.get("fsrs") or {}
        if fsrs.get("due_date") and _to_utc(fsrs["due_date"]) <= _to_utc(now_ts):
            due_now += 1
    return {
        "ok": True,
        "course_slug": rules["course_slug"],
        "rebuilt_at": state.get("rebuilt_at"),
        "event_count": state.get("event_count", 0),
        "due_now": due_now,
        "course_summary": summary,
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_course(course_dir: Path) -> dict[str, Any]:
    """Audit syntax/schemas, ID regexes, references, DAG acyclicity, source hashes, PDF coverage, and rebuild idempotency."""
    errors: list[str] = []
    checks = {
        "syntax_and_schema": True,
        "id_regexes": True,
        "referential_integrity": True,
        "dag_acyclic": True,
        "source_hashes": True,
        "pdf_page_coverage": True,
        "rebuild_idempotency": True,
    }

    rules: dict[str, Any] | None = None
    manifest: dict[str, Any] | None = None
    kb_data: dict[str, Any] | None = None
    rubrics: list[dict[str, Any]] | None = None
    events: list[dict[str, Any]] | None = None
    on_disk_state: dict[str, Any] | None = None

    def _try_load(label: str, loader: Any) -> Any:
        try:
            return loader()
        except Exception as exc:
            checks["syntax_and_schema"] = False
            errors.append(f"syntax_and_schema ({label}): {exc}")
            return None

    with kb.course_lock(course_dir, exclusive=False):
        # 1. Independent file syntax & schema_version loads
        rules = _try_load("EXAMRULES.md", lambda: kb.load_exam_rules(course_dir))
        manifest = _try_load("kb/ingest_manifest.json", lambda: kb.read_json(course_dir / "kb" / "ingest_manifest.json"))
        kb_data = _try_load("kb/*.jsonl", lambda: kb.load_kb(course_dir))
        rubrics = _try_load("student/rubrics_committed.jsonl", lambda: kb.read_jsonl(course_dir / "student" / "rubrics_committed.jsonl"))
        events = _try_load("student/assessments.jsonl", lambda: kb.read_jsonl(course_dir / "student" / "assessments.jsonl"))
        on_disk_state = _try_load("student/state.json", lambda: kb.read_json(course_dir / "student" / "state.json"))

        if kb_data is None:
            checks["id_regexes"] = False
            checks["referential_integrity"] = False
            checks["dag_acyclic"] = False
        if rubrics is None or events is None:
            checks["id_regexes"] = False
            checks["referential_integrity"] = False
        if manifest is None:
            checks["source_hashes"] = False
            checks["pdf_page_coverage"] = False
        if kb_data is None or rules is None or events is None or on_disk_state is None:
            checks["rebuild_idempotency"] = False

        # 2. ID regexes & duplicate IDs
        if kb_data is not None:
            for cid in kb_data["concepts"]:
                if not kb.CONCEPT_ID_RE.match(cid):
                    checks["id_regexes"] = False
                    errors.append(f"id_regexes: invalid concept_id {cid!r}")
            for pid in kb_data["propositions"]:
                if not kb.PROP_ID_RE.match(pid):
                    checks["id_regexes"] = False
                    errors.append(f"id_regexes: invalid prop_id {pid!r}")
            for ch in kb_data["chains"]:
                chid = ch.get("chain_id", "")
                if not isinstance(chid, str) or not kb.CHAIN_ID_RE.match(chid):
                    checks["id_regexes"] = False
                    errors.append(f"id_regexes: invalid chain_id {chid!r}")
            for prid in kb_data["problems"]:
                if not kb.PROBLEM_ID_RE.match(prid):
                    checks["id_regexes"] = False
                    errors.append(f"id_regexes: invalid problem_id {prid!r}")

            # 4. Concept DAG acyclicity
            dag_edges = [(pre, cid) for cid, c in kb_data["concepts"].items() for pre in c.get("prerequisites") or []]
            dag_res = kb.validate_dag_edges(dag_edges)
            if not dag_res["ok"]:
                checks["dag_acyclic"] = False
                errors.append(f"dag_acyclic: cycle detected {dag_res['cycle']}")

        seen_rubric_ids: set[str] = set()
        if rubrics is not None:
            for rub in rubrics:
                rid = rub.get("rubric_commit_id", "")
                if not isinstance(rid, str) or not RUBRIC_ID_RE.match(rid):
                    checks["id_regexes"] = False
                    errors.append(f"id_regexes: invalid rubric_commit_id {rid!r}")
                elif rid in seen_rubric_ids:
                    checks["id_regexes"] = False
                    checks["referential_integrity"] = False
                    errors.append(f"id_regexes: duplicate rubric_commit_id {rid!r}")
                else:
                    seen_rubric_ids.add(rid)

        seen_event_ids: set[str] = set()
        if events is not None:
            for ev in events:
                eid = ev.get("event_id", "")
                if not isinstance(eid, str) or not EVENT_ID_RE.match(eid):
                    checks["id_regexes"] = False
                    errors.append(f"id_regexes: invalid event_id {eid!r}")
                elif eid in seen_event_ids:
                    checks["id_regexes"] = False
                    checks["referential_integrity"] = False
                    errors.append(f"id_regexes: duplicate event_id {eid!r}")
                else:
                    seen_event_ids.add(eid)

        # 3. Referential integrity across KB, rubrics, and folded assessments
        if kb_data is not None and rubrics is not None and events is not None:
            concepts = kb_data["concepts"]
            props = kb_data["propositions"]
            problems = kb_data["problems"]
            for cid, concept in concepts.items():
                for pre in concept.get("prerequisites") or []:
                    if pre not in concepts:
                        checks["referential_integrity"] = False
                        errors.append(f"referential_integrity: concept {cid} missing prerequisite {pre!r}")
            for pid, prop in props.items():
                for cid in prop.get("concept_ids") or []:
                    if cid not in concepts:
                        checks["referential_integrity"] = False
                        errors.append(f"referential_integrity: proposition {pid} references unknown {cid!r}")
            for ch in kb_data["chains"]:
                if ch.get("concept_id") not in concepts:
                    checks["referential_integrity"] = False
                    errors.append(f"referential_integrity: chain {ch.get('chain_id')} unknown concept {ch.get('concept_id')!r}")
                for pre in ch.get("premises") or []:
                    if pre not in props:
                        checks["referential_integrity"] = False
                        errors.append(f"referential_integrity: chain {ch.get('chain_id')} unknown premise {pre!r}")
                if ch.get("conclusion") not in props:
                    checks["referential_integrity"] = False
                    errors.append(f"referential_integrity: chain {ch.get('chain_id')} unknown conclusion {ch.get('conclusion')!r}")
            for prid, prob in problems.items():
                for cid in prob.get("concept_ids") or []:
                    if cid not in concepts:
                        checks["referential_integrity"] = False
                        errors.append(f"referential_integrity: problem {prid} references unknown {cid!r}")

            rubrics_by_id: dict[str, dict[str, Any]] = {}
            for rub in rubrics:
                rid = rub.get("rubric_commit_id")
                if isinstance(rid, str) and rid not in rubrics_by_id:
                    rubrics_by_id[rid] = rub
                if rub.get("concept_id") not in concepts:
                    checks["referential_integrity"] = False
                    errors.append(f"referential_integrity: rubric {rid} unknown concept {rub.get('concept_id')!r}")
                if rub.get("problem_id") is not None and rub.get("problem_id") not in problems:
                    checks["referential_integrity"] = False
                    errors.append(f"referential_integrity: rubric {rid} unknown problem {rub.get('problem_id')!r}")

            try:
                folded = fold_assessments(events)
                for ev in folded:
                    validate_effective_assessment(ev, kb_data, rubrics_by_id)
            except Exception as exc:
                checks["referential_integrity"] = False
                errors.append(f"referential_integrity: {exc}")

        if manifest is not None:
            course_root = course_dir.resolve()
            sources = manifest.get("sources") or {}
            issues = manifest.get("issues") or []
            issue_pages = {
                (iss.get("source_id"), int(iss["page"]))
                for iss in issues
                if iss.get("source_id") and isinstance(iss.get("page"), int)
            }

            # 5. Source SHA-256 verification + 6. 100% PDF page coverage on completed PDFs
            for sid, entry in sorted(sources.items()):
                expected_sha = entry.get("sha256")
                for rel in [entry.get("rel_path"), *(entry.get("duplicate_paths") or [])]:
                    if not isinstance(rel, str):
                        continue
                    target = (course_dir / rel).resolve()
                    if not target.is_relative_to(course_root):
                        checks["source_hashes"] = False
                        errors.append(f"source_hashes: path escapes course directory {rel!r}")
                        continue
                    if not target.exists():
                        checks["source_hashes"] = False
                        errors.append(f"source_hashes: missing source file {rel}")
                    elif _sha256_file(target) != expected_sha:
                        checks["source_hashes"] = False
                        errors.append(f"source_hashes: SHA-256 mismatch for {rel}")

                if entry.get("status") == "completed" and entry.get("file_type") == "pdf":
                    pages_map = entry.get("pages") or {}
                    for pno in range(1, int(entry.get("page_count") or 0) + 1):
                        pstatus = (pages_map.get(str(pno)) or {}).get("status")
                        if pstatus not in {"extracted", "skipped_blank"} and (sid, pno) not in issue_pages:
                            checks["pdf_page_coverage"] = False
                            errors.append(f"pdf_page_coverage: uncovered page {pno} in {entry.get('rel_path')}")

        # 7. Rebuild idempotency against on-disk state.json
        if (
            kb_data is not None
            and rules is not None
            and events is not None
            and on_disk_state is not None
            and checks["referential_integrity"]
        ):
            rebuilt_at = on_disk_state.get("rebuilt_at")
            if rebuilt_at is None:
                if kb_data["concepts"] or events:
                    checks["rebuild_idempotency"] = False
                    errors.append("rebuild_idempotency: state.json has rebuilt_at=null while concepts or events exist")
            else:
                try:
                    expected_state = compute_student_state(kb_data, rules, events, now=rebuilt_at)
                    if expected_state != on_disk_state:
                        checks["rebuild_idempotency"] = False
                        errors.append("rebuild_idempotency: on-disk state.json differs from deterministic rebuild")
                except Exception as exc:
                    checks["rebuild_idempotency"] = False
                    errors.append(f"rebuild_idempotency: {exc}")

    return {
        "ok": all(checks.values()),
        "course_slug": rules.get("course_slug") if rules else course_dir.name,
        "checks": checks,
        "errors": errors,
    }


def _safe_embed_json(data: Any) -> str:
    """Serialize JSON safely for embedding inside an HTML <script> block."""
    raw = json.dumps(data, ensure_ascii=False)
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _activity_summary(
    folded_events: Sequence[Mapping[str, Any]],
    today: dt.date,
    rollover_hour: int,
) -> dict[str, Any]:
    """Compute 14-day logical activity counts and current consecutive-day streak."""
    counts_by_day: dict[dt.date, int] = {}
    for ev in folded_events:
        ts = ev.get("timestamp")
        if not ts:
            continue
        day = schedule.logical_day(ts, rollover_hour=rollover_hour)
        counts_by_day[day] = counts_by_day.get(day, 0) + 1

    days_14 = []
    for offset in range(13, -1, -1):
        d = today - dt.timedelta(days=offset)
        days_14.append({"date": d.isoformat(), "count": counts_by_day.get(d, 0)})

    streak = 0
    cursor = today if counts_by_day.get(today, 0) > 0 else today - dt.timedelta(days=1)
    while counts_by_day.get(cursor, 0) > 0:
        streak += 1
        cursor -= dt.timedelta(days=1)

    return {
        "days_14": days_14,
        "streak_days": streak,
        "studied_today": counts_by_day.get(today, 0) > 0,
    }


def _natural_sort_key(text: str) -> list[tuple[int, int | str]]:
    """Type-safe natural sort key splitting numeric and alphabetic segments."""
    return [
        (0, int(tok)) if tok.isdigit() else (1, tok.lower())
        for tok in _NATURAL_TOKEN_RE.split(text)
        if tok
    ]


def _clean_source_module_title(rel_path: str) -> str:
    """Format a source file path into a clean human lecture/module title."""
    if not rel_path:
        return "Appunti del corso"
    stem = _TRAILING_HASH_RE.sub("", Path(rel_path).stem).strip()
    cleaned = re.sub(r"[_]+", " ", stem).strip()
    if not cleaned:
        return Path(rel_path).name
    num_match = re.match(r"^(\d{1,3})[\s.-]+(.+)$", cleaned)
    prefix = ""
    body = cleaned
    if num_match:
        prefix = f"{num_match.group(1)} · "
        body = num_match.group(2).strip()
    # Title-case only if the stem was all-lowercase snake_case
    if body == body.lower():
        words = [
            _ACRONYMS.get(w.lower(), w.capitalize())
            for w in body.split()
        ]
        body = " ".join(words)
    return f"{prefix}{body}"


def _build_chronology_map(
    kb_concepts: Mapping[str, Mapping[str, Any]],
    rollover_hour: int,
) -> dict[str, dict[str, Any]]:
    """Compute chronological module and topic order from KB provenance and timestamps."""
    raw_items: list[dict[str, Any]] = []
    module_meta: dict[str, dict[str, Any]] = {}

    for file_idx, (cid, c_kb) in enumerate(kb_concepts.items()):
        created_at = str(c_kb.get("created_at") or "")
        studied_date = ""
        if created_at:
            try:
                studied_date = schedule.logical_day(created_at, rollover_hour=rollover_hour).isoformat()
            except Exception:
                studied_date = created_at[:10]

        provs = c_kb.get("provenance") or []
        p0 = provs[0] if provs and isinstance(provs[0], Mapping) else {}
        rel_path = str(p0.get("rel_path") or "")
        loc = p0.get("locator") if isinstance(p0.get("locator"), Mapping) else {}
        page = loc.get("page") if isinstance(loc, Mapping) else None
        line_start = loc.get("line_start") if isinstance(loc, Mapping) else None
        if isinstance(page, int) and not isinstance(page, bool):
            loc_num = page
            locator_label = f"p. {page}"
        elif isinstance(line_start, int) and not isinstance(line_start, bool):
            loc_num = line_start
            locator_label = f"sez. {line_start}"
        else:
            loc_num = 10**9
            locator_label = ""

        section = ""
        if isinstance(loc, Mapping):
            section = str(loc.get("section") or loc.get("heading") or "").strip()

        mod_key = rel_path or "course_notes"
        m_info = module_meta.get(mod_key)
        if m_info is None:
            module_meta[mod_key] = {
                "module_key": mod_key,
                "module_title": _clean_source_module_title(rel_path),
                "studied_date": studied_date or "9999-12-31",
                "first_idx": file_idx,
            }
        else:
            if studied_date and studied_date < m_info["studied_date"]:
                m_info["studied_date"] = studied_date

        raw_items.append(
            {
                "cid": cid,
                "created_at": created_at,
                "studied_date": studied_date,
                "module_key": mod_key,
                "loc_num": loc_num,
                "locator_label": locator_label,
                "section": section,
                "file_idx": file_idx,
            }
        )

    ordered_modules = sorted(
        module_meta.values(),
        key=lambda m: (m["studied_date"], _natural_sort_key(m["module_key"]), m["first_idx"]),
    )
    mod_rank = {m["module_key"]: idx + 1 for idx, m in enumerate(ordered_modules)}

    raw_items.sort(
        key=lambda item: (mod_rank[item["module_key"]], item["loc_num"], item["file_idx"])
    )

    # Split oversized single-file decks (>10 concepts) into ~8-concept chronological parts (7±2 UX rule)
    by_mod: dict[str, list[dict[str, Any]]] = {}
    for item in raw_items:
        by_mod.setdefault(item["module_key"], []).append(item)

    expanded_blocks: list[tuple[str, str, str, list[dict[str, Any]]]] = []
    for m in ordered_modules:
        m_key = m["module_key"]
        m_items = by_mod.get(m_key, [])
        if not m_items:
            continue
        s_date = m["studied_date"] if m["studied_date"] != "9999-12-31" else ""
        base_title = m["module_title"]
        if len(m_items) <= 10:
            expanded_blocks.append((m_key, base_title, s_date, m_items))
        else:
            num_parts = math.ceil(len(m_items) / 8)
            chunk_size = math.ceil(len(m_items) / num_parts)
            for p_idx in range(num_parts):
                part_slice = m_items[p_idx * chunk_size : (p_idx + 1) * chunk_size]
                if not part_slice:
                    continue
                first_loc = part_slice[0]["locator_label"]
                last_loc = part_slice[-1]["locator_label"]
                range_suffix = ""
                if first_loc.startswith("p. ") and last_loc.startswith("p. "):
                    p_start, p_end = first_loc[3:], last_loc[3:]
                    range_suffix = f" (p. {p_start})" if p_start == p_end else f" (p. {p_start}–{p_end})"
                part_title = f"{base_title} · Parte {p_idx + 1}{range_suffix}"
                expanded_blocks.append((f"{m_key}#part{p_idx + 1}", part_title, s_date, part_slice))

    out: dict[str, dict[str, Any]] = {}
    global_idx = 0
    for block_order, (b_key, b_title, s_date, b_items) in enumerate(expanded_blocks, start=1):
        for item in b_items:
            global_idx += 1
            out[item["cid"]] = {
                "order": global_idx,
                "created_at": item["created_at"],
                "studied_date": s_date or item["studied_date"],
                "module_key": b_key,
                "module_title": b_title,
                "module_order": block_order,
                "locator_label": item["locator_label"],
                "section": item["section"],
            }
    return out


def build_dashboard_payload(
    course_dir: Path,
    *,
    now: dt.datetime | str | None = None,
) -> dict[str, Any]:
    """Deterministically build the read-only JSON payload for the interactive Course Hub."""
    rollover_hour = int(schedule.DEFAULTS["day_rollover_hour"])
    now_ts = schedule.parse_timestamp(now) if now is not None else schedule.parse_timestamp(kb._now_iso())
    today = schedule.logical_day(now_ts, rollover_hour=rollover_hour)

    with kb.course_lock(course_dir, exclusive=False):
        rules = kb.load_exam_rules(course_dir)
        kb_data = kb.load_kb(course_dir)
        events = kb.read_jsonl(course_dir / "student" / "assessments.jsonl")
        state_path = course_dir / "student" / "state.json"
        on_disk_state = kb.read_json(state_path) if state_path.exists() else None

    kb_concepts = kb_data.get("concepts") or {}
    if (
        on_disk_state is not None
        and now is None
        and set((on_disk_state.get("concepts") or {}).keys()) == set(kb_concepts.keys())
        and (on_disk_state.get("rebuilt_at") is not None or not kb_concepts)
    ):
        state = on_disk_state
    else:
        state = compute_student_state(kb_data, rules, events, now=now_ts)

    rec = schedule.recommend_concepts(
        kb_data,
        rules,
        state,
        limit=max(1, len(kb_concepts)),
        now=now_ts,
    )
    ranked_entries = rec["recommendations"]

    props_by_concept: dict[str, list[dict[str, Any]]] = {}
    for prop in (kb_data.get("propositions") or {}).values():
        entry = {
            "prop_id": prop.get("prop_id"),
            "kind": prop.get("kind"),
            "statement": prop.get("statement"),
            "source_authority": prop.get("source_authority"),
        }
        for cid in prop.get("concept_ids") or []:
            props_by_concept.setdefault(cid, []).append(entry)

    chains_by_concept: dict[str, list[dict[str, Any]]] = {}
    for ch in kb_data.get("chains") or []:
        cid = ch.get("concept_id")
        if cid:
            chains_by_concept.setdefault(cid, []).append(
                {
                    "chain_id": ch.get("chain_id"),
                    "kind": ch.get("kind"),
                    "premises": list(ch.get("premises") or []),
                    "conclusion": ch.get("conclusion"),
                    "justification": ch.get("justification"),
                }
            )

    problems_by_concept: dict[str, list[dict[str, Any]]] = {}
    for pr in (kb_data.get("problems") or {}).values():
        entry = {
            "problem_id": pr.get("problem_id"),
            "modality": pr.get("modality"),
            "exam_date_ref": pr.get("exam_date_ref"),
            "prompt_summary": pr.get("prompt_summary"),
            "solution_outline": pr.get("solution_outline"),
            "source_authority": pr.get("source_authority"),
        }
        for cid in pr.get("concept_ids") or []:
            problems_by_concept.setdefault(cid, []).append(entry)

    state_concepts = state.get("concepts") or {}
    calibration_summary = {
        "calibrated": 0,
        "overconfident": 0,
        "underconfident": 0,
        "insufficient_history": 0,
    }
    active_misconceptions_all: list[dict[str, Any]] = []
    due_now = 0
    concepts_payload: list[dict[str, Any]] = []
    req_modalities = list(rules.get("modalities_required") or sorted(kb.VALID_MODALITIES))
    desired_retention = float(rules.get("desired_retention", schedule.DEFAULTS["desired_retention"]))
    exam_dates = list(rules.get("exam_dates") or [])
    chronology_by_id = _build_chronology_map(kb_concepts, rollover_hour)

    for item in ranked_entries:
        cid = item["concept_id"]
        c_kb = kb_concepts[cid]
        c_state = state_concepts.get(cid) or {}
        cal = c_state.get("calibration") or {"label": "insufficient_history"}
        cal_label = cal.get("label", "insufficient_history")
        if cal_label in calibration_summary:
            calibration_summary[cal_label] += 1
        else:
            calibration_summary["insufficient_history"] += 1

        if item["due_status"] in {"overdue", "due"}:
            due_now += 1

        misc = c_state.get("misconceptions") or {"active": [], "resolved": []}
        for m in misc.get("active") or []:
            active_misconceptions_all.append(
                {
                    "concept_id": cid,
                    "title": c_kb.get("title", cid),
                    "tag": m.get("tag"),
                    "occurrences": m.get("occurrences", 1),
                    "clean_streak": m.get("clean_streak", 0),
                    "last_seen": m.get("last_seen"),
                }
            )

        sup_set = set(c_kb.get("supported_modalities") or ())
        m_req = [m for m in req_modalities if m in sup_set]
        fsrs_cur = c_state.get("fsrs") or schedule.empty_fsrs_state()
        next_intervals_days: dict[str, int] = {}
        for rating in (1, 2, 3, 4):
            sim = schedule.review_fsrs(
                fsrs_cur,
                rating,
                now_ts,
                modality=item["recommended_modality"],
                desired_retention=desired_retention,
                exam_dates=exam_dates,
                exam_relevance=item["exam_relevance"],
                required_modalities=m_req,
            )
            sim_due_day = schedule.logical_day(sim["due_date"], rollover_hour=rollover_hour)
            next_intervals_days[str(rating)] = max(1, (sim_due_day - today).days)

        concepts_payload.append(
            {
                "concept_id": cid,
                "title": c_kb.get("title", cid),
                "summary": c_kb.get("summary", ""),
                "aliases": list(c_kb.get("aliases") or []),
                "prerequisites": list(c_kb.get("prerequisites") or []),
                "supported_modalities": list(c_kb.get("supported_modalities") or []),
                "exam_relevance": item["exam_relevance"],
                "difficulty_prior": c_kb.get("difficulty_prior", 0.5),
                "source_authority": c_kb.get("source_authority", "professor"),
                "review_status": c_kb.get("review_status", "unverified"),
                "priority": _round4(item["priority"]),
                "due_status": item["due_status"],
                "due_date": item["due_date"],
                "uncapped_due_date": item["uncapped_due_date"],
                "interval_capped_reason": item["interval_capped_reason"],
                "recommended_modality": item["recommended_modality"],
                "next_intervals_days": next_intervals_days,
                "chronology": chronology_by_id.get(cid),
                "projected_exam_retrievability": (
                    _round4(item["projected_exam_retrievability"])
                    if item["projected_exam_retrievability"] is not None
                    else None
                ),
                "factors": {
                    k: {
                        "u": _round4(v["u"]),
                        "w": _round4(v["w"]),
                        "contribution": _round4(v["contribution"]),
                    }
                    for k, v in (item.get("factors") or {}).items()
                },
                "mastery": c_state.get("mastery") or {"tier": "unseen", "mastery_score": 0.0, "by_modality": {}},
                "calibration": cal,
                "consistency": c_state.get("consistency") or {"status": "insufficient_history"},
                "misconceptions": misc,
                "exam_readiness": c_state.get("exam_readiness") or {"score": 0.0},
                "answer_quality_stats": c_state.get("answer_quality_stats") or {"total_graded": 0},
                "fsrs": c_state.get("fsrs") or {"state": "new", "stability": 0.0, "difficulty": 0.0, "reps": 0},
                "propositions": props_by_concept.get(cid, []),
                "chains": chains_by_concept.get(cid, []),
                "problems": problems_by_concept.get(cid, []),
            }
        )

    folded = fold_assessments(events)
    activity = _activity_summary(folded, today, rollover_hour)

    return {
        "schema_version": kb.SCHEMA_VERSION,
        "course": {
            "slug": rules["course_slug"],
            "title": rules.get("course_title") or rules["course_slug"],
            "exam_language": rules.get("exam_language", "en"),
            "modalities_required": list(rules.get("modalities_required") or []),
            "rigor_level": rules.get("rigor_level", ""),
            "exam_dates": [
                d.isoformat() if isinstance(d, (dt.date, dt.datetime)) else str(d)
                for d in (rules.get("exam_dates") or [])
            ],
            "as_of": today.isoformat(),
            "rebuilt_at": state.get("rebuilt_at"),
            "event_count": len(events),
            "due_now": due_now,
            "next_exam": rec["next_exam"],
            "days_to_exam": rec["days_to_exam"],
            "summary": state.get("course_summary") or {},
        },
        "fsrs_config": {
            "w20": float(schedule.DEFAULTS["fsrs_params"][20]),
            "desired_retention": float(rules.get("desired_retention", schedule.DEFAULTS["desired_retention"])),
            "exam_retrievability_floor": float(schedule.DEFAULTS["exam_retrievability_floor"]),
            "final_buffer_days": int(schedule.DEFAULTS["final_buffer_days"]),
        },
        "activity": activity,
        "calibration_summary": calibration_summary,
        "active_misconceptions": active_misconceptions_all,
        "concepts": concepts_payload,
    }


def render_dashboard_html(
    course_dir: Path,
    *,
    now: dt.datetime | str | None = None,
    template_path: Path | None = None,
) -> tuple[str, dict[str, Any]]:
    """Render the self-contained interactive Course Hub HTML and return (html, payload)."""
    tpl_path = template_path or DEFAULT_DASHBOARD_TEMPLATE
    template = tpl_path.read_text(encoding="utf-8")
    if DASHBOARD_DATA_PLACEHOLDER not in template:
        raise ValueError(f"Dashboard template missing placeholder {DASHBOARD_DATA_PLACEHOLDER!r}")
    payload = build_dashboard_payload(course_dir, now=now)
    html = template.replace(DASHBOARD_DATA_PLACEHOLDER, _safe_embed_json(payload), 1)
    return html, payload


def generate_dashboard(
    course_dir: Path,
    *,
    out_path: Path | None = None,
    now: dt.datetime | str | None = None,
    template_path: Path | None = None,
) -> dict[str, Any]:
    """Generate the Course Hub HTML, atomically writing to out_path when provided."""
    html, payload = render_dashboard_html(course_dir, now=now, template_path=template_path)
    if out_path is not None:
        resolved_out = out_path.resolve()
        courses_parent = course_dir.resolve().parent
        if resolved_out.name.upper() == "EXAMRULES.MD":
            raise ValueError(f"Refusing to overwrite EXAMRULES.md with dashboard: {out_path}")
        if resolved_out.is_relative_to(courses_parent):
            rel_parts = resolved_out.relative_to(courses_parent).parts
            if len(rel_parts) >= 2 and rel_parts[1] in ("sources", "kb", "student"):
                raise ValueError(f"Refusing to write dashboard inside protected course directory: {out_path}")
        kb.atomic_write_text(out_path, html)
    return {
        "ok": True,
        "course_slug": payload["course"]["slug"],
        "output_path": str(out_path) if out_path is not None else None,
        "concepts": len(payload["concepts"]),
        "due_now": payload["course"]["due_now"],
        "html": html if out_path is None else None,
    }


def main(argv: list[str] | None = None) -> int:
    kb.configure_stdio_utf8()
    parser = argparse.ArgumentParser(description="Tutor Studio Student Ledger & Knowledge Model CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    rub_p = sub.add_parser("commit-rubric", help="Pre-commit an immutable grading rubric from JSON")
    rub_p.add_argument("--course", required=True, help="Course slug")
    rub_src = rub_p.add_mutually_exclusive_group(required=True)
    rub_src.add_argument("--stdin", action="store_true", help="Read JSON payload from stdin")
    rub_src.add_argument("--input", type=Path, default=None, help="Read UTF-8 JSON payload from file path")
    rub_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    ass_p = sub.add_parser("log-assessment", help="Validate and append an assessment event from JSON")
    ass_p.add_argument("--course", required=True, help="Course slug")
    ass_src = ass_p.add_mutually_exclusive_group(required=True)
    ass_src.add_argument("--stdin", action="store_true", help="Read JSON payload from stdin")
    ass_src.add_argument("--input", type=Path, default=None, help="Read UTF-8 JSON payload from file path")
    ass_p.add_argument("--now", default=None, help="Optional ISO-8601 rebuild timestamp")
    ass_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    ov_p = sub.add_parser("log-override", help="Validate and append an assessment_override from JSON")
    ov_p.add_argument("--course", required=True, help="Course slug")
    ov_src = ov_p.add_mutually_exclusive_group(required=True)
    ov_src.add_argument("--stdin", action="store_true", help="Read JSON payload from stdin")
    ov_src.add_argument("--input", type=Path, default=None, help="Read UTF-8 JSON payload from file path")
    ov_p.add_argument("--now", default=None, help="Optional ISO-8601 rebuild timestamp")
    ov_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    reb_p = sub.add_parser("rebuild", help="Deterministically rebuild student/state.json")
    reb_p.add_argument("--course", required=True, help="Course slug")
    reb_p.add_argument("--now", default=None, help="Optional ISO-8601 rebuild timestamp")
    reb_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    stat_p = sub.add_parser("status", help="Show concise mastery, readiness, and due-queue status")
    stat_p.add_argument("--course", required=True, help="Course slug")
    stat_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    ver_p = sub.add_parser("verify", help="Run full course integrity audit")
    ver_p.add_argument("--course", required=True, help="Course slug")
    ver_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    dash_p = sub.add_parser("dashboard", help="Render read-only interactive Course Hub HTML")
    dash_p.add_argument("--course", required=True, help="Course slug")
    dash_p.add_argument("--out", type=Path, default=None, help="Optional HTML output path (atomic write)")
    dash_p.add_argument(
        "--open",
        action="store_true",
        dest="open_browser",
        help="Open rendered HTML in default web browser (requires --out)",
    )
    dash_p.add_argument("--now", default=None, help="Optional ISO-8601 reference timestamp")
    dash_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    args = parser.parse_args(argv)
    try:
        course_dir = kb.resolve_course_dir(args.root, args.course)
        if args.command == "commit-rubric":
            payload = json.loads(kb.read_cli_text(use_stdin=args.stdin, input_path=args.input))
            print(json.dumps(commit_rubric(course_dir, payload), ensure_ascii=False))
            return 0
        if args.command == "log-assessment":
            payload = json.loads(kb.read_cli_text(use_stdin=args.stdin, input_path=args.input))
            print(json.dumps(log_assessment(course_dir, payload, now=args.now), ensure_ascii=False))
            return 0
        if args.command == "log-override":
            payload = json.loads(kb.read_cli_text(use_stdin=args.stdin, input_path=args.input))
            print(json.dumps(log_override(course_dir, payload, now=args.now), ensure_ascii=False))
            return 0
        if args.command == "rebuild":
            print(json.dumps(rebuild_state(course_dir, now=args.now), indent=2, ensure_ascii=False))
            return 0
        if args.command == "status":
            print(json.dumps(status_summary(course_dir), indent=2, ensure_ascii=False))
            return 0
        if args.command == "verify":
            report = verify_course(course_dir)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 0 if report["ok"] else 1
        if args.command == "dashboard":
            if args.open_browser and args.out is None:
                raise ValueError("--open requires --out <path>")
            res = generate_dashboard(course_dir, out_path=args.out, now=args.now)
            if args.out is not None:
                if args.open_browser:
                    try:
                        res["opened"] = bool(webbrowser.open(args.out.resolve().as_uri()))
                    except Exception:
                        res["opened"] = False
                res.pop("html", None)
                print(json.dumps(res, ensure_ascii=False))
            else:
                sys.stdout.write(res["html"])
            return 0
    except (ValueError, FileNotFoundError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

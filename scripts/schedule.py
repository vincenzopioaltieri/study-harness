"""Clean-room FSRS-6 scheduler, exam capping, priority ranking, and modality rotation."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path
from typing import Any, Collection, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb  # noqa: E402

S_MIN = 0.01
D_MIN = 1.0
D_MAX = 10.0

DEFAULTS: dict[str, Any] = {
    # 21 standard FSRS-6 parameters (w0..w20) from the open specification.
    "fsrs_params": (
        0.212,
        1.2931,
        2.3065,
        8.2956,
        6.4133,
        0.8334,
        3.0194,
        0.001,
        1.8722,
        0.1666,
        0.796,
        1.4835,
        0.0614,
        0.2629,
        1.6483,
        0.6014,
        1.8729,
        0.5425,
        0.0912,
        0.0658,
        0.1542,
    ),
    "s_min": S_MIN,
    "d_min": D_MIN,
    "d_max": D_MAX,
    "day_rollover_hour": 4,
    "desired_retention": 0.90,
    "exam_retrievability_floor": 0.92,
    "exam_relevance_cap_threshold": 0.60,
    "final_buffer_days": 2,
    "exam_horizon_days": 21.0,
    "unseen_memory_urgency": 0.35,
    "insufficient_inconsistency_default": 0.20,
    "oscillating_inconsistency_floor": 0.75,
    "active_misconception_weakness_floor": 0.85,
    "priority_weights": {
        "w_memory": 0.30,
        "w_exam": 0.22,
        "w_prereq": 0.15,
        "w_difficulty": 0.08,
        "w_inconsistency": 0.10,
        "w_weakness": 0.15,
    },
}

VALID_HINT_RUNGS = frozenset({"R0", "R1", "R2", "R3", "R4", "R5"})
VALID_CONFIDENCE = frozenset({"idk", "low", "medium", "high", None})
VALID_MISS_CLASSES = frozenset({"none", "cue", "discrimination", "execution", "careless", "structural"})


def map_assessment_to_rating(
    quality: int,
    hint_rung: str,
    confidence: str | None,
    miss_class: str,
) -> int:
    """Deterministically map an assessment outcome to an FSRS rating via top-to-bottom priority."""
    if isinstance(quality, bool) or not isinstance(quality, int) or not (0 <= quality <= 4):
        raise ValueError(f"Invalid quality {quality!r}: expected int in 0..4")
    if hint_rung not in VALID_HINT_RUNGS:
        raise ValueError(f"Invalid hint_rung {hint_rung!r}")
    if confidence not in VALID_CONFIDENCE:
        raise ValueError(f"Invalid confidence {confidence!r}")
    if miss_class not in VALID_MISS_CLASSES:
        raise ValueError(f"Invalid miss_class {miss_class!r}")

    if quality <= 1 or hint_rung in {"R4", "R5"} or miss_class == "structural":
        return 1
    elif quality == 2 or hint_rung in {"R2", "R3"}:
        return 2
    elif quality == 3 and confidence in {"idk", "low"}:
        return 2
    elif quality == 4 and hint_rung == "R0" and confidence in {"medium", "high", None}:
        return 4
    else:
        return 3


def _validate_rating(rating: int) -> int:
    if isinstance(rating, bool) or not isinstance(rating, int) or rating not in (1, 2, 3, 4):
        raise ValueError(f"Invalid FSRS rating {rating!r}: expected int in {{1, 2, 3, 4}}")
    return rating


def _clamp(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


def parse_timestamp(value: dt.datetime | str) -> dt.datetime:
    """Parse an ISO-8601 timestamp string or pass through a datetime object."""
    if isinstance(value, dt.datetime):
        return value
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Invalid timestamp: {value!r}")
    return dt.datetime.fromisoformat(value)


def logical_day(
    timestamp: dt.datetime | str,
    rollover_hour: int = DEFAULTS["day_rollover_hour"],
) -> dt.date:
    """Return the logical study date using the 04:00 day-rollover boundary."""
    ts = parse_timestamp(timestamp)
    return (ts - dt.timedelta(hours=rollover_hour)).date()


def _format_due_datetime(day: dt.date, tzinfo: dt.tzinfo | None, rollover_hour: int) -> str:
    return dt.datetime.combine(day, dt.time(hour=rollover_hour), tzinfo=tzinfo).isoformat()


def retrievability(
    elapsed_days: float,
    stability: float,
    params: Sequence[float] = DEFAULTS["fsrs_params"],
) -> float:
    """Power forgetting curve R(t, S) with elapsed time clamped to >= 0."""
    if stability <= 0.0:
        return 0.0
    t = max(0.0, float(elapsed_days))
    w20 = params[20]
    factor = 0.9 ** (-1.0 / w20) - 1.0
    return (1.0 + factor * (t / float(stability))) ** (-w20)


def next_interval_days(
    stability: float,
    desired_retention: float = DEFAULTS["desired_retention"],
    params: Sequence[float] = DEFAULTS["fsrs_params"],
) -> int:
    """Compute the rounded positive review interval I(r, S) in days."""
    if stability <= 0.0:
        raise ValueError(f"Stability must be > 0, got {stability!r}")
    if not (0.0 < desired_retention < 1.0):
        raise ValueError(f"desired_retention must be in (0, 1), got {desired_retention!r}")
    w20 = params[20]
    factor = 0.9 ** (-1.0 / w20) - 1.0
    raw = (float(stability) / factor) * (desired_retention ** (-1.0 / w20) - 1.0)
    return max(1, round(raw))


def init_stability(rating: int, params: Sequence[float] = DEFAULTS["fsrs_params"]) -> float:
    """Compute initial stability S_0(G) floored at S_MIN."""
    g = _validate_rating(rating)
    return max(S_MIN, float(params[g - 1]))


def init_difficulty(rating: int, params: Sequence[float] = DEFAULTS["fsrs_params"]) -> float:
    """Compute clamped initial difficulty D_0(G) in [1, 10]."""
    g = _validate_rating(rating)
    raw = params[4] - math.exp(params[5] * (g - 1)) + 1.0
    return _clamp(raw, D_MIN, D_MAX)


def next_difficulty(
    difficulty: float,
    rating: int,
    params: Sequence[float] = DEFAULTS["fsrs_params"],
) -> float:
    """Update difficulty with linear damping and mean reversion toward D_0(Easy)."""
    g = _validate_rating(rating)
    delta_d = -params[6] * (g - 3)
    d_prime = float(difficulty) + delta_d * (10.0 - float(difficulty)) / 9.0
    d0_easy = init_difficulty(4, params)
    raw = params[7] * d0_easy + (1.0 - params[7]) * d_prime
    return _clamp(raw, D_MIN, D_MAX)


def short_term_stability(
    stability: float,
    rating: int,
    params: Sequence[float] = DEFAULTS["fsrs_params"],
) -> float:
    """Compute same-day short-term stability S'_s(S, G), floored at >= S when G >= 3."""
    g = _validate_rating(rating)
    s = max(S_MIN, float(stability))
    inc = math.exp(params[17] * (g - 3 + params[18])) * (s ** (-params[19]))
    if g >= 3:
        inc = max(1.0, inc)
    return max(S_MIN, s * inc)


def next_recall_stability(
    difficulty: float,
    stability: float,
    r: float,
    rating: int,
    params: Sequence[float] = DEFAULTS["fsrs_params"],
) -> float:
    """Compute long-term post-recall stability S'_r(D, S, R, G) for G in {2, 3, 4}."""
    g = _validate_rating(rating)
    if g not in (2, 3, 4):
        raise ValueError(f"Recall stability requires rating in {{2, 3, 4}}, got {g}")
    s = max(S_MIN, float(stability))
    mult = params[15] if g == 2 else (params[16] if g == 4 else 1.0)
    s_next = s * (
        1.0
        + math.exp(params[8])
        * (11.0 - float(difficulty))
        * (s ** (-params[9]))
        * (math.exp(params[10] * (1.0 - r)) - 1.0)
        * mult
    )
    return max(S_MIN, s_next)


def next_forget_stability(
    difficulty: float,
    stability: float,
    r: float,
    params: Sequence[float] = DEFAULTS["fsrs_params"],
) -> float:
    """Compute post-lapse stability S'_f(D, S, R) bounded by [S_MIN, S]."""
    s = max(S_MIN, float(stability))
    s_fail = (
        params[11]
        * (float(difficulty) ** (-params[12]))
        * (((s + 1.0) ** params[13]) - 1.0)
        * math.exp(params[14] * (1.0 - r))
    )
    return max(S_MIN, min(s, s_fail))


def empty_fsrs_state() -> dict[str, Any]:
    """Return a clean initial FSRS state matching student/state.json schema."""
    return {
        "state": "new",
        "stability": 0.0,
        "difficulty": 0.0,
        "reps": 0,
        "lapses": 0,
        "last_review": None,
        "last_logical_day": None,
        "due_date": None,
        "uncapped_due_date": None,
        "interval_capped_reason": None,
        "last_modality": None,
        "modality_last_tested": {},
    }


def _parse_exam_date(value: dt.date | str) -> dt.date:
    if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
        return value
    if isinstance(value, str):
        return dt.date.fromisoformat(value)
    raise ValueError(f"Invalid exam date: {value!r}")


def _next_upcoming_exam(exam_dates: Sequence[dt.date | str], ref_day: dt.date) -> dt.date | None:
    parsed = sorted(_parse_exam_date(d) for d in exam_dates)
    for exam_day in parsed:
        if exam_day > ref_day:
            return exam_day
    return None


def apply_exam_cap(
    review_logical_day: dt.date,
    uncapped_due_day: dt.date,
    stability: float,
    exam_dates: Sequence[dt.date | str],
    *,
    exam_relevance: float,
    required_modalities: Sequence[str] = (),
    tested_modalities: Collection[str] = (),
    final_buffer_days: int = DEFAULTS["final_buffer_days"],
    exam_retrievability_floor: float = DEFAULTS["exam_retrievability_floor"],
    exam_relevance_threshold: float = DEFAULTS["exam_relevance_cap_threshold"],
    params: Sequence[float] = DEFAULTS["fsrs_params"],
) -> dict[str, Any]:
    """Cap due_day before exam_date - buffer when exam relevance and risk warrant it."""
    tested_set = set(tested_modalities)
    untested = sorted(m for m in required_modalities if m not in tested_set)
    next_exam = _next_upcoming_exam(exam_dates, review_logical_day)
    if next_exam is None:
        return {
            "due_day": uncapped_due_day,
            "capped": False,
            "reason": None,
            "next_exam": None,
            "projected_exam_retrievability": None,
            "untested_modalities": untested,
        }

    r_exam = retrievability((next_exam - review_logical_day).days, stability, params)
    d_cap = next_exam - dt.timedelta(days=final_buffer_days)
    effective_cap = max(review_logical_day + dt.timedelta(days=1), d_cap)

    triggers: list[str] = []
    if r_exam < exam_retrievability_floor:
        triggers.append(f"r_exam_below_{exam_retrievability_floor:.2f}")
    if untested:
        triggers.append("untested_required_modality")

    should_cap = (
        exam_relevance >= exam_relevance_threshold
        and uncapped_due_day > effective_cap
        and bool(triggers)
    )
    if should_cap:
        return {
            "due_day": effective_cap,
            "capped": True,
            "reason": "+".join(triggers),
            "next_exam": next_exam,
            "projected_exam_retrievability": r_exam,
            "untested_modalities": untested,
        }
    return {
        "due_day": uncapped_due_day,
        "capped": False,
        "reason": None,
        "next_exam": next_exam,
        "projected_exam_retrievability": r_exam,
        "untested_modalities": untested,
    }


def review_fsrs(
    fsrs_state: dict[str, Any] | None,
    rating: int,
    review_time: dt.datetime | str,
    *,
    modality: str | None = None,
    desired_retention: float = DEFAULTS["desired_retention"],
    exam_dates: Sequence[dt.date | str] = (),
    exam_relevance: float = 0.5,
    required_modalities: Sequence[str] = (),
    final_buffer_days: int = DEFAULTS["final_buffer_days"],
    params: Sequence[float] = DEFAULTS["fsrs_params"],
    rollover_hour: int = DEFAULTS["day_rollover_hour"],
) -> dict[str, Any]:
    """Apply one FSRS-6 review transition and compute the next scheduled due date."""
    g = _validate_rating(rating)
    prev = dict(empty_fsrs_state() if fsrs_state is None else fsrs_state)
    ts = parse_timestamp(review_time)
    rev_day = logical_day(ts, rollover_hour=rollover_hour)

    prev_reps = int(prev.get("reps", 0))
    prev_lapses = int(prev.get("lapses", 0))
    prev_s = float(prev.get("stability", 0.0))
    prev_d = float(prev.get("difficulty", 0.0))

    if prev.get("state") == "new" or prev_reps == 0 or prev_s <= 0.0:
        s_next = init_stability(g, params)
        d_next = init_difficulty(g, params)
        lapses = 1 if g == 1 else 0
        state_name = "relearning" if g == 1 else "review"
    else:
        prev_day_raw = prev.get("last_logical_day")
        if prev_day_raw:
            prev_day = dt.date.fromisoformat(prev_day_raw)
        elif prev.get("last_review"):
            prev_day = logical_day(prev["last_review"], rollover_hour=rollover_hour)
        else:
            prev_day = rev_day

        elapsed_days = max(0, (rev_day - prev_day).days)
        d_next = next_difficulty(prev_d, g, params)
        if elapsed_days < 1:
            s_next = short_term_stability(prev_s, g, params)
            lapses = prev_lapses + (1 if g == 1 else 0)
            state_name = "relearning" if g == 1 else prev.get("state", "review")
        else:
            r_now = retrievability(elapsed_days, prev_s, params)
            if g == 1:
                s_next = next_forget_stability(prev_d, prev_s, r_now, params)
                lapses = prev_lapses + 1
                state_name = "relearning"
            else:
                s_next = next_recall_stability(prev_d, prev_s, r_now, g, params)
                lapses = prev_lapses
                state_name = "review"

    modality_last_tested = dict(prev.get("modality_last_tested") or {})
    last_modality = prev.get("last_modality")
    if modality is not None:
        if modality not in kb.VALID_MODALITIES:
            raise ValueError(f"Invalid modality: {modality!r}")
        modality_last_tested[modality] = ts.isoformat()
        last_modality = modality

    interval_days = next_interval_days(s_next, desired_retention=desired_retention, params=params)
    uncapped_day = rev_day + dt.timedelta(days=interval_days)
    cap_info = apply_exam_cap(
        rev_day,
        uncapped_day,
        s_next,
        exam_dates,
        exam_relevance=exam_relevance,
        required_modalities=required_modalities,
        tested_modalities=modality_last_tested.keys(),
        final_buffer_days=final_buffer_days,
        params=params,
    )
    uncapped_iso = _format_due_datetime(uncapped_day, ts.tzinfo, rollover_hour)
    due_iso = _format_due_datetime(cap_info["due_day"], ts.tzinfo, rollover_hour)

    return {
        "state": state_name,
        "stability": s_next,
        "difficulty": d_next,
        "reps": prev_reps + 1,
        "lapses": lapses,
        "last_review": ts.isoformat(),
        "last_logical_day": rev_day.isoformat(),
        "due_date": due_iso,
        "uncapped_due_date": uncapped_iso,
        "interval_capped_reason": cap_info["reason"],
        "last_modality": last_modality,
        "modality_last_tested": modality_last_tested,
    }


def _to_utc_datetime(value: dt.datetime | str) -> dt.datetime:
    ts = parse_timestamp(value)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=dt.timezone.utc)
    return ts.astimezone(dt.timezone.utc)


def select_modality(
    supported_modalities: Sequence[str],
    required_modalities: Sequence[str],
    *,
    mastery_score: float = 0.0,
    is_lapsed: bool = False,
    active_misconceptions: Sequence[Mapping[str, Any]] = (),
    last_modality: str | None = None,
    modality_last_tested: Mapping[str, str] | None = None,
) -> str:
    """Select the next study modality using mastery bands, misconceptions, and anti-repeat rotation."""
    sup_set = set(supported_modalities)
    req_set = set(required_modalities)
    available = sorted(sup_set & req_set)
    if not available:
        available = sorted(sup_set) or sorted(req_set)
    if not available:
        raise ValueError("No modalities available to select from")

    if is_lapsed or mastery_score < 0.35:
        band = {"recall", "explanation"}
    elif mastery_score < 0.70:
        band = {"derivation", "problem_solving", "application"}
    else:
        band = {"transfer", "problem_solving", "derivation"}

    pool = [m for m in available if m in band] or list(available)

    if active_misconceptions:
        latest = max(
            active_misconceptions,
            key=lambda item: _to_utc_datetime(item["last_seen"]) if item.get("last_seen") else dt.datetime.min.replace(tzinfo=dt.timezone.utc),
        )
        preferred = latest.get("modality") or latest.get("last_modality")
        if preferred in available and (preferred != last_modality or len(available) == 1):
            pool = [str(preferred)]
        else:
            misc_pool = [m for m in available if m in {"explanation", "derivation"}]
            if misc_pool:
                pool = misc_pool

    if len(available) > 1 and last_modality in pool:
        filtered = [m for m in pool if m != last_modality]
        pool = filtered or [m for m in available if m != last_modality]

    tested_map = modality_last_tested or {}
    utc_min = dt.datetime.min.replace(tzinfo=dt.timezone.utc)

    def _sort_key(mod: str) -> tuple[int, dt.datetime, str]:
        raw_ts = tested_map.get(mod)
        if not raw_ts:
            return (0, utc_min, mod)
        return (1, _to_utc_datetime(raw_ts), mod)

    return min(pool, key=_sort_key)


FACTOR_WEIGHT_KEYS = (
    ("memory", "w_memory"),
    ("exam", "w_exam"),
    ("prereq", "w_prereq"),
    ("difficulty", "w_difficulty"),
    ("inconsistency", "w_inconsistency"),
    ("weakness", "w_weakness"),
)


def _resolve_now(now: dt.datetime | str | None, rollover_hour: int) -> tuple[dt.datetime, dt.date]:
    now_ts = parse_timestamp(now) if now is not None else dt.datetime.now().astimezone()
    return now_ts, logical_day(now_ts, rollover_hour=rollover_hour)


def _priority_weights(rules: Mapping[str, Any]) -> dict[str, float]:
    weights = dict(DEFAULTS["priority_weights"])
    custom = rules.get("priority_weights") or {}
    weights.update({k: float(v) for k, v in custom.items()})
    return weights


def _concept_state_or_default(state: Mapping[str, Any], concept_id: str) -> dict[str, Any]:
    raw = (state.get("concepts") or {}).get(concept_id)
    if raw:
        return dict(raw)
    return {
        "mastery": {"mastery_score": 0.0, "tier": "unseen"},
        "consistency": {"status": "insufficient_history", "score": None, "oscillating": False},
        "misconceptions": {"active": [], "resolved": []},
        "fsrs": empty_fsrs_state(),
    }


def _compute_prereq_scores(
    concepts: Mapping[str, Mapping[str, Any]],
    rules: Mapping[str, Any],
    state: Mapping[str, Any],
) -> dict[str, float]:
    dependents: dict[str, list[str]] = {cid: [] for cid in concepts}
    for cid, concept in concepts.items():
        for prereq in concept.get("prerequisites") or ():
            if prereq in dependents:
                dependents[prereq].append(cid)

    raw_scores: dict[str, float] = {}
    for cid in concepts:
        visited: set[str] = set()
        stack = list(dependents.get(cid, ()))
        total = 0.0
        while stack:
            dep = stack.pop()
            if dep in visited:
                continue
            visited.add(dep)
            dep_state = _concept_state_or_default(state, dep)
            tier = (dep_state.get("mastery") or {}).get("tier", "unseen")
            if tier not in {"proficient", "mastered"}:
                dep_rel = kb.effective_exam_relevance(
                    dict(rules),
                    dep,
                    default=float(concepts[dep].get("exam_relevance", 0.5)),
                )
                total += dep_rel
            stack.extend(dependents.get(dep, ()))
        raw_scores[cid] = total

    denom = max(1.0, max(raw_scores.values(), default=0.0))
    return {cid: val / denom for cid, val in raw_scores.items()}


def _due_status(fsrs: Mapping[str, Any], now_ts: dt.datetime, today: dt.date, rollover_hour: int) -> str:
    if int(fsrs.get("reps", 0)) <= 0 or not fsrs.get("due_date"):
        return "unseen"
    due_ts = parse_timestamp(fsrs["due_date"])
    due_day = logical_day(due_ts, rollover_hour=rollover_hour)
    if due_day < today:
        return "overdue"
    if due_day == today or _to_utc_datetime(due_ts) <= _to_utc_datetime(now_ts):
        return "due"
    return "upcoming"


def _score_all_concepts(
    kb_data: Mapping[str, Any],
    rules: Mapping[str, Any],
    state: Mapping[str, Any],
    *,
    now: dt.datetime | str | None = None,
    rollover_hour: int = DEFAULTS["day_rollover_hour"],
) -> list[dict[str, Any]]:
    concepts = kb_data.get("concepts") or {}
    now_ts, today = _resolve_now(now, rollover_hour)
    next_exam = _next_upcoming_exam(rules.get("exam_dates") or (), today)
    weights = _priority_weights(rules)
    prereq_scores = _compute_prereq_scores(concepts, rules, state)
    req_modalities = list(rules.get("modalities_required") or sorted(kb.VALID_MODALITIES))
    days_to_exam = (next_exam - today).days if next_exam is not None else None

    scored: list[dict[str, Any]] = []
    for cid, concept in concepts.items():
        c_state = _concept_state_or_default(state, cid)
        fsrs = c_state.get("fsrs") or empty_fsrs_state()
        mastery = c_state.get("mastery") or {}
        consistency = c_state.get("consistency") or {}
        active_misc = list((c_state.get("misconceptions") or {}).get("active") or ())

        reps = int(fsrs.get("reps", 0))
        stability = float(fsrs.get("stability", 0.0))
        difficulty = float(fsrs.get("difficulty", 0.0))
        mastery_score = float(mastery.get("mastery_score", 0.0))
        tier = str(mastery.get("tier", "unseen"))
        exam_rel = kb.effective_exam_relevance(
            dict(rules),
            cid,
            default=float(concept.get("exam_relevance", 0.5)),
        )

        if reps <= 0 or stability <= 0.0:
            u_memory = float(DEFAULTS["unseen_memory_urgency"])
            r_exam = 0.0 if next_exam is not None else None
        else:
            if fsrs.get("last_logical_day"):
                last_day = dt.date.fromisoformat(fsrs["last_logical_day"])
            elif fsrs.get("last_review"):
                last_day = logical_day(fsrs["last_review"], rollover_hour=rollover_hour)
            else:
                last_day = today
            r_now = retrievability(max(0, (today - last_day).days), stability)
            if next_exam is not None:
                r_exam = retrievability(max(0, (next_exam - last_day).days), stability)
                u_memory = 1.0 - min(r_now, r_exam)
            else:
                r_exam = None
                u_memory = 1.0 - r_now

        if days_to_exam is not None:
            proximity = _clamp(1.0 - days_to_exam / float(DEFAULTS["exam_horizon_days"]), 0.0, 1.0)
            u_exam = exam_rel * (0.5 + 0.5 * proximity)
        else:
            u_exam = 0.5 * exam_rel

        u_prereq = prereq_scores.get(cid, 0.0)
        if reps > 0 and difficulty >= D_MIN:
            u_difficulty = _clamp((difficulty - D_MIN) / (D_MAX - D_MIN), 0.0, 1.0)
        else:
            u_difficulty = _clamp(float(concept.get("difficulty_prior", 0.5)), 0.0, 1.0)

        if consistency.get("status") == "insufficient_history" or consistency.get("score") is None:
            u_inconsistency = float(DEFAULTS["insufficient_inconsistency_default"])
        else:
            u_inconsistency = _clamp(1.0 - float(consistency["score"]), 0.0, 1.0)
        if consistency.get("oscillating"):
            u_inconsistency = max(u_inconsistency, float(DEFAULTS["oscillating_inconsistency_floor"]))

        u_weakness = 1.0 - mastery_score
        if active_misc:
            u_weakness = max(u_weakness, float(DEFAULTS["active_misconception_weakness_floor"]))
        u_weakness = _clamp(u_weakness, 0.0, 1.0)

        u_values = {
            "memory": u_memory,
            "exam": u_exam,
            "prereq": u_prereq,
            "difficulty": u_difficulty,
            "inconsistency": u_inconsistency,
            "weakness": u_weakness,
        }
        factors = {}
        priority = 0.0
        for f_key, w_key in FACTOR_WEIGHT_KEYS:
            u_val = u_values[f_key]
            w_val = weights[w_key]
            contrib = w_val * u_val
            priority += contrib
            factors[f_key] = {"u": u_val, "w": w_val, "contribution": contrib}

        recommended_modality = select_modality(
            concept.get("supported_modalities") or req_modalities,
            req_modalities,
            mastery_score=mastery_score,
            is_lapsed=(fsrs.get("state") == "relearning"),
            active_misconceptions=active_misc,
            last_modality=fsrs.get("last_modality"),
            modality_last_tested=fsrs.get("modality_last_tested"),
        )

        scored.append(
            {
                "concept_id": cid,
                "title": concept.get("title", cid),
                "priority": priority,
                "exam_relevance": exam_rel,
                "mastery_tier": tier,
                "mastery_score": mastery_score,
                "due_status": _due_status(fsrs, now_ts, today, rollover_hour),
                "due_date": fsrs.get("due_date"),
                "uncapped_due_date": fsrs.get("uncapped_due_date"),
                "interval_capped_reason": fsrs.get("interval_capped_reason"),
                "recommended_modality": recommended_modality,
                "active_misconceptions": [m.get("tag") for m in active_misc if m.get("tag")],
                "next_exam": next_exam.isoformat() if next_exam is not None else None,
                "days_to_exam": days_to_exam,
                "projected_exam_retrievability": r_exam,
                "factors": factors,
            }
        )

    scored.sort(key=lambda item: (-item["priority"], -item["exam_relevance"], item["concept_id"]))
    return scored


def recommend_concepts(
    kb_data: Mapping[str, Any],
    rules: Mapping[str, Any],
    state: Mapping[str, Any],
    *,
    limit: int = 5,
    now: dt.datetime | str | None = None,
) -> dict[str, Any]:
    """Return top-N prioritized study recommendations with modality and cap reasons."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError(f"limit must be >= 1, got {limit!r}")
    scored = _score_all_concepts(kb_data, rules, state, now=now)
    _, today = _resolve_now(now, DEFAULTS["day_rollover_hour"])
    next_exam = _next_upcoming_exam(rules.get("exam_dates") or (), today)
    return {
        "ok": True,
        "course_slug": rules.get("course_slug"),
        "as_of": today.isoformat(),
        "next_exam": next_exam.isoformat() if next_exam is not None else None,
        "days_to_exam": (next_exam - today).days if next_exam is not None else None,
        "total_concepts": len(scored),
        "recommendations": scored[:limit],
    }


def explain_concept(
    kb_data: Mapping[str, Any],
    rules: Mapping[str, Any],
    state: Mapping[str, Any],
    concept_id: str,
    *,
    now: dt.datetime | str | None = None,
) -> dict[str, Any]:
    """Return full 6-factor priority breakdown and interval cap explanation for one concept."""
    concepts = kb_data.get("concepts") or {}
    if concept_id not in concepts:
        raise ValueError(f"Unknown concept_id: {concept_id!r}")
    scored = _score_all_concepts(kb_data, rules, state, now=now)
    for entry in scored:
        if entry["concept_id"] == concept_id:
            return {"ok": True, **entry}
    raise ValueError(f"Unknown concept_id: {concept_id!r}")


def _load_course_inputs(course_dir: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    with kb.course_lock(course_dir, exclusive=False):
        rules = kb.load_exam_rules(course_dir)
        kb_data = kb.load_kb(course_dir)
        state_path = course_dir / "student" / "state.json"
        if state_path.exists():
            state = kb.read_json(state_path)
        else:
            state = {"schema_version": kb.SCHEMA_VERSION, "course_slug": rules["course_slug"], "concepts": {}}
    return kb_data, rules, state


def main(argv: list[str] | None = None) -> int:
    kb.configure_stdio_utf8()
    parser = argparse.ArgumentParser(description="Tutor Studio FSRS-6 & Priority Scheduler CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    rec_p = sub.add_parser("recommend", help="Rank study concepts by 6-factor composite priority")
    rec_p.add_argument("--course", required=True, help="Course slug")
    rec_p.add_argument("--limit", type=int, default=5, help="Maximum recommendations to return")
    rec_p.add_argument("--now", default=None, help="Optional ISO-8601 reference timestamp")
    rec_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    exp_p = sub.add_parser("explain", help="Explain 6-factor priority breakdown for one concept")
    exp_p.add_argument("--course", required=True, help="Course slug")
    exp_p.add_argument("--concept", required=True, help="Concept ID to explain")
    exp_p.add_argument("--now", default=None, help="Optional ISO-8601 reference timestamp")
    exp_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    args = parser.parse_args(argv)
    try:
        course_dir = kb.resolve_course_dir(args.root, args.course)
        kb_data, rules, state = _load_course_inputs(course_dir)
        if args.command == "recommend":
            res = recommend_concepts(kb_data, rules, state, limit=args.limit, now=args.now)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0
        if args.command == "explain":
            res = explain_concept(kb_data, rules, state, args.concept, now=args.now)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0
    except (ValueError, FileNotFoundError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""FastAPI local backend wrapping Tutor Studio's deterministic scripts/ engine."""

from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import kb  # noqa: E402
import student  # noqa: E402

ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "testserver"})


class CreateCourseRequest(BaseModel):
    slug: str
    course_title: str | None = None
    exam_language: str = "en"
    material_languages: list[str] | None = None
    exam_dates: list[str] = Field(default_factory=list)
    rigor_level: str = "proof_and_computation"
    desired_retention: float = 0.90


class SelfAssessRequest(BaseModel):
    concept_id: str
    modality: str | None = None
    problem_id: str | None = None
    mode: str = "review"
    quality: int
    hint_rung: str = "R0"
    confidence: str | None = None
    miss_class: str | None = None
    misconception_tags: list[str] = Field(default_factory=list)
    evidence_summary: str | None = None


class OverrideRequest(BaseModel):
    target_event_id: str
    reason: str
    patched_fields: dict[str, Any]
    initiated_by: str = "student"


class ExamRulesUpdateRequest(BaseModel):
    course_title: str
    exam_language: str = "en"
    material_languages: list[str] = Field(default_factory=lambda: ["en"])
    exam_dates: list[str] = Field(default_factory=list)
    modalities_required: list[str] = Field(
        default_factory=lambda: [
            "recall",
            "explanation",
            "derivation",
            "problem_solving",
            "application",
            "transfer",
        ]
    )
    rigor_level: str = "proof_and_computation"
    allowed_aids: list[str] = Field(default_factory=list)
    forbidden_shortcuts: list[str] = Field(default_factory=list)
    exam_relevance_overrides: dict[str, float] = Field(default_factory=dict)
    desired_retention: float = 0.90
    priority_weights: dict[str, float] = Field(default_factory=dict)
    body: str = ""


def _serialize_exam_rules(rules: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": rules["schema_version"],
        "course_slug": rules["course_slug"],
        "course_title": rules["course_title"],
        "exam_language": rules["exam_language"],
        "material_languages": list(rules.get("material_languages") or []),
        "exam_dates": [
            d.isoformat() if isinstance(d, (dt.date, dt.datetime)) else str(d)
            for d in (rules.get("exam_dates") or [])
        ],
        "modalities_required": list(rules.get("modalities_required") or []),
        "rigor_level": rules["rigor_level"],
        "allowed_aids": list(rules.get("allowed_aids") or []),
        "forbidden_shortcuts": list(rules.get("forbidden_shortcuts") or []),
        "exam_relevance_overrides": dict(rules.get("exam_relevance_overrides") or {}),
        "desired_retention": float(rules.get("desired_retention", 0.90)),
        "priority_weights": dict(rules.get("priority_weights") or {}),
        "body": rules.get("body", ""),
    }


def _render_and_validate_exam_rules(slug: str, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    frontmatter: dict[str, Any] = {
        "schema_version": kb.SCHEMA_VERSION,
        "course_slug": slug,
        "course_title": payload.get("course_title", ""),
        "exam_language": payload.get("exam_language", "en"),
        "material_languages": list(
            payload.get("material_languages") or [payload.get("exam_language", "en")]
        ),
        "exam_dates": [str(d) for d in (payload.get("exam_dates") or [])],
        "modalities_required": list(payload.get("modalities_required") or []),
        "rigor_level": payload.get("rigor_level", "proof_and_computation"),
        "allowed_aids": list(payload.get("allowed_aids") or []),
        "forbidden_shortcuts": list(payload.get("forbidden_shortcuts") or []),
        "exam_relevance_overrides": dict(payload.get("exam_relevance_overrides") or {}),
        "desired_retention": payload.get("desired_retention", 0.90),
    }
    if payload.get("priority_weights"):
        frontmatter["priority_weights"] = dict(payload["priority_weights"])

    yaml_text = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).strip()
    body = (payload.get("body") or "").strip()
    rendered = f"---\n{yaml_text}\n---\n"
    if body:
        rendered += f"\n{body}\n"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        (tmp_dir / "EXAMRULES.md").write_text(rendered, encoding="utf-8")
        try:
            parsed_rules = kb.load_exam_rules(tmp_dir)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return rendered, parsed_rules


def _persist_exam_rules_and_rebuild(
    course_dir: Path,
    rendered_md: str,
    parsed_rules: dict[str, Any],
) -> dict[str, Any]:
    with kb.course_lock(course_dir, exclusive=True):
        kb_data = kb.load_kb(course_dir)
        events = kb.read_jsonl(course_dir / "student" / "assessments.jsonl")
        state = student.compute_student_state(kb_data, parsed_rules, events, now=kb._now_iso())
        kb.atomic_write_text(course_dir / "EXAMRULES.md", rendered_md)
        kb.atomic_write_json(course_dir / "student" / "state.json", state)
    return parsed_rules


def _resolve_existing_course(courses_root: Path, slug: str) -> Path:
    try:
        course_dir = kb.resolve_course_dir(courses_root, slug)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not (course_dir / "EXAMRULES.md").is_file():
        raise HTTPException(status_code=404, detail=f"Course not found: {slug}")
    return course_dir


def _build_full_dashboard(course_dir: Path) -> dict[str, Any]:
    now_iso = kb._now_iso()
    payload = student.build_dashboard_payload(course_dir, now=now_iso)
    with kb.course_lock(course_dir, exclusive=False):
        events = kb.read_jsonl(course_dir / "student" / "assessments.jsonl")
    concepts_by_id = {c["concept_id"]: c["title"] for c in payload.get("concepts") or []}
    folded = student.fold_assessments(events)
    recent = [
        {
            "event_id": ev["event_id"],
            "timestamp": ev["timestamp"],
            "concept_id": ev["concept_id"],
            "concept_title": concepts_by_id.get(ev["concept_id"], ev["concept_id"]),
            "mode": ev["mode"],
            "modality": ev["modality"],
            "quality": ev["quality"],
            "hint_rung": ev["hint_rung"],
            "confidence": ev.get("confidence"),
            "miss_class": ev["miss_class"],
            "misconception_tags": list(ev.get("misconception_tags") or []),
            "fsrs_eligible": ev["fsrs_eligible"],
            "evidence_summary": ev.get("evidence_summary", ""),
        }
        for ev in reversed(folded[-15:])
    ]
    return {**payload, "recent_assessments": recent}


def create_app(courses_root: Path | None = None, dist_dir: Path | None = None) -> FastAPI:
    env_courses = os.environ.get("TUTOR_STUDIO_COURSES_ROOT")
    resolved_courses_root = (
        courses_root
        if courses_root is not None
        else (Path(env_courses) if env_courses else kb.DEFAULT_COURSES_ROOT)
    )
    resolved_dist_dir = dist_dir if dist_dir is not None else (REPO_ROOT / "web" / "frontend" / "dist")

    api = FastAPI(title="Tutor Studio Local Web API", version="0.2.0")
    api.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost", "::1", "testserver"],
    )

    @api.middleware("http")
    async def verify_local_origin(request: Request, call_next: Any) -> Any:
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin:
                parsed = urlparse(origin)
                if (parsed.hostname or "").lower() not in ALLOWED_LOCAL_HOSTS:
                    return JSONResponse(
                        status_code=status.HTTP_403_FORBIDDEN,
                        content={"detail": "Cross-origin mutating requests are forbidden"},
                    )
        return await call_next(request)

    @api.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "schema_version": kb.SCHEMA_VERSION}

    @api.get("/api/courses")
    def list_courses() -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        if resolved_courses_root.is_dir():
            now_iso = kb._now_iso()
            for entry in sorted(resolved_courses_root.iterdir(), key=lambda p: p.name):
                if not entry.is_dir() or entry.name.startswith("_") or entry.name.startswith("."):
                    continue
                if not kb.COURSE_SLUG_RE.match(entry.name):
                    continue
                if not (entry / "EXAMRULES.md").is_file():
                    continue
                try:
                    dash = student.build_dashboard_payload(entry, now=now_iso)
                    items.append(dash["course"])
                except Exception:
                    continue
        return {"ok": True, "courses": items}

    @api.post("/api/courses", status_code=status.HTTP_201_CREATED)
    def create_course(req: CreateCourseRequest) -> dict[str, Any]:
        try:
            target_dir = kb.resolve_course_dir(resolved_courses_root, req.slug)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if target_dir.exists():
            raise HTTPException(status_code=409, detail=f"Course already exists: {req.slug}")

        tpl = resolved_courses_root / "_template" / "EXAMRULES.md"
        if not tpl.is_file():
            tpl = kb.DEFAULT_TEMPLATE_EXAMRULES

        tpl_md = tpl.read_text(encoding="utf-8").replace("__COURSE_SLUG__", req.slug)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            (tmp_dir / "EXAMRULES.md").write_text(tpl_md, encoding="utf-8")
            base_rules = _serialize_exam_rules(kb.load_exam_rules(tmp_dir))

        title = (req.course_title or "").strip() or req.slug.replace("_", " ").replace("-", " ").title()
        merged = {
            **base_rules,
            "course_title": title,
            "exam_language": req.exam_language,
            "material_languages": req.material_languages or [req.exam_language],
            "exam_dates": req.exam_dates,
            "rigor_level": req.rigor_level,
            "desired_retention": req.desired_retention,
        }
        # Validate rules BEFORE creating course directory on disk
        rendered, parsed_rules = _render_and_validate_exam_rules(req.slug, merged)

        try:
            course_dir = kb.init_course(
                req.slug,
                courses_root=resolved_courses_root,
                template_path=tpl,
            )
        except FileExistsError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        updated_rules = _persist_exam_rules_and_rebuild(course_dir, rendered, parsed_rules)
        return {
            "ok": True,
            "course_slug": req.slug,
            "exam_rules": _serialize_exam_rules(updated_rules),
        }

    @api.get("/api/courses/{slug}/dashboard")
    def get_dashboard(slug: str) -> dict[str, Any]:
        course_dir = _resolve_existing_course(resolved_courses_root, slug)
        return _build_full_dashboard(course_dir)

    @api.get("/api/courses/{slug}/exam-rules")
    def get_exam_rules(slug: str) -> dict[str, Any]:
        course_dir = _resolve_existing_course(resolved_courses_root, slug)
        with kb.course_lock(course_dir, exclusive=False):
            rules = kb.load_exam_rules(course_dir)
        return {"ok": True, "exam_rules": _serialize_exam_rules(rules)}

    @api.put("/api/courses/{slug}/exam-rules")
    def put_exam_rules(slug: str, req: ExamRulesUpdateRequest) -> dict[str, Any]:
        course_dir = _resolve_existing_course(resolved_courses_root, slug)
        rendered, parsed_rules = _render_and_validate_exam_rules(slug, req.model_dump())
        updated_rules = _persist_exam_rules_and_rebuild(course_dir, rendered, parsed_rules)
        return {
            "ok": True,
            "exam_rules": _serialize_exam_rules(updated_rules),
            "dashboard": _build_full_dashboard(course_dir),
        }

    @api.post("/api/courses/{slug}/self-assess")
    def post_self_assess(slug: str, req: SelfAssessRequest) -> dict[str, Any]:
        course_dir = _resolve_existing_course(resolved_courses_root, slug)
        if req.mode not in student.GRADED_MODES:
            raise HTTPException(
                status_code=422,
                detail=f"Self-assessment mode must be one of {sorted(student.GRADED_MODES)}",
            )

        try:
            with kb.course_lock(course_dir, exclusive=False):
                kb.load_exam_rules(course_dir)
                kb_data = kb.load_kb(course_dir)
                existing_events = kb.read_jsonl(course_dir / "student" / "assessments.jsonl")
                student.fold_assessments(existing_events)
                state_path = course_dir / "student" / "state.json"
                on_disk_state = kb.read_json(state_path) if state_path.exists() else {"concepts": {}}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        concept = (kb_data.get("concepts") or {}).get(req.concept_id)
        if concept is None:
            raise HTTPException(status_code=422, detail=f"Unknown concept_id: {req.concept_id!r}")

        supported = list(concept.get("supported_modalities") or [])
        modality = req.modality or (supported[0] if supported else "recall")

        concept_props = [
            p
            for p in (kb_data.get("propositions") or {}).values()
            if req.concept_id in (p.get("concept_ids") or [])
        ]
        criteria = [
            f"[{p.get('kind', 'prop')}] {str(p.get('statement', '')).strip()[:200]}"
            for p in concept_props[:4]
            if str(p.get("statement", "")).strip()
        ]
        if not criteria:
            summary_txt = str(concept.get("summary") or "").strip()
            criteria = [
                summary_txt
                if summary_txt
                else f"Complete and rigorous {modality} check on {concept.get('title', req.concept_id)}"
            ]

        c_state = (on_disk_state.get("concepts") or {}).get(req.concept_id) or {}
        active_misc = (c_state.get("misconceptions") or {}).get("active") or []
        traps = [str(m["tag"]) for m in active_misc if m.get("tag")]

        if req.problem_id is not None:
            prob = (kb_data.get("problems") or {}).get(req.problem_id)
            if prob is None:
                raise HTTPException(status_code=422, detail=f"Unknown problem_id: {req.problem_id!r}")
            prompt_summary = str(prob.get("prompt_summary") or f"Problem check: {concept['title']}")
        else:
            prompt_summary = f"Self-assessment ({modality}): {concept.get('title', req.concept_id)}"

        miss_class = req.miss_class if req.miss_class is not None else ("none" if req.quality >= 3 else "cue")
        evidence_summary = (req.evidence_summary or "").strip() or (
            f"Self-assessment ({req.mode}, {modality}): q={req.quality}, hint={req.hint_rung}"
        )
        prop_ids = [p["prop_id"] for p in concept_props[:4] if p.get("prop_id")]
        now_iso = kb._now_iso()

        # Pre-validate assessment invariants before appending a committed rubric.
        preview_rubric_id = "rub_000000000000"
        preview_record = {
            "schema_version": kb.SCHEMA_VERSION,
            "event_type": "assessment",
            "event_id": "evt_000000000000",
            "timestamp": now_iso,
            "concept_id": req.concept_id,
            "prop_ids": prop_ids,
            "problem_id": req.problem_id,
            "mode": req.mode,
            "modality": modality,
            "rubric_commit_id": preview_rubric_id,
            "quality": req.quality,
            "hint_rung": req.hint_rung,
            "confidence": req.confidence,
            "miss_class": miss_class,
            "misconception_tags": req.misconception_tags,
            "submission_ref": None,
            "evidence_summary": evidence_summary,
            "fsrs_eligible": True,
        }
        try:
            student.validate_effective_assessment(
                preview_record,
                kb_data,
                {preview_rubric_id: {"concept_id": req.concept_id, "timestamp": now_iso}},
            )
            rubric_out = student.commit_rubric(
                course_dir,
                {
                    "timestamp": now_iso,
                    "concept_id": req.concept_id,
                    "modality": modality,
                    "problem_id": req.problem_id,
                    "prompt_summary": prompt_summary,
                    "expected_criteria": criteria,
                    "common_traps": traps,
                },
            )
            assess_out = student.log_assessment(
                course_dir,
                {
                    "timestamp": rubric_out["record"]["timestamp"],
                    "concept_id": req.concept_id,
                    "prop_ids": prop_ids,
                    "problem_id": req.problem_id,
                    "mode": req.mode,
                    "modality": modality,
                    "rubric_commit_id": rubric_out["rubric_commit_id"],
                    "quality": req.quality,
                    "hint_rung": req.hint_rung,
                    "confidence": req.confidence,
                    "miss_class": miss_class,
                    "misconception_tags": req.misconception_tags,
                    "submission_ref": None,
                    "evidence_summary": evidence_summary,
                    "fsrs_eligible": True,
                },
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return {
            "ok": True,
            "event_id": assess_out["event_id"],
            "receipt": assess_out["receipt"],
            "record": assess_out["record"],
            "concept_state": assess_out["concept_state"],
            "dashboard": _build_full_dashboard(course_dir),
        }

    @api.post("/api/courses/{slug}/override")
    def post_override(slug: str, req: OverrideRequest) -> dict[str, Any]:
        course_dir = _resolve_existing_course(resolved_courses_root, slug)
        try:
            ov_out = student.log_override(
                course_dir,
                {
                    "target_event_id": req.target_event_id,
                    "initiated_by": req.initiated_by,
                    "reason": req.reason,
                    "patched_fields": req.patched_fields,
                },
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return {
            "ok": True,
            "event_id": ov_out["event_id"],
            "receipt": ov_out["receipt"],
            "record": ov_out["record"],
            "concept_state": ov_out["concept_state"],
            "dashboard": _build_full_dashboard(course_dir),
        }

    if (resolved_dist_dir / "assets").is_dir():
        api.mount(
            "/assets",
            StaticFiles(directory=str(resolved_dist_dir / "assets")),
            name="frontend_assets",
        )

    @api.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        if not resolved_dist_dir.is_dir():
            raise HTTPException(
                status_code=404,
                detail="Frontend build not found; run npm --prefix web/frontend run build",
            )
        dist_root = resolved_dist_dir.resolve()
        if full_path:
            candidate = (dist_root / full_path).resolve()
            if not candidate.is_relative_to(dist_root):
                raise HTTPException(status_code=404, detail="Not found")
            if candidate.is_file():
                return FileResponse(candidate)
        index_file = dist_root / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
        raise HTTPException(status_code=404, detail="Frontend index.html not found")

    return api


app = create_app()

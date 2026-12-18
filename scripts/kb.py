"""Course Knowledge Base, EXAMRULES parser, and shared atomic storage utilities."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import math
import os
import re
import sys
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]
    import msvcrt
else:
    msvcrt = None  # type: ignore[assignment]

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_COURSES_ROOT = REPO_ROOT / "courses"
DEFAULT_TEMPLATE_EXAMRULES = DEFAULT_COURSES_ROOT / "_template" / "EXAMRULES.md"
SCHEMA_VERSION = 1
COURSE_SLUG_RE = re.compile(r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$")
CONCEPT_ID_RE = re.compile(r"^c_[a-z0-9_]{2,48}$")
PROP_ID_RE = re.compile(r"^p_[0-9a-f]{12}$")
CHAIN_ID_RE = re.compile(r"^ch_[0-9a-f]{12}$")
PROBLEM_ID_RE = re.compile(r"^pr_[0-9a-f]{12}$")
VALID_MODALITIES = frozenset(
    {"recall", "explanation", "derivation", "problem_solving", "application", "transfer"}
)
VALID_AUTHORITIES = frozenset({"professor", "professor_exam", "external"})
VALID_REVIEW_STATUS = frozenset({"unverified", "verified", "flagged"})
VALID_PROP_KINDS = frozenset({"definition", "theorem", "formula", "procedure", "fact", "counterexample"})
VALID_CHAIN_KINDS = frozenset({"proof_step", "derivation", "causal", "algorithmic"})
VALID_LOCATOR_TYPES = frozenset({"pdf_page", "markdown", "image"})
PRIORITY_WEIGHT_KEYS = frozenset(
    {"w_memory", "w_exam", "w_prereq", "w_difficulty", "w_inconsistency", "w_weakness"}
)
FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n(.*))?\Z", re.S)


def configure_stdio_utf8() -> None:
    """Force UTF-8 on standard streams so Windows consoles/pipes preserve math and accents."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            with contextlib.suppress(Exception):
                reconf(encoding="utf-8")


def read_cli_text(*, use_stdin: bool = False, input_path: Path | None = None) -> str:
    """Read UTF-8 payload text from --input <file> or --stdin (tolerating Windows UTF-8 BOM)."""
    if input_path is not None:
        return input_path.read_text(encoding="utf-8-sig")
    if use_stdin:
        return sys.stdin.read().lstrip("\ufeff")
    raise ValueError("Provide either --stdin or --input <path>")


def validate_course_slug(slug: str) -> str:
    """Validate a safe course slug (no path separators, dots, or leading underscores)."""
    if not isinstance(slug, str) or not COURSE_SLUG_RE.match(slug):
        raise ValueError(f"Invalid course slug: {slug!r}")
    return slug


def resolve_course_dir(courses_root: Path, slug: str) -> Path:
    """Resolve courses_root/<slug> and reject path traversal or symlink escapes."""
    validate_course_slug(slug)
    root_resolved = courses_root.resolve()
    candidate = courses_root / slug
    if candidate.is_symlink():
        resolved = candidate.resolve()
        if resolved != root_resolved / slug and not resolved.is_relative_to(root_resolved):
            raise ValueError(f"Course path escapes root via symlink: {slug!r}")
        if not resolved.is_relative_to(root_resolved):
            raise ValueError(f"Course path escapes root: {slug!r}")
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise ValueError(f"Course path escapes root: {slug!r}")
    return resolved


def _lock_fd_windows(fd: int, *, blocking: bool) -> None:
    assert msvcrt is not None
    os.lseek(fd, 0, os.SEEK_SET)
    if not blocking:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        return
    while True:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError as exc:
            if isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (33, 36):
                time.sleep(0.02)
                continue
            raise


def _unlock_fd_windows(fd: int) -> None:
    assert msvcrt is not None
    os.lseek(fd, 0, os.SEEK_SET)
    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


@contextlib.contextmanager
def try_lock_exclusive_nb(lock_path: Path) -> Iterator[None]:
    """Acquire a non-blocking exclusive lock on lock_path (raises OSError/BlockingIOError on contention)."""
    with open(lock_path, "a+b") as lock_file:
        fd = lock_file.fileno()
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        else:
            _lock_fd_windows(fd, blocking=False)
            try:
                yield
            finally:
                _unlock_fd_windows(fd)


@contextlib.contextmanager
def course_lock(course_dir: Path, exclusive: bool = True) -> Iterator[None]:
    """Acquire a per-course advisory lock on <course_dir>/.lock (flock on POSIX, msvcrt on Windows)."""
    if not course_dir.is_dir():
        raise FileNotFoundError(f"Course directory not found: {course_dir}")
    lock_path = course_dir / ".lock"
    with open(lock_path, "a+b") as lock_file:
        fd = lock_file.fileno()
        if fcntl is not None:
            mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            fcntl.flock(fd, mode)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        else:
            _lock_fd_windows(fd, blocking=True)
            try:
                yield
            finally:
                _unlock_fd_windows(fd)


def _fsync_dir(directory: Path) -> None:
    if os.name != "posix":
        return
    dir_fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _replace_atomic(src: Path, dst: Path) -> None:
    if os.name != "nt":
        os.replace(src, dst)
        return
    for attempt in range(5):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.02)


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write text using temp file ('x'), fsync, os.replace, and dir fsync."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.tmp-{uuid.uuid4().hex}"
    try:
        with open(tmp_path, "x", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        _replace_atomic(tmp_path, path)
        _fsync_dir(path.parent)
    except Exception:
        with contextlib.suppress(FileNotFoundError):
            tmp_path.unlink()
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    """Serialize data as formatted JSON and persist atomically."""
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _require_schema_version(obj: Any, source: Path) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise ValueError(f"Expected JSON object in {source}")
    version = obj.get("schema_version")
    if version != SCHEMA_VERSION:
        raise ValueError(f"Unsupported schema_version {version!r} in {source} (expected {SCHEMA_VERSION})")
    return obj


def read_json(path: Path) -> dict[str, Any]:
    """Read a JSON object and fail closed on unsupported schema_version."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return _require_schema_version(data, path)


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    """Validate schema_version and append one JSONL record with fsync."""
    _require_schema_version(record, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    existed = path.exists()
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())
    if not existed:
        _fsync_dir(path.parent)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read all non-empty JSONL records and fail closed on unsupported schema_version."""
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8-sig") as handle:
        for line_no, raw in enumerate(handle, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_no} of {path}: {exc}") from exc
            records.append(_require_schema_version(obj, path))
    return records


def init_course(
    slug: str,
    courses_root: Path = DEFAULT_COURSES_ROOT,
    template_path: Path = DEFAULT_TEMPLATE_EXAMRULES,
) -> Path:
    """Scaffold an isolated v0.1 course directory from the template."""
    courses_root.mkdir(parents=True, exist_ok=True)
    course_dir = resolve_course_dir(courses_root, slug)
    if course_dir.exists():
        raise FileExistsError(f"Course already exists: {course_dir}")

    template_text = template_path.read_text(encoding="utf-8")
    examrules_text = template_text.replace("__COURSE_SLUG__", slug)

    for rel in ("sources/professor", "sources/exams", "sources/external", "kb", "student"):
        (course_dir / rel).mkdir(parents=True, exist_ok=True)

    with course_lock(course_dir, exclusive=True):
        atomic_write_text(course_dir / "EXAMRULES.md", examrules_text)
        atomic_write_json(
            course_dir / "kb" / "ingest_manifest.json",
            {"schema_version": SCHEMA_VERSION, "sources": {}, "issues": []},
        )
        atomic_write_json(
            course_dir / "student" / "state.json",
            {
                "schema_version": SCHEMA_VERSION,
                "course_slug": slug,
                "rebuilt_at": None,
                "event_count": 0,
                "course_summary": {},
                "concepts": {},
            },
        )
    return course_dir


def _parse_iso_date(raw: Any) -> dt.date:
    if isinstance(raw, dt.date) and not isinstance(raw, dt.datetime):
        return raw
    if not isinstance(raw, str):
        raise ValueError(f"Invalid exam_date {raw!r}: expected YYYY-MM-DD string")
    try:
        return dt.date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid exam_date {raw!r}: {exc}") from exc


def load_exam_rules(course_dir: Path) -> dict[str, Any]:
    """Parse and validate EXAMRULES.md YAML frontmatter and Markdown body."""
    path = course_dir / "EXAMRULES.md"
    raw = path.read_text(encoding="utf-8-sig")
    match = FRONTMATTER_RE.match(raw)
    if not match:
        raise ValueError(f"Missing YAML frontmatter in {path}")
    meta = yaml.safe_load(match.group(1))
    _require_schema_version(meta, path)

    for key in ("course_slug", "course_title", "exam_language", "rigor_level"):
        val = meta.get(key)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"Missing or invalid {key!r} in {path}")
    validate_course_slug(meta["course_slug"])

    modalities = meta.get("modalities_required")
    if not isinstance(modalities, list) or not modalities or not all(
        isinstance(m, str) and m in VALID_MODALITIES for m in modalities
    ):
        raise ValueError(f"Invalid modalities_required in {path}: {modalities!r}")

    raw_dates = meta.get("exam_dates", [])
    if not isinstance(raw_dates, list):
        raise ValueError(f"exam_dates must be a list in {path}")
    exam_dates = sorted(_parse_iso_date(item) for item in raw_dates)

    retention = meta.get("desired_retention", 0.90)
    if isinstance(retention, bool) or not isinstance(retention, (int, float)) or not (0.0 < float(retention) < 1.0):
        raise ValueError(f"desired_retention must be in (0, 1) in {path}: {retention!r}")

    overrides = meta.get("exam_relevance_overrides") or {}
    if not isinstance(overrides, dict):
        raise ValueError(f"exam_relevance_overrides must be a mapping in {path}")
    clean_overrides: dict[str, float] = {}
    for cid, score in overrides.items():
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(float(score)):
            raise ValueError(f"Invalid relevance override for {cid!r} in {path}")
        val = float(score)
        if not (0.0 <= val <= 1.0):
            raise ValueError(f"Relevance override for {cid!r} out of [0, 1]: {val}")
        clean_overrides[str(cid)] = val

    weights = meta.get("priority_weights") or {}
    if not isinstance(weights, dict):
        raise ValueError(f"priority_weights must be a mapping in {path}")
    clean_weights: dict[str, float] = {}
    if weights:
        for key, weight in weights.items():
            if key not in PRIORITY_WEIGHT_KEYS:
                raise ValueError(f"Unknown priority_weights key {key!r} in {path}")
            if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not math.isfinite(float(weight)):
                raise ValueError(f"Invalid priority weight for {key!r} in {path}")
            val = float(weight)
            if val < 0.0:
                raise ValueError(f"Negative priority weight for {key!r} in {path}")
            clean_weights[key] = val
        if sum(clean_weights.values()) <= 0.0:
            raise ValueError(f"priority_weights sum must be > 0 in {path}")

    return {
        "schema_version": SCHEMA_VERSION,
        "course_slug": meta["course_slug"],
        "course_title": meta["course_title"],
        "exam_language": meta["exam_language"],
        "material_languages": list(meta.get("material_languages") or [meta["exam_language"]]),
        "exam_dates": exam_dates,
        "modalities_required": list(dict.fromkeys(modalities)),
        "rigor_level": meta["rigor_level"],
        "allowed_aids": list(meta.get("allowed_aids") or []),
        "forbidden_shortcuts": list(meta.get("forbidden_shortcuts") or []),
        "exam_relevance_overrides": clean_overrides,
        "desired_retention": float(retention),
        "priority_weights": clean_weights,
        "body": (match.group(2) or "").strip(),
    }


def next_exam_date(rules: dict[str, Any], today: dt.date | None = None) -> dt.date | None:
    """Return the earliest upcoming exam date strictly after today, or None."""
    ref = today if today is not None else dt.date.today()
    for exam_day in rules.get("exam_dates", []):
        if exam_day > ref:
            return exam_day
    return None


def effective_exam_relevance(rules: dict[str, Any], concept_id: str, default: float = 0.5) -> float:
    """Return concept relevance override from EXAMRULES.md or fallback default."""
    return float(rules.get("exam_relevance_overrides", {}).get(concept_id, default))


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _mint_id(prefix: str, seed: str) -> str:
    return f"{prefix}_{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:12]}"


def _dedup_list(existing: list[Any], incoming: list[Any]) -> list[Any]:
    seen = {json.dumps(item, sort_keys=True, ensure_ascii=False) for item in existing}
    merged = list(existing)
    for item in incoming:
        key = json.dumps(item, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            merged.append(item)
    return merged


def validate_dag_edges(edges: list[tuple[str, str]]) -> dict[str, Any]:
    """Check directed edges (u -> v) for cycles via 3-color DFS."""
    adj: dict[str, list[str]] = {}
    nodes: set[str] = set()
    for src, dst in edges:
        adj.setdefault(src, []).append(dst)
        nodes.add(src)
        nodes.add(dst)

    state: dict[str, int] = {}  # 0/absent=unvisited, 1=visiting, 2=done
    stack: list[str] = []

    def dfs(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for nxt in adj.get(node, []):
            nxt_state = state.get(nxt, 0)
            if nxt_state == 1:
                idx = stack.index(nxt)
                return stack[idx:] + [nxt]
            if nxt_state == 0:
                cycle = dfs(nxt)
                if cycle:
                    return cycle
        stack.pop()
        state[node] = 2
        return None

    for node in sorted(nodes):
        if state.get(node, 0) == 0:
            cycle = dfs(node)
            if cycle:
                return {"ok": False, "cycle": cycle, "node_count": len(nodes), "edge_count": len(edges)}
    return {"ok": True, "cycle": None, "node_count": len(nodes), "edge_count": len(edges)}


def _validate_provenance(prov_list: Any) -> list[dict[str, Any]]:
    if not isinstance(prov_list, list) or not prov_list:
        raise ValueError("provenance must be a non-empty list")
    cleaned: list[dict[str, Any]] = []
    for item in prov_list:
        if not isinstance(item, dict):
            raise ValueError("provenance entry must be an object")
        for key in ("source_id", "rel_path", "sha256"):
            if not isinstance(item.get(key), str) or not item[key]:
                raise ValueError(f"provenance missing {key!r}")
        if item.get("authority") not in VALID_AUTHORITIES:
            raise ValueError(f"Invalid provenance authority: {item.get('authority')!r}")
        locator = item.get("locator")
        if not isinstance(locator, dict) or locator.get("type") not in VALID_LOCATOR_TYPES:
            raise ValueError(f"Invalid provenance locator: {locator!r}")
        normalized = dict(item)
        normalized["rel_path"] = item["rel_path"].replace("\\", "/")
        cleaned.append(normalized)
    return cleaned


def _fold_concepts(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    folded: dict[str, dict[str, Any]] = {}
    for rec in records:
        cid = rec["concept_id"]
        if cid not in folded:
            folded[cid] = dict(rec)
            continue
        prev = folded[cid]
        created = prev.get("created_at") or rec.get("created_at")
        aliases = _dedup_list(prev.get("aliases") or [], rec.get("aliases") or [])
        provenance = _dedup_list(prev.get("provenance") or [], rec.get("provenance") or [])
        prereqs = _dedup_list(prev.get("prerequisites") or [], rec.get("prerequisites") or [])
        updated = dict(prev)
        updated.update(rec)
        updated["created_at"] = created
        updated["aliases"] = aliases
        updated["provenance"] = provenance
        updated["prerequisites"] = prereqs
        folded[cid] = updated
    return folded


def load_kb(course_dir: Path) -> dict[str, Any]:
    """Read and fold all Course KB JSONL files into memory."""
    kb_dir = course_dir / "kb"
    concepts = _fold_concepts(read_jsonl(kb_dir / "concepts.jsonl"))
    propositions = {rec["prop_id"]: rec for rec in read_jsonl(kb_dir / "propositions.jsonl")}
    chains = read_jsonl(kb_dir / "chains.jsonl")
    problems = {rec["problem_id"]: rec for rec in read_jsonl(kb_dir / "problems.jsonl")}
    return {
        "concepts": concepts,
        "propositions": propositions,
        "chains": chains,
        "problems": problems,
    }


def simplify_chains(chains: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate identical chains and prune dominated supersets while preserving proof_step/derivation steps."""
    by_exact: dict[tuple[str, tuple[str, ...], str], dict[str, Any]] = {}
    ordered_keys: list[tuple[str, tuple[str, ...], str]] = []

    for ch in chains:
        key = (ch["concept_id"], tuple(sorted(set(ch["premises"]))), ch["conclusion"])
        if key not in by_exact:
            copy = dict(ch)
            copy["premises"] = list(key[1])
            by_exact[key] = copy
            ordered_keys.append(key)
        else:
            existing = by_exact[key]
            existing["provenance"] = _dedup_list(existing.get("provenance") or [], ch.get("provenance") or [])

    deduped = [by_exact[k] for k in ordered_keys]
    result: list[dict[str, Any]] = []
    for idx, ch in enumerate(deduped):
        if ch.get("kind") in ("proof_step", "derivation"):
            result.append(ch)
            continue
        p_set = set(ch["premises"])
        dominated = any(
            j != idx
            and other["concept_id"] == ch["concept_id"]
            and other["conclusion"] == ch["conclusion"]
            and set(other["premises"]) < p_set
            for j, other in enumerate(deduped)
        )
        if not dominated:
            result.append(ch)
    return result


def _normalize_concept(raw: dict[str, Any], now: str) -> dict[str, Any]:
    cid = raw.get("concept_id")
    if not isinstance(cid, str) or not CONCEPT_ID_RE.match(cid):
        raise ValueError(f"Invalid concept_id: {cid!r}")
    for key in ("title", "summary"):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise ValueError(f"Concept {cid} missing {key!r}")
    if raw.get("source_authority") not in VALID_AUTHORITIES:
        raise ValueError(f"Invalid source_authority on {cid}: {raw.get('source_authority')!r}")
    if raw.get("review_status", "unverified") not in VALID_REVIEW_STATUS:
        raise ValueError(f"Invalid review_status on {cid}: {raw.get('review_status')!r}")
    modalities = raw.get("supported_modalities") or ["recall", "explanation"]
    if not isinstance(modalities, list) or not all(m in VALID_MODALITIES for m in modalities):
        raise ValueError(f"Invalid supported_modalities on {cid}: {modalities!r}")
    prereqs = list(raw.get("prerequisites") or [])
    for p in prereqs:
        if not isinstance(p, str) or not CONCEPT_ID_RE.match(p):
            raise ValueError(f"Invalid prerequisite ID {p!r} on {cid}")
    prov = _validate_provenance(raw.get("provenance"))
    return {
        "schema_version": SCHEMA_VERSION,
        "concept_id": cid,
        "title": raw["title"].strip(),
        "summary": raw["summary"].strip(),
        "aliases": list(raw.get("aliases") or []),
        "prerequisites": prereqs,
        "supported_modalities": list(dict.fromkeys(modalities)),
        "exam_relevance": float(raw.get("exam_relevance", 0.5)),
        "difficulty_prior": float(raw.get("difficulty_prior", 0.5)),
        "source_authority": raw["source_authority"],
        "review_status": raw.get("review_status", "unverified"),
        "provenance": prov,
        "created_at": raw.get("created_at") or now,
        "updated_at": raw.get("updated_at") or now,
    }


def _normalize_proposition(raw: dict[str, Any], now: str) -> dict[str, Any]:
    stmt = raw.get("statement")
    if not isinstance(stmt, str) or not stmt.strip():
        raise ValueError("Proposition missing statement")
    pid = raw.get("prop_id") or _mint_id("p", stmt.strip())
    if not isinstance(pid, str) or not PROP_ID_RE.match(pid):
        raise ValueError(f"Invalid prop_id: {pid!r}")
    cids = raw.get("concept_ids")
    if not isinstance(cids, list) or not cids or not all(isinstance(c, str) and CONCEPT_ID_RE.match(c) for c in cids):
        raise ValueError(f"Invalid concept_ids on proposition {pid}: {cids!r}")
    if raw.get("kind") not in VALID_PROP_KINDS:
        raise ValueError(f"Invalid proposition kind on {pid}: {raw.get('kind')!r}")
    if raw.get("source_authority") not in VALID_AUTHORITIES:
        raise ValueError(f"Invalid source_authority on {pid}")
    if raw.get("review_status", "unverified") not in VALID_REVIEW_STATUS:
        raise ValueError(f"Invalid review_status on {pid}")
    prov = _validate_provenance(raw.get("provenance"))
    return {
        "schema_version": SCHEMA_VERSION,
        "prop_id": pid,
        "concept_ids": list(dict.fromkeys(cids)),
        "kind": raw["kind"],
        "statement": stmt.strip(),
        "aliases": list(raw.get("aliases") or []),
        "source_authority": raw["source_authority"],
        "review_status": raw.get("review_status", "unverified"),
        "provenance": prov,
        "created_at": raw.get("created_at") or now,
    }


def _normalize_chain(raw: dict[str, Any], now: str) -> dict[str, Any]:
    cid = raw.get("concept_id")
    if not isinstance(cid, str) or not CONCEPT_ID_RE.match(cid):
        raise ValueError(f"Invalid concept_id on chain: {cid!r}")
    if raw.get("kind") not in VALID_CHAIN_KINDS:
        raise ValueError(f"Invalid chain kind: {raw.get('kind')!r}")
    premises = raw.get("premises")
    conclusion = raw.get("conclusion")
    if not isinstance(premises, list) or not premises or not all(isinstance(p, str) and PROP_ID_RE.match(p) for p in premises):
        raise ValueError(f"Invalid chain premises: {premises!r}")
    if not isinstance(conclusion, str) or not PROP_ID_RE.match(conclusion):
        raise ValueError(f"Invalid chain conclusion: {conclusion!r}")
    chid = raw.get("chain_id") or _mint_id("ch", f"{cid}|{'+'.join(sorted(premises))}>{conclusion}")
    if not isinstance(chid, str) or not CHAIN_ID_RE.match(chid):
        raise ValueError(f"Invalid chain_id: {chid!r}")
    if raw.get("source_authority") not in VALID_AUTHORITIES:
        raise ValueError(f"Invalid source_authority on {chid}")
    if raw.get("review_status", "unverified") not in VALID_REVIEW_STATUS:
        raise ValueError(f"Invalid review_status on {chid}")
    prov = _validate_provenance(raw.get("provenance"))
    return {
        "schema_version": SCHEMA_VERSION,
        "chain_id": chid,
        "concept_id": cid,
        "kind": raw["kind"],
        "premises": list(premises),
        "conclusion": conclusion,
        "justification": str(raw.get("justification") or "").strip(),
        "source_authority": raw["source_authority"],
        "review_status": raw.get("review_status", "unverified"),
        "provenance": prov,
        "created_at": raw.get("created_at") or now,
    }


def _normalize_problem(raw: dict[str, Any], now: str) -> dict[str, Any]:
    prompt_summary = raw.get("prompt_summary")
    if not isinstance(prompt_summary, str) or not prompt_summary.strip():
        raise ValueError("Problem missing prompt_summary")
    prid = raw.get("problem_id") or _mint_id("pr", prompt_summary.strip())
    if not isinstance(prid, str) or not PROBLEM_ID_RE.match(prid):
        raise ValueError(f"Invalid problem_id: {prid!r}")
    cids = raw.get("concept_ids")
    if not isinstance(cids, list) or not cids or not all(isinstance(c, str) and CONCEPT_ID_RE.match(c) for c in cids):
        raise ValueError(f"Invalid concept_ids on {prid}")
    if raw.get("modality") not in VALID_MODALITIES:
        raise ValueError(f"Invalid problem modality on {prid}: {raw.get('modality')!r}")
    if raw.get("source_authority") not in VALID_AUTHORITIES:
        raise ValueError(f"Invalid source_authority on {prid}")
    if raw.get("review_status", "unverified") not in VALID_REVIEW_STATUS:
        raise ValueError(f"Invalid review_status on {prid}")
    prov = _validate_provenance(raw.get("provenance"))
    return {
        "schema_version": SCHEMA_VERSION,
        "problem_id": prid,
        "concept_ids": list(dict.fromkeys(cids)),
        "modality": raw["modality"],
        "source_authority": raw["source_authority"],
        "exam_date_ref": raw.get("exam_date_ref"),
        "difficulty_prior": float(raw.get("difficulty_prior", 0.5)),
        "prompt_summary": prompt_summary.strip(),
        "solution_outline": str(raw.get("solution_outline") or "").strip(),
        "provenance": prov,
        "review_status": raw.get("review_status", "unverified"),
        "created_at": raw.get("created_at") or now,
    }


def _concept_dag_edges(concepts: dict[str, dict[str, Any]]) -> list[tuple[str, str]]:
    edges: list[tuple[str, str]] = []
    for cid, rec in concepts.items():
        for pre in rec.get("prerequisites") or []:
            edges.append((pre, cid))
    return edges


def commit_kb(course_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and atomically commit KB extraction records and optional manifest checkpoint."""
    now = _now_iso()
    new_concepts = [_normalize_concept(c, now) for c in (payload.get("concepts") or [])]
    new_props = [_normalize_proposition(p, now) for p in (payload.get("propositions") or [])]
    new_chains = [_normalize_chain(ch, now) for ch in (payload.get("chains") or [])]
    new_problems = [_normalize_problem(pr, now) for pr in (payload.get("problems") or [])]
    checkpoint = payload.get("checkpoint")

    with course_lock(course_dir, exclusive=True):
        existing = load_kb(course_dir)
        merged_concepts = _fold_concepts(list(existing["concepts"].values()) + new_concepts)
        dag_check = validate_dag_edges(_concept_dag_edges(merged_concepts))
        if not dag_check["ok"]:
            raise ValueError(f"Concept prerequisite cycle detected: {dag_check['cycle']}")

        kb_dir = course_dir / "kb"
        for rec in new_concepts:
            append_jsonl(kb_dir / "concepts.jsonl", rec)
        for rec in new_props:
            append_jsonl(kb_dir / "propositions.jsonl", rec)
        for rec in new_problems:
            append_jsonl(kb_dir / "problems.jsonl", rec)

        if new_chains:
            simplified = simplify_chains(existing["chains"] + new_chains)
            chains_content = "".join(json.dumps(ch, ensure_ascii=False) + "\n" for ch in simplified)
            atomic_write_text(kb_dir / "chains.jsonl", chains_content)

        if isinstance(checkpoint, dict):
            manifest_path = kb_dir / "ingest_manifest.json"
            if manifest_path.exists():
                manifest = read_json(manifest_path)
            else:
                manifest = {"schema_version": SCHEMA_VERSION, "sources": {}, "issues": []}
            sid = checkpoint.get("source_id")
            src = (manifest.get("sources") or {}).get(sid)
            if src is not None:
                chunk_id = checkpoint.get("chunk_id")
                if chunk_id and chunk_id not in src.setdefault("chunks_completed", []):
                    src["chunks_completed"].append(chunk_id)
                pages_map = src.get("pages") or {}
                for pno in checkpoint.get("pages") or []:
                    p_entry = pages_map.get(str(pno))
                    if p_entry is not None:
                        p_entry["status"] = "extracted"
                        if chunk_id:
                            p_entry["chunk_id"] = chunk_id
                if src.get("file_type") == "pdf":
                    if pages_map and all(p.get("status") != "pending" for p in pages_map.values()):
                        src["status"] = "completed"
                elif chunk_id:
                    src["status"] = "completed"
                issues = manifest.setdefault("issues", [])
                for piss in checkpoint.get("page_issues") or []:
                    key = f"{sid}|{piss.get('page')}|{piss.get('issue_type')}|{piss.get('details')}"
                    iss_id = "iss_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
                    if not any(ex.get("issue_id") == iss_id for ex in issues):
                        issues.append(
                            {
                                "issue_id": iss_id,
                                "source_id": sid,
                                "rel_path": src["rel_path"],
                                "page": piss.get("page"),
                                "issue_type": piss.get("issue_type", "low_confidence_extraction"),
                                "severity": piss.get("severity", "warning"),
                                "details": piss.get("details", ""),
                                "resolved": False,
                                "created_at": now,
                            }
                        )
                atomic_write_json(manifest_path, manifest)

    return {
        "ok": True,
        "concept_ids": [c["concept_id"] for c in new_concepts],
        "prop_ids": [p["prop_id"] for p in new_props],
        "chain_ids": [ch["chain_id"] for ch in new_chains],
        "problem_ids": [pr["problem_id"] for pr in new_problems],
    }


def _tokenize_bilingual(text: str) -> list[str]:
    """Normalize accents and tokenize text for en/it BM25 matching."""
    norm = unicodedata.normalize("NFKD", text)
    ascii_ish = "".join(ch for ch in norm if not unicodedata.combining(ch)).lower()
    return [tok for tok in re.findall(r"[a-z0-9]+", ascii_ish) if len(tok) >= 2]


def _bm25_rank(
    docs: list[tuple[str, str, str, str]],
    query_text: str,
    top_k: int = 5,
    k1: float = 1.2,
    b: float = 0.75,
) -> list[dict[str, Any]]:
    """Rank (id, kind, label, text) docs using pure-Python BM25."""
    q_tokens = _tokenize_bilingual(query_text)
    if not docs or not q_tokens:
        return []

    tokenized = [_tokenize_bilingual(text) for _, _, _, text in docs]
    n_docs = len(docs)
    avgdl = sum(len(toks) for toks in tokenized) / max(1, n_docs)

    df: dict[str, int] = {}
    for toks in tokenized:
        for term in set(toks):
            df[term] = df.get(term, 0) + 1

    scored: list[dict[str, Any]] = []
    for (doc_id, kind, label, _), toks in zip(docs, tokenized):
        if not toks:
            continue
        tf_map: dict[str, int] = {}
        for tok in toks:
            tf_map[tok] = tf_map.get(tok, 0) + 1
        dl = len(toks)
        score = 0.0
        for q in q_tokens:
            tf = tf_map.get(q, 0)
            if tf == 0:
                continue
            doc_freq = df.get(q, 0)
            idf = math.log((n_docs - doc_freq + 0.5) / (doc_freq + 0.5) + 1.0)
            denom = tf + k1 * (1.0 - b + b * (dl / max(1e-9, avgdl)))
            score += idf * ((tf * (k1 + 1.0)) / denom)
        if score > 0.0:
            scored.append({"id": doc_id, "kind": kind, "label": label, "score": round(score, 4)})

    scored.sort(key=lambda item: (-item["score"], item["id"]))
    return scored[:top_k]


def _kb_docs(data: dict[str, Any], kind_filter: str | None = None) -> list[tuple[str, str, str, str]]:
    docs: list[tuple[str, str, str, str]] = []
    if kind_filter in (None, "concept"):
        for cid, c in sorted(data["concepts"].items()):
            txt = " ".join([c["title"], c["summary"], *c.get("aliases", [])])
            docs.append((cid, "concept", c["title"], txt))
    if kind_filter in (None, "proposition"):
        for pid, p in sorted(data["propositions"].items()):
            txt = " ".join([p["statement"], *p.get("aliases", [])])
            docs.append((pid, "proposition", p["statement"][:100], txt))
    if kind_filter in (None, "problem"):
        for prid, pr in sorted(data["problems"].items()):
            txt = " ".join([pr["prompt_summary"], pr.get("solution_outline", "")])
            docs.append((prid, "problem", pr["prompt_summary"][:100], txt))
    return docs


def find_candidates(course_dir: Path, proposed: dict[str, Any], top_k: int = 5) -> dict[str, Any]:
    """Return top-k BM25 matches per proposed concept, proposition, or problem."""
    with course_lock(course_dir, exclusive=False):
        data = load_kb(course_dir)

    concept_docs = _kb_docs(data, "concept")
    prop_docs = _kb_docs(data, "proposition")
    prob_docs = _kb_docs(data, "problem")

    out: dict[str, Any] = {"ok": True, "concepts": [], "propositions": [], "problems": []}
    for idx, item in enumerate(proposed.get("concepts") or []):
        q = " ".join([item.get("title", ""), item.get("summary", ""), *item.get("aliases", [])])
        out["concepts"].append({"index": idx, "query": item.get("title", ""), "matches": _bm25_rank(concept_docs, q, top_k)})
    for idx, item in enumerate(proposed.get("propositions") or []):
        q = " ".join([item.get("statement", ""), *item.get("aliases", [])])
        out["propositions"].append({"index": idx, "query": item.get("statement", "")[:80], "matches": _bm25_rank(prop_docs, q, top_k)})
    for idx, item in enumerate(proposed.get("problems") or []):
        q = item.get("prompt_summary", "")
        out["problems"].append({"index": idx, "query": q[:80], "matches": _bm25_rank(prob_docs, q, top_k)})
    return out


def search_kb(course_dir: Path, query: str, limit: int = 5) -> dict[str, Any]:
    """Search across all concepts, propositions, and problems via BM25."""
    with course_lock(course_dir, exclusive=False):
        data = load_kb(course_dir)
    matches = _bm25_rank(_kb_docs(data, None), query, top_k=limit)
    return {"ok": True, "query": query, "matches": matches}


def show_kb(course_dir: Path, concept_id: str | None = None) -> dict[str, Any]:
    """Inspect folded KB summary or one concept with linked propositions, chains, and problems."""
    with course_lock(course_dir, exclusive=False):
        data = load_kb(course_dir)
    if concept_id is None:
        return {
            "ok": True,
            "counts": {
                "concepts": len(data["concepts"]),
                "propositions": len(data["propositions"]),
                "chains": len(data["chains"]),
                "problems": len(data["problems"]),
            },
            "concepts": sorted(data["concepts"].keys()),
        }
    concept = data["concepts"].get(concept_id)
    if not concept:
        raise ValueError(f"Unknown concept_id: {concept_id!r}")
    return {
        "ok": True,
        "concept": concept,
        "propositions": [p for p in data["propositions"].values() if concept_id in p.get("concept_ids", [])],
        "chains": [ch for ch in data["chains"] if ch.get("concept_id") == concept_id],
        "problems": [pr for pr in data["problems"].values() if concept_id in pr.get("concept_ids", [])],
    }


MERMAID_EDGE_RE = re.compile(
    r"^\s*([A-Za-z0-9_.-]+)(?:\s*(?:\[[^\]]*\]|\([^)]*\)|\{[^}]*\}))?"
    r"\s*--+(?:\|[^|]*\|)?-?>\s*"
    r"([A-Za-z0-9_.-]+)(?:\s*(?:\[[^\]]*\]|\([^)]*\)|\{[^}]*\}))?"
)


def parse_mermaid_edges(mermaid_text: str) -> list[tuple[str, str]]:
    """Extract directed edges (src, dst) from a Mermaid flowchart DAG."""
    edges: list[tuple[str, str]] = []
    for raw in mermaid_text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("flowchart ", "graph ", "%%", "subgraph ", "end")):
            continue
        match = MERMAID_EDGE_RE.match(line)
        if match:
            edges.append((match.group(1), match.group(2)))
    if not edges:
        raise ValueError("No directed edges found in Mermaid DAG input")
    return edges


def main(argv: list[str] | None = None) -> int:
    configure_stdio_utf8()
    parser = argparse.ArgumentParser(description="Tutor Studio Course KB CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    init_p = sub.add_parser("init", help="Initialize a new course directory")
    init_p.add_argument("slug", help="Course slug (lowercase letters, digits, '-' or '_')")
    init_p.add_argument("--root", type=Path, default=DEFAULT_COURSES_ROOT, help="Courses root directory")

    commit_p = sub.add_parser("commit", help="Validate and atomically commit KB items from JSON")
    commit_p.add_argument("--course", required=True, help="Course slug")
    commit_src = commit_p.add_mutually_exclusive_group(required=True)
    commit_src.add_argument("--stdin", action="store_true", help="Read JSON payload from stdin")
    commit_src.add_argument("--input", type=Path, default=None, help="Read UTF-8 JSON payload from file path")
    commit_p.add_argument("--root", type=Path, default=DEFAULT_COURSES_ROOT, help="Courses root directory")

    cand_p = sub.add_parser("candidates", help="Find top-5 BM25 duplicate candidates from JSON")
    cand_p.add_argument("--course", required=True, help="Course slug")
    cand_src = cand_p.add_mutually_exclusive_group(required=True)
    cand_src.add_argument("--stdin", action="store_true", help="Read proposed items JSON from stdin")
    cand_src.add_argument("--input", type=Path, default=None, help="Read UTF-8 JSON payload from file path")
    cand_p.add_argument("--top-k", type=int, default=5, help="Max candidates per item")
    cand_p.add_argument("--root", type=Path, default=DEFAULT_COURSES_ROOT, help="Courses root directory")

    show_p = sub.add_parser("show", help="Inspect KB summary or a specific concept")
    show_p.add_argument("--course", required=True, help="Course slug")
    show_p.add_argument("--concept", default=None, help="Concept ID to inspect")
    show_p.add_argument("--root", type=Path, default=DEFAULT_COURSES_ROOT, help="Courses root directory")

    search_p = sub.add_parser("search", help="Search Course KB via bilingual BM25")
    search_p.add_argument("--course", required=True, help="Course slug")
    search_p.add_argument("--query", required=True, help="Search query")
    search_p.add_argument("--limit", type=int, default=5, help="Max results")
    search_p.add_argument("--root", type=Path, default=DEFAULT_COURSES_ROOT, help="Courses root directory")

    dag_p = sub.add_parser("validate-dag", help="Validate acyclicity of Course KB or Mermaid DAG")
    dag_p.add_argument("--course", required=True, help="Course slug")
    dag_src = dag_p.add_mutually_exclusive_group(required=False)
    dag_src.add_argument("--stdin", action="store_true", help="Read Mermaid flowchart DAG from stdin")
    dag_src.add_argument("--input", type=Path, default=None, help="Read UTF-8 Mermaid flowchart DAG from file path")
    dag_p.add_argument("--root", type=Path, default=DEFAULT_COURSES_ROOT, help="Courses root directory")

    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            course_dir = init_course(args.slug, courses_root=args.root)
            print(json.dumps({"ok": True, "course_slug": args.slug, "course_dir": str(course_dir)}))
            return 0
        course_dir = resolve_course_dir(args.root, args.course)
        if args.command == "commit":
            payload = json.loads(read_cli_text(use_stdin=args.stdin, input_path=args.input))
            print(json.dumps(commit_kb(course_dir, payload)))
            return 0
        if args.command == "candidates":
            proposed = json.loads(read_cli_text(use_stdin=args.stdin, input_path=args.input))
            print(json.dumps(find_candidates(course_dir, proposed, top_k=args.top_k)))
            return 0
        if args.command == "show":
            print(json.dumps(show_kb(course_dir, concept_id=args.concept)))
            return 0
        if args.command == "search":
            print(json.dumps(search_kb(course_dir, args.query, limit=args.limit)))
            return 0
        if args.command == "validate-dag":
            if args.stdin or args.input is not None:
                edges = parse_mermaid_edges(read_cli_text(use_stdin=args.stdin, input_path=args.input))
            else:
                with course_lock(course_dir, exclusive=False):
                    data = load_kb(course_dir)
                edges = _concept_dag_edges(data["concepts"])
            res = validate_dag_edges(edges)
            print(json.dumps(res))
            return 0 if res["ok"] else 1
    except (ValueError, FileExistsError, FileNotFoundError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

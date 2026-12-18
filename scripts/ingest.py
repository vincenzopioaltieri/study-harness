"""Course source ingestion, single-pass PDF triage, chunking, rendering, and reporting CLI."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb  # noqa: E402

POPPLER_TOOLS = ("pdfinfo", "pdftotext", "pdftoppm", "pdfimages")
AUTHORITY_DIRS = (
    ("professor", "professor"),
    ("exams", "professor_exam"),
    ("external", "external"),
)
SUPPORTED_EXTENSIONS = {
    ".pdf": "pdf",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".md": "markdown",
    ".txt": "markdown",
    ".tex": "markdown",
}
CID_RE = re.compile(r"\(cid:\d+\)")
PAGES_RE = re.compile(r"^Pages:\s*(\d+)\s*$", re.M)
ENCRYPTED_RE = re.compile(r"^Encrypted:\s*yes\b", re.M | re.I)


def _windows_poppler_dirs() -> list[Path]:
    candidates: list[Path] = []
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        winget_pkgs = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
        if winget_pkgs.is_dir():
            for pkg in sorted(winget_pkgs.glob("*Poppler*"), reverse=True):
                candidates.extend(sorted(pkg.glob("**/Library/bin"), reverse=True))
                candidates.extend(sorted(pkg.glob("**/bin"), reverse=True))
    home = Path.home()
    candidates.append(home / "scoop" / "apps" / "poppler" / "current" / "Library" / "bin")
    candidates.append(home / "scoop" / "apps" / "poppler" / "current" / "bin")
    candidates.append(Path("C:/ProgramData/chocolatey/bin"))
    for prog_env in ("ProgramFiles", "ProgramFiles(x86)"):
        prog = os.environ.get(prog_env)
        if prog:
            poppler_root = Path(prog) / "poppler"
            if poppler_root.is_dir():
                candidates.extend(sorted(poppler_root.glob("**/bin"), reverse=True))
    return [d for d in candidates if d.is_dir()]


def _resolve_poppler_tool(name: str) -> str | None:
    """Resolve a Poppler CLI binary via POPPLER_PATH, PATH, or standard Windows install locations."""
    env_dir = os.environ.get("POPPLER_PATH") or os.environ.get("POPPLER_BIN")
    if env_dir:
        found = shutil.which(name, path=env_dir)
        if found:
            return found
    found = shutil.which(name)
    if found or os.name != "nt":
        return found
    for directory in _windows_poppler_dirs():
        found = shutil.which(name, path=str(directory))
        if found:
            return found
    return None


def _poppler_cmd(name: str) -> str:
    return _resolve_poppler_tool(name) or name


def check_environment(
    which: Callable[[str], str | None] = _resolve_poppler_tool,
    py_version: tuple[int, ...] | None = None,
    has_yaml: bool | None = None,
) -> dict[str, object]:
    """Verify Python >= 3.12, PyYAML, and system Poppler CLI dependencies."""
    version = tuple(py_version if py_version is not None else sys.version_info[:3])
    yaml_ok = has_yaml if has_yaml is not None else (importlib.util.find_spec("yaml") is not None)
    tools = {name: which(name) for name in POPPLER_TOOLS}

    missing: list[str] = []
    if version[:2] < (3, 12):
        missing.append("python>=3.12")
    if not yaml_ok:
        missing.append("pyyaml")
    for name, resolved in tools.items():
        if not resolved:
            missing.append(name)

    return {
        "ok": len(missing) == 0,
        "python": ".".join(str(part) for part in version[:3]),
        "yaml": yaml_ok,
        "tools": tools,
        "missing": missing,
    }


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def _make_issue_id(source_id: str, page: int | None, issue_type: str, details: str) -> str:
    key = f"{source_id}|{page}|{issue_type}|{details}".encode("utf-8")
    return "iss_" + hashlib.sha256(key).hexdigest()[:12]


def _append_unique_issue(
    issues: list[dict[str, Any]],
    *,
    source_id: str,
    rel_path: str,
    page: int | None,
    issue_type: str,
    severity: str,
    details: str,
) -> None:
    issue_id = _make_issue_id(source_id, page, issue_type, details)
    if any(existing.get("issue_id") == issue_id for existing in issues):
        return
    issues.append(
        {
            "issue_id": issue_id,
            "source_id": source_id,
            "rel_path": rel_path,
            "page": page,
            "issue_type": issue_type,
            "severity": severity,
            "details": details,
            "resolved": False,
            "created_at": _now_iso(),
        }
    )


def _inspect_image(path: Path) -> tuple[int, int]:
    """Validate PNG/JPEG magic bytes and extract (width, height)."""
    data = path.read_bytes()
    if path.suffix.lower() == ".png":
        if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
            raise ValueError("Invalid PNG header")
        width, height = struct.unpack(">II", data[16:24])
        if width <= 0 or height <= 0:
            raise ValueError("Invalid PNG dimensions")
        return width, height

    # JPEG inspection via SOF markers
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        raise ValueError("Invalid JPEG header")
    idx = 2
    while idx + 3 < len(data):
        if data[idx] != 0xFF:
            raise ValueError("Corrupt JPEG marker stream")
        marker = data[idx + 1]
        if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
            idx += 2
            continue
        seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
        if seg_len < 2 or idx + 2 + seg_len > len(data):
            raise ValueError("Truncated JPEG segment")
        if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
            if seg_len < 7:
                raise ValueError("Invalid JPEG SOF segment")
            height, width = struct.unpack(">HH", data[idx + 5 : idx + 9])
            if width <= 0 or height <= 0:
                raise ValueError("Invalid JPEG dimensions")
            return width, height
        idx += 2 + seg_len
    raise ValueError("Missing JPEG SOF dimensions")


def _garble_ratio(text: str) -> float:
    if not text:
        return 0.0
    bad_chars = sum(1 for ch in text if ch == "\ufffd" or 0xE000 <= ord(ch) <= 0xF8FF)
    cid_hits = sum(len(m.group(0)) for m in CID_RE.finditer(text))
    return round((bad_chars + cid_hits) / max(1, len(text)), 4)


def _triage_pdf(path: Path) -> tuple[int, dict[str, dict[str, Any]]]:
    """Run 3-call Poppler inspection (`pdfinfo`, `pdftotext`, `pdfimages -list`) once per PDF."""
    info_proc = subprocess.run(
        [_poppler_cmd("pdfinfo"), str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if info_proc.returncode != 0:
        raise ValueError(f"pdfinfo failed: {info_proc.stderr.strip() or 'corrupt PDF'}")
    if ENCRYPTED_RE.search(info_proc.stdout):
        raise ValueError("Encrypted PDF is not supported")
    pages_match = PAGES_RE.search(info_proc.stdout)
    if not pages_match:
        raise ValueError("Could not read page count from pdfinfo")
    page_count = int(pages_match.group(1))
    if page_count <= 0:
        raise ValueError("PDF has zero pages")

    text_proc = subprocess.run(
        [_poppler_cmd("pdftotext"), str(path), "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if text_proc.returncode != 0:
        raise ValueError(f"pdftotext failed: {text_proc.stderr.strip() or 'text extraction failed'}")
    raw_pages = text_proc.stdout.split("\f")
    page_texts = [raw_pages[i] if i < len(raw_pages) else "" for i in range(page_count)]

    img_proc = subprocess.run(
        [_poppler_cmd("pdfimages"), "-list", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if img_proc.returncode != 0:
        raise ValueError(f"pdfimages failed: {img_proc.stderr.strip() or 'image listing failed'}")
    image_counts: dict[int, int] = {}
    saw_separator = False
    for line in img_proc.stdout.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("---"):
            saw_separator = True
            continue
        if not saw_separator:
            continue
        first_col = stripped.split()[0]
        if first_col.isdigit():
            pno = int(first_col)
            image_counts[pno] = image_counts.get(pno, 0) + 1

    pages: dict[str, dict[str, Any]] = {}
    for pno in range(1, page_count + 1):
        txt = page_texts[pno - 1]
        char_count = len(txt.strip())
        img_count = image_counts.get(pno, 0)
        garble = _garble_ratio(txt)
        if char_count < 30 and img_count == 0:
            triage = "blank_or_cover"
            status = "skipped_blank"
        elif img_count > 0 or char_count < 80 or garble > 0.05:
            triage = "visual_or_math_heavy"
            status = "pending"
        else:
            triage = "digital_text_clean"
            status = "pending"
        pages[str(pno)] = {
            "triage": triage,
            "char_count": char_count,
            "image_count": img_count,
            "garble_ratio": garble,
            "status": status,
        }
    return page_count, pages


def scan_course(course_dir: Path) -> dict[str, Any]:
    """Scan read-only sources/, deduplicate by SHA-256, and triage PDFs/images/Markdown."""
    manifest_path = course_dir / "kb" / "ingest_manifest.json"
    with kb.course_lock(course_dir, exclusive=True):
        if manifest_path.exists():
            manifest = kb.read_json(manifest_path)
        else:
            manifest = {"schema_version": kb.SCHEMA_VERSION, "sources": {}, "issues": []}

        sources: dict[str, Any] = dict(manifest.get("sources") or {})
        issues: list[dict[str, Any]] = list(manifest.get("issues") or [])
        seen_hashes: dict[str, str] = {}
        for sid, rec in sources.items():
            sha = rec.get("sha256")
            if isinstance(sha, str):
                seen_hashes[sha] = sid

        for folder, authority in AUTHORITY_DIRS:
            base = course_dir / "sources" / folder
            if not base.exists():
                continue
            for file_path in sorted(p for p in base.rglob("*") if p.is_file()):
                file_type = SUPPORTED_EXTENSIONS.get(file_path.suffix.lower())
                if not file_type:
                    continue
                rel_path = file_path.relative_to(course_dir).as_posix()
                sha256 = _sha256_file(file_path)
                source_id = f"src_{sha256[:12]}"

                if sha256 in seen_hashes:
                    existing = sources[seen_hashes[sha256]]
                    if existing.get("rel_path") != rel_path:
                        dups = existing.setdefault("duplicate_paths", [])
                        if rel_path not in dups:
                            dups.append(rel_path)
                        _append_unique_issue(
                            issues,
                            source_id=seen_hashes[sha256],
                            rel_path=rel_path,
                            page=None,
                            issue_type="duplicate_source_skipped",
                            severity="info",
                            details=f"Duplicate SHA-256 of {existing['rel_path']}; skipped extraction.",
                        )
                    continue

                seen_hashes[sha256] = source_id
                entry: dict[str, Any] = {
                    "rel_path": rel_path,
                    "sha256": sha256,
                    "file_type": file_type,
                    "authority": authority,
                    "duplicate_paths": [],
                    "chunks_completed": [],
                    "status": "pending",
                }
                try:
                    if file_type == "pdf":
                        page_count, pages = _triage_pdf(file_path)
                        entry["page_count"] = page_count
                        entry["pages"] = pages
                        if all(p["status"] == "skipped_blank" for p in pages.values()):
                            entry["status"] = "completed"
                    elif file_type == "image":
                        width, height = _inspect_image(file_path)
                        entry["width"] = width
                        entry["height"] = height
                    else:
                        text = file_path.read_text(encoding="utf-8-sig")
                        entry["line_count"] = len(text.splitlines())
                        entry["word_count"] = len(text.split())
                except (ValueError, UnicodeDecodeError) as exc:
                    entry["status"] = "corrupt"
                    _append_unique_issue(
                        issues,
                        source_id=source_id,
                        rel_path=rel_path,
                        page=None,
                        issue_type="corrupt_file",
                        severity="error",
                        details=str(exc),
                    )
                sources[source_id] = entry

        updated = {
            "schema_version": kb.SCHEMA_VERSION,
            "sources": sources,
            "issues": issues,
        }
        kb.atomic_write_json(manifest_path, updated)
        return updated


def parse_page_range(spec: str) -> tuple[int, int]:
    """Parse 'A-B' or single 'A' 1-based page range string."""
    cleaned = spec.strip()
    if "-" in cleaned:
        parts = cleaned.split("-", 1)
        if not (parts[0].isdigit() and parts[1].isdigit()):
            raise ValueError(f"Invalid page range: {spec!r}")
        start, end = int(parts[0]), int(parts[1])
    elif cleaned.isdigit():
        start = end = int(cleaned)
    else:
        raise ValueError(f"Invalid page range: {spec!r}")
    if start <= 0 or end < start:
        raise ValueError(f"Invalid page range bounds: {spec!r}")
    return start, end


def _split_balanced(items: list[Any], max_size: int) -> list[list[Any]]:
    if not items:
        return []
    count = math.ceil(len(items) / max_size)
    base, rem = divmod(len(items), count)
    chunks: list[list[Any]] = []
    idx = 0
    for i in range(count):
        size = base + (1 if i < rem else 0)
        chunks.append(items[idx : idx + size])
        idx += size
    return chunks


def _chunk_id(seed: str) -> str:
    return "chk_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


def _split_markdown_sections(text: str) -> list[tuple[int, int, str]]:
    """Split Markdown/TeX text on top-level # / ## headings outside code and $$ blocks."""
    lines = text.splitlines(keepends=True)
    sections: list[tuple[int, int, str]] = []
    cur_lines: list[str] = []
    cur_start = 1
    in_code = False
    in_math = False

    for line_no, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
        elif stripped == "$$" and not in_code:
            in_math = not in_math
        elif not in_code and not in_math and (line.startswith("# ") or line.startswith("## ")):
            if cur_lines:
                sections.append((cur_start, line_no - 1, "".join(cur_lines)))
                cur_lines = []
                cur_start = line_no
        cur_lines.append(line)

    if cur_lines:
        sections.append((cur_start, len(lines), "".join(cur_lines)))
    return sections


def _plan_markdown_chunks(source_id: str, entry: dict[str, Any], course_dir: Path) -> list[dict[str, Any]]:
    text = (course_dir / entry["rel_path"]).read_text(encoding="utf-8-sig")
    sections = _split_markdown_sections(text)
    completed = set(entry.get("chunks_completed") or [])
    chunks: list[dict[str, Any]] = []

    buf_text: list[str] = []
    buf_start = 1
    buf_end = 1
    buf_words = 0

    def flush() -> None:
        if not buf_text:
            return
        cid = _chunk_id(f"{source_id}:{buf_start}-{buf_end}")
        if cid not in completed:
            chunks.append(
                {
                    "chunk_id": cid,
                    "source_id": source_id,
                    "rel_path": entry["rel_path"],
                    "file_type": "markdown",
                    "authority": entry["authority"],
                    "line_start": buf_start,
                    "line_end": buf_end,
                    "word_count": buf_words,
                    "text": "".join(buf_text),
                }
            )

    for sec_start, sec_end, sec_text in sections:
        sec_words = len(sec_text.split())
        if buf_text and buf_words + sec_words > 4000 and buf_words >= 2500:
            flush()
            buf_text = []
            buf_words = 0
        elif buf_text and buf_words + sec_words > 4000:
            flush()
            buf_text = []
            buf_words = 0
        if not buf_text:
            buf_start = sec_start
        buf_text.append(sec_text)
        buf_end = sec_end
        buf_words += sec_words

    flush()
    return chunks


def plan_chunks(
    course_dir: Path,
    source_id: str | None = None,
    page_range: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Build bounded pending extraction chunks from kb/ingest_manifest.json."""
    manifest_path = course_dir / "kb" / "ingest_manifest.json"
    with kb.course_lock(course_dir, exclusive=False):
        manifest = kb.read_json(manifest_path)

    chunks: list[dict[str, Any]] = []
    image_groups: dict[tuple[str, str], list[tuple[str, dict[str, Any]]]] = {}

    for sid, entry in sorted((manifest.get("sources") or {}).items()):
        if source_id and sid != source_id:
            continue
        if entry.get("status") in ("corrupt", "completed"):
            continue

        completed = set(entry.get("chunks_completed") or [])
        ftype = entry.get("file_type")

        if ftype == "pdf":
            pages_map: dict[str, dict[str, Any]] = entry.get("pages") or {}
            ordered_pages = sorted((int(k), v) for k, v in pages_map.items())
            runs: list[tuple[str, list[int]]] = []
            for pno, pinfo in ordered_pages:
                if page_range and not (page_range[0] <= pno <= page_range[1]):
                    continue
                if pinfo.get("status") != "pending":
                    continue
                triage = str(pinfo.get("triage"))
                if runs and runs[-1][0] == triage and runs[-1][1][-1] == pno - 1:
                    runs[-1][1].append(pno)
                else:
                    runs.append((triage, [pno]))

            for triage, page_list in runs:
                max_pages = 5 if triage == "visual_or_math_heavy" else 10
                for sub_pages in _split_balanced(page_list, max_pages):
                    cid = _chunk_id(f"{sid}:{sub_pages[0]}-{sub_pages[-1]}")
                    if cid in completed:
                        continue
                    chunks.append(
                        {
                            "chunk_id": cid,
                            "source_id": sid,
                            "rel_path": entry["rel_path"],
                            "file_type": "pdf",
                            "authority": entry["authority"],
                            "triage": triage,
                            "pages": sub_pages,
                        }
                    )
        elif ftype == "markdown":
            chunks.extend(_plan_markdown_chunks(sid, entry, course_dir))
        elif ftype == "image":
            folder = str(Path(entry["rel_path"]).parent.as_posix())
            image_groups.setdefault((entry["authority"], folder), []).append((sid, entry))

    for (authority, folder), items in sorted(image_groups.items()):
        items.sort(key=lambda pair: pair[1]["rel_path"])
        for batch in _split_balanced(items, 5):
            batch_ids = [sid for sid, _ in batch]
            cid = _chunk_id(f"{folder}:{'+'.join(batch_ids)}")
            if any(cid in (entry.get("chunks_completed") or []) for _, entry in batch):
                continue
            chunks.append(
                {
                    "chunk_id": cid,
                    "source_id": batch_ids[0],
                    "sources": [
                        {
                            "source_id": sid,
                            "rel_path": entry["rel_path"],
                            "width": entry.get("width"),
                            "height": entry.get("height"),
                        }
                        for sid, entry in batch
                    ],
                    "file_type": "image",
                    "authority": authority,
                }
            )

    return {"ok": True, "chunk_count": len(chunks), "chunks": chunks}


def render_pages(
    course_dir: Path,
    source_id: str,
    start_page: int,
    end_page: int,
    dpi: int = 150,
) -> list[str]:
    """Render requested PDF pages via pdftoppm into .cache/pages/<sha12>/page-NNNN.png."""
    if not (72 <= dpi <= 400):
        raise ValueError(f"DPI out of bounds [72, 400]: {dpi}")
    manifest = kb.read_json(course_dir / "kb" / "ingest_manifest.json")
    entry = (manifest.get("sources") or {}).get(source_id)
    if not entry:
        raise ValueError(f"Unknown source_id: {source_id!r}")
    if entry.get("file_type") != "pdf":
        raise ValueError(f"Source {source_id!r} is not a PDF")
    page_count = int(entry.get("page_count") or 0)
    if start_page < 1 or end_page < start_page or end_page > page_count:
        raise ValueError(f"Page range {start_page}-{end_page} out of bounds [1, {page_count}]")

    cache_dir = course_dir / ".cache" / "pages" / entry["sha256"][:12]
    cache_dir.mkdir(parents=True, exist_ok=True)
    run_tag = f"raw_dpi{dpi}_{uuid.uuid4().hex[:8]}"
    prefix = cache_dir / run_tag

    pdf_path = course_dir / entry["rel_path"]
    rendered: list[str] = []
    try:
        proc = subprocess.run(
            [
                _poppler_cmd("pdftoppm"),
                "-png",
                "-r",
                str(dpi),
                "-f",
                str(start_page),
                "-l",
                str(end_page),
                str(pdf_path),
                str(prefix),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"pdftoppm failed: {proc.stderr.strip()}")

        for raw_file in sorted(cache_dir.glob(f"{run_tag}-*.png")):
            suffix = raw_file.stem.rsplit("-", 1)[-1]
            if not suffix.isdigit():
                continue
            pno = int(suffix)
            target = cache_dir / f"page-{pno:04d}.png"
            kb._replace_atomic(raw_file, target)
            rendered.append(str(target))
    finally:
        for leftover in cache_dir.glob(f"{run_tag}-*.png"):
            leftover.unlink(missing_ok=True)
    if len(rendered) != (end_page - start_page + 1):
        raise RuntimeError(f"Expected {end_page - start_page + 1} rendered pages, got {len(rendered)}")
    return rendered


def build_report(course_dir: Path) -> dict[str, Any]:
    """Assert 100% page coverage on completed PDFs and format Markdown Anomaly Report."""
    with kb.course_lock(course_dir, exclusive=False):
        manifest = kb.read_json(course_dir / "kb" / "ingest_manifest.json")

    sources = manifest.get("sources") or {}
    issues = manifest.get("issues") or []
    issue_pages = {
        (iss.get("source_id"), int(iss["page"]))
        for iss in issues
        if iss.get("source_id") and isinstance(iss.get("page"), int)
    }

    uncovered: list[dict[str, Any]] = []
    completed_count = 0
    pending_count = 0
    for sid, entry in sorted(sources.items()):
        status = entry.get("status")
        if status == "completed":
            completed_count += 1
            if entry.get("file_type") == "pdf":
                pages_map = entry.get("pages") or {}
                for pno in range(1, int(entry.get("page_count") or 0) + 1):
                    pinfo = pages_map.get(str(pno)) or {}
                    pstatus = pinfo.get("status")
                    if pstatus not in {"extracted", "skipped_blank"} and (sid, pno) not in issue_pages:
                        uncovered.append({"source_id": sid, "rel_path": entry["rel_path"], "page": pno})
        elif status == "pending":
            pending_count += 1

    coverage_ok = len(uncovered) == 0
    lines = [
        "# Ingestion Anomaly Report",
        "",
        f"- **Sources**: {len(sources)} total ({completed_count} completed, {pending_count} pending)",
        f"- **100% Page Coverage (completed PDFs)**: {'PASS' if coverage_ok else f'FAIL ({len(uncovered)} uncovered)'}",
        f"- **Logged Issues**: {len(issues)}",
        "",
    ]
    if uncovered:
        lines.append("## Uncovered Pages")
        for item in uncovered:
            lines.append(f"- `{item['rel_path']}` ({item['source_id']}) page {item['page']}")
        lines.append("")
    if issues:
        lines.append("## Issues")
        for iss in issues:
            page_txt = f" p.{iss['page']}" if iss.get("page") else ""
            lines.append(
                f"- **[{iss.get('severity', 'warning').upper()}] `{iss['issue_type']}`** "
                f"`{iss['rel_path']}`{page_txt}: {iss['details']}"
            )
    else:
        lines.append("No ingestion anomalies detected.")

    return {
        "ok": coverage_ok,
        "coverage_ok": coverage_ok,
        "uncovered_pages": uncovered,
        "issue_count": len(issues),
        "issues": issues,
        "markdown": "\n".join(lines) + "\n",
    }


def main(argv: list[str] | None = None) -> int:
    kb.configure_stdio_utf8()
    parser = argparse.ArgumentParser(description="Tutor Studio ingestion CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Verify Python, PyYAML, and Poppler tools")

    scan_p = sub.add_parser("scan", help="Scan sources/ and triage PDFs/images/Markdown")
    scan_p.add_argument("--course", required=True, help="Course slug")
    scan_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    plan_p = sub.add_parser("plan", help="Emit bounded pending extraction chunks")
    plan_p.add_argument("--course", required=True, help="Course slug")
    plan_p.add_argument("--source", default=None, help="Filter by source_id")
    plan_p.add_argument("--pages", default=None, help="Filter PDF page range A-B")
    plan_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    render_p = sub.add_parser("render", help="Render PDF pages to PNG cache")
    render_p.add_argument("--course", required=True, help="Course slug")
    render_p.add_argument("--source", required=True, help="PDF source_id")
    render_p.add_argument("--pages", required=True, help="Page range A-B")
    render_p.add_argument("--dpi", type=int, default=150, help="Render resolution (default 150)")
    render_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    report_p = sub.add_parser("report", help="Verify page coverage and output Anomaly Report")
    report_p.add_argument("--course", required=True, help="Course slug")
    report_p.add_argument("--markdown", action="store_true", help="Print Markdown Anomaly Report")
    report_p.add_argument("--root", type=Path, default=kb.DEFAULT_COURSES_ROOT, help="Courses root directory")

    args = parser.parse_args(argv)
    if args.command == "doctor":
        report = check_environment()
        print(json.dumps(report, indent=2))
        return 0 if report["ok"] else 1
    if args.command in ("scan", "plan", "render", "report"):
        try:
            course_dir = kb.resolve_course_dir(args.root, args.course)
            if args.command == "scan":
                manifest = scan_course(course_dir)
                print(
                    json.dumps(
                        {
                            "ok": True,
                            "course": args.course,
                            "sources": len(manifest["sources"]),
                            "issues": len(manifest["issues"]),
                        }
                    )
                )
                return 0
            if args.command == "plan":
                prange = parse_page_range(args.pages) if args.pages else None
                print(json.dumps(plan_chunks(course_dir, source_id=args.source, page_range=prange)))
                return 0
            if args.command == "render":
                start_p, end_p = parse_page_range(args.pages)
                paths = render_pages(course_dir, args.source, start_p, end_p, dpi=args.dpi)
                print(json.dumps({"ok": True, "source_id": args.source, "dpi": args.dpi, "rendered": paths}))
                return 0
            rep = build_report(course_dir)
            if args.markdown:
                print(rep["markdown"], end="")
            else:
                print(json.dumps(rep))
            return 0 if rep["coverage_ok"] else 1
        except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
            return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

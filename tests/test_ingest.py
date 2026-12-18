"""Unit tests for scripts/ingest.py."""

import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def _make_png(width: int = 2, height: int = 2) -> bytes:
    """Build a minimal valid RGB PNG file using stdlib zlib/struct."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_rows = b"".join(b"\x00" + (b"\xff\x00\x00" * width) for _ in range(height))
    idat = zlib.compress(raw_rows)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _build_pdf(pages_spec: list[dict[str, object]]) -> bytes:
    """Build a minimal valid multi-page PDF with text and/or embedded image XObjects."""
    objects: list[bytes] = [b"", b""]  # 1: Catalog, 2: Pages
    page_ids: list[int] = []

    font_id = len(objects) + 1
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    for spec in pages_spec:
        content_parts: list[str] = []
        xobj_entries: list[str] = []
        text = spec.get("text")
        if isinstance(text, str) and text:
            escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            content_parts.append(f"BT /F1 12 Tf 50 720 Td ({escaped}) Tj ET")

        if spec.get("image"):
            img_id = len(objects) + 1
            img_stream = b"\xff\x00\x00\x00\xff\x00\x00\x00\xff\xff\xff\x00"
            img_obj = (
                f"<< /Type /XObject /Subtype /Image /Width 2 /Height 2 "
                f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length {len(img_stream)} >>\nstream\n".encode("ascii")
                + img_stream
                + b"\nendstream"
            )
            objects.append(img_obj)
            xobj_entries.append(f"/Im1 {img_id} 0 R")
            content_parts.append("q 100 0 0 100 50 500 cm /Im1 Do Q")

        stream_bytes = "\n".join(content_parts).encode("latin-1")
        content_id = len(objects) + 1
        objects.append(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )

        xobj_dict = f" /XObject << {' '.join(xobj_entries)} >>" if xobj_entries else ""
        page_id = len(objects) + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >>{xobj_dict} >> "
            f"/Contents {content_id} 0 R >>".encode("ascii")
        )
        page_ids.append(page_id)

    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


class DoctorPreflightTests(unittest.TestCase):
    def test_doctor_cli_succeeds_in_healthy_environment(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "ingest.py"), "doctor"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["yaml"])
        self.assertEqual(payload["missing"], [])
        for tool in ("pdfinfo", "pdftotext", "pdftoppm", "pdfimages"):
            self.assertTrue(payload["tools"][tool], f"Missing {tool}")

    def test_check_environment_reports_missing_poppler_tool(self) -> None:
        import ingest

        fake_which = lambda name: None if name == "pdftoppm" else f"/usr/bin/{name}"
        report = ingest.check_environment(which=fake_which, py_version=(3, 12, 3), has_yaml=True)
        self.assertFalse(report["ok"])
        self.assertIn("pdftoppm", report["missing"])
        self.assertIsNone(report["tools"]["pdftoppm"])

    def test_check_environment_rejects_old_python_and_missing_yaml(self) -> None:
        import ingest

        report = ingest.check_environment(
            which=lambda name: f"/usr/bin/{name}",
            py_version=(3, 11, 9),
            has_yaml=False,
        )
        self.assertFalse(report["ok"])
        self.assertIn("python>=3.12", report["missing"])
        self.assertIn("pyyaml", report["missing"])

    def test_resolve_poppler_tool_honors_poppler_path_env(self) -> None:
        import ingest
        import os

        with tempfile.TemporaryDirectory() as tmp:
            fake_bin_dir = Path(tmp)
            exe_name = "pdfinfo.exe" if os.name == "nt" else "pdfinfo"
            fake_exe = fake_bin_dir / exe_name
            fake_exe.write_text("#!/bin/sh\n", encoding="utf-8")
            if os.name != "nt":
                fake_exe.chmod(0o755)
            with mock.patch.dict(os.environ, {"POPPLER_PATH": str(fake_bin_dir)}):
                resolved = ingest._resolve_poppler_tool("pdfinfo")
            self.assertIsNotNone(resolved)
            self.assertEqual(Path(resolved).resolve(), fake_exe.resolve())


class ScanAndTriageTests(unittest.TestCase):
    def test_scan_dedup_authority_single_pass_pdf_triage_and_corrupt_detection(self) -> None:
        import ingest
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("demo", courses_root=courses_root)

            pdf_bytes = _build_pdf([
                {"text": ""},
                {"text": "Condition number kappa(A) measures sensitivity of linear systems Ax=b to perturbations in the right-hand side and matrix."},
                {"text": "Figure 1", "image": True},
            ])
            prof_pdf = course_dir / "sources" / "professor" / "lecture1.pdf"
            prof_pdf.write_bytes(pdf_bytes)
            (course_dir / "sources" / "external" / "lecture1_copy.pdf").write_bytes(pdf_bytes)
            (course_dir / "sources" / "exams" / "broken.pdf").write_bytes(b"NOT_A_PDF")
            (course_dir / "sources" / "professor" / "board.png").write_bytes(_make_png(4, 3))
            (course_dir / "sources" / "professor" / "bad.png").write_bytes(b"\x89PNGcorrupt")
            (course_dir / "sources" / "external" / "notes.md").write_text("# Norms\n\nSubmultiplicative norm.\n", encoding="utf-8")

            real_run = subprocess.run
            with mock.patch("ingest.subprocess.run", wraps=real_run) as run_spy:
                manifest = ingest.scan_course(course_dir)

            # Exactly 3 Poppler calls per valid PDF (+ at most 1 failed pdfinfo for broken.pdf)
            pdf_calls = [
                c for c in run_spy.call_args_list
                if "lecture1.pdf" in " ".join(map(str, c.args[0]))
            ]
            self.assertEqual(len(pdf_calls), 3)

            sources = manifest["sources"]
            # lecture1.pdf and lecture1_copy.pdf share SHA-256 -> 1 source entry with duplicate_paths
            pdf_entries = [s for s in sources.values() if s["rel_path"] == "sources/professor/lecture1.pdf"]
            self.assertEqual(len(pdf_entries), 1)
            entry = pdf_entries[0]
            self.assertEqual(entry["authority"], "professor")
            self.assertEqual(entry["page_count"], 3)
            self.assertEqual(entry["duplicate_paths"], ["sources/external/lecture1_copy.pdf"])
            self.assertEqual(entry["pages"]["1"]["triage"], "blank_or_cover")
            self.assertEqual(entry["pages"]["1"]["status"], "skipped_blank")
            self.assertEqual(entry["pages"]["2"]["triage"], "digital_text_clean")
            self.assertEqual(entry["pages"]["2"]["status"], "pending")
            self.assertEqual(entry["pages"]["3"]["triage"], "visual_or_math_heavy")
            self.assertGreaterEqual(entry["pages"]["3"]["image_count"], 1)

            issue_types = [iss["issue_type"] for iss in manifest["issues"]]
            self.assertIn("duplicate_source_skipped", issue_types)
            self.assertEqual(issue_types.count("corrupt_file"), 2)

            # Re-scanning with preserved extracted state keeps existing page progress & chunks
            entry["pages"]["2"]["status"] = "extracted"
            entry["chunks_completed"] = ["chk_001"]
            kb.atomic_write_json(course_dir / "kb" / "ingest_manifest.json", manifest)

            manifest2 = ingest.scan_course(course_dir)
            entry2 = next(s for s in manifest2["sources"].values() if s["rel_path"] == "sources/professor/lecture1.pdf")
            self.assertEqual(entry2["pages"]["2"]["status"], "extracted")
            self.assertEqual(entry2["chunks_completed"], ["chk_001"])


class ChunkPlanningTests(unittest.TestCase):
    def test_plan_pdf_chunks_filtering_and_skipping_completed(self) -> None:
        import ingest
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("demo", courses_root=courses_root)

            # 12 clean text pages -> splits into 6 + 6; 6 visual pages -> splits into 3 + 3
            pages = [
                {"text": f"Page {i}: " + ("eigenvalues and conditioning bounds in linear algebra " * 4)}
                for i in range(1, 13)
            ] + [
                {"text": f"Fig {i}", "image": True}
                for i in range(13, 19)
            ]
            pdf_path = course_dir / "sources" / "professor" / "deck.pdf"
            pdf_path.write_bytes(_build_pdf(pages))

            manifest = ingest.scan_course(course_dir)
            src_id = next(iter(manifest["sources"]))

            plan = ingest.plan_chunks(course_dir)
            pdf_chunks = [c for c in plan["chunks"] if c["source_id"] == src_id]
            clean_chunks = [c for c in pdf_chunks if c["triage"] == "digital_text_clean"]
            visual_chunks = [c for c in pdf_chunks if c["triage"] == "visual_or_math_heavy"]

            self.assertEqual([len(c["pages"]) for c in clean_chunks], [6, 6])
            self.assertEqual([len(c["pages"]) for c in visual_chunks], [3, 3])

            # Filter by --pages 4-15 via CLI
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "ingest.py"),
                    "plan",
                    "--course",
                    "demo",
                    "--source",
                    src_id,
                    "--pages",
                    "4-15",
                    "--root",
                    str(courses_root),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            filtered = json.loads(proc.stdout)
            all_pages = [p for c in filtered["chunks"] for p in c["pages"]]
            self.assertEqual(all_pages, list(range(4, 16)))

            # Mark first clean chunk completed -> omitted on next plan
            first_chunk_id = clean_chunks[0]["chunk_id"]
            manifest["sources"][src_id]["chunks_completed"].append(first_chunk_id)
            kb.atomic_write_json(course_dir / "kb" / "ingest_manifest.json", manifest)
            plan_after = ingest.plan_chunks(course_dir)
            self.assertNotIn(first_chunk_id, [c["chunk_id"] for c in plan_after["chunks"]])

    def test_plan_markdown_preserves_code_and_math_and_batches_images(self) -> None:
        import ingest
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("demo", courses_root=courses_root)

            # Build Markdown with ~6500 words across 3 headings, including fenced code and $$ math
            filler = "word " * 1400
            md_text = (
                f"# Section One\n\n{filler}\n\n```python\n# fake # heading inside code\nx = 1\n```\n\n"
                f"## Section Two\n\n$$\nA x = b\n$$\n\n{filler}\n\n"
                f"## Section Three\n\n{filler}\n\n{filler}\n"
            )
            (course_dir / "sources" / "professor" / "notes.md").write_text(md_text, encoding="utf-8")

            for i in range(1, 8):
                (course_dir / "sources" / "professor" / f"board_{i:02d}.png").write_bytes(_make_png(2 + i, 2))

            ingest.scan_course(course_dir)
            plan = ingest.plan_chunks(course_dir)

            md_chunks = [c for c in plan["chunks"] if c["file_type"] == "markdown"]
            self.assertGreaterEqual(len(md_chunks), 2)
            for chunk in md_chunks:
                self.assertEqual(chunk["text"].count("```") % 2, 0)
                self.assertEqual(chunk["text"].count("$$") % 2, 0)

            img_chunks = [c for c in plan["chunks"] if c["file_type"] == "image"]
            self.assertEqual([len(c["sources"]) for c in img_chunks], [4, 3])


class RenderAndReportTests(unittest.TestCase):
    def test_render_creates_cached_pngs_and_rejects_bad_bounds(self) -> None:
        import ingest
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("demo", courses_root=courses_root)
            pdf_path = course_dir / "sources" / "professor" / "slides.pdf"
            pdf_path.write_bytes(_build_pdf([{"text": "Page 1"}, {"text": "Page 2", "image": True}, {"text": "Page 3"}]))

            manifest = ingest.scan_course(course_dir)
            src_id = next(iter(manifest["sources"]))

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "ingest.py"),
                    "render",
                    "--course",
                    "demo",
                    "--source",
                    src_id,
                    "--pages",
                    "2-3",
                    "--dpi",
                    "150",
                    "--root",
                    str(courses_root),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout)
            self.assertTrue(res["ok"])
            self.assertEqual(len(res["rendered"]), 2)
            for img_str in res["rendered"]:
                img_path = Path(img_str)
                self.assertTrue(img_path.exists())
                self.assertTrue(img_path.read_bytes().startswith(b"\x89PNG"))

            bad = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "ingest.py"),
                    "render",
                    "--course",
                    "demo",
                    "--source",
                    src_id,
                    "--pages",
                    "1-99",
                    "--root",
                    str(courses_root),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad.returncode, 0)

    def test_report_enforces_100_percent_page_coverage_and_renders_anomalies(self) -> None:
        import ingest
        import kb

        with tempfile.TemporaryDirectory() as tmp:
            courses_root = Path(tmp) / "courses"
            course_dir = kb.init_course("demo", courses_root=courses_root)
            pdf_path = course_dir / "sources" / "professor" / "slides.pdf"
            pdf_path.write_bytes(
                _build_pdf([
                    {"text": ""},  # page 1 skipped_blank
                    {"text": "Eigenvalue sensitivity and condition number derivation in numerical linear algebra."},  # page 2
                    {"text": "Fig", "image": True},  # page 3
                ])
            )

            manifest = ingest.scan_course(course_dir)
            src_id = next(iter(manifest["sources"]))

            # Mark PDF completed while page 3 is still pending and has no issue -> coverage_ok must be False
            manifest["sources"][src_id]["status"] = "completed"
            manifest["sources"][src_id]["pages"]["2"]["status"] = "extracted"
            kb.atomic_write_json(course_dir / "kb" / "ingest_manifest.json", manifest)

            fail_report = ingest.build_report(course_dir)
            self.assertFalse(fail_report["coverage_ok"])
            self.assertEqual(len(fail_report["uncovered_pages"]), 1)
            self.assertEqual(fail_report["uncovered_pages"][0]["page"], 3)

            # Record an ambiguous_math issue for page 3 -> now 100% covered
            manifest["issues"].append(
                {
                    "issue_id": "iss_deadbeef1234",
                    "source_id": src_id,
                    "rel_path": "sources/professor/slides.pdf",
                    "page": 3,
                    "issue_type": "ambiguous_math",
                    "severity": "warning",
                    "details": "Handwritten superscript clipped at margin.",
                    "resolved": False,
                    "created_at": "2026-11-23T19:30:00+01:00",
                }
            )
            kb.atomic_write_json(course_dir / "kb" / "ingest_manifest.json", manifest)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "ingest.py"),
                    "report",
                    "--course",
                    "demo",
                    "--markdown",
                    "--root",
                    str(courses_root),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("ambiguous_math", proc.stdout)
            self.assertIn("slides.pdf", proc.stdout)


if __name__ == "__main__":
    unittest.main()

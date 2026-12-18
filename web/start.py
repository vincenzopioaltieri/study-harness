#!/usr/bin/env python3
"""Cross-platform (Windows/macOS/Linux) launcher for Tutor Studio Local Web App."""

from __future__ import annotations

import argparse
import csv
import io
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "web" / "frontend"
DIST_INDEX = FRONTEND_DIR / "dist" / "index.html"
PID_DIR = ROOT / "web" / ".pids"
PID_FILE = PID_DIR / "server.pid"
HOST = "127.0.0.1"
WIN_OUR_IMAGES = frozenset({"python.exe", "uvicorn.exe", "node.exe", "cmd.exe"})
POSIX_OUR_CMD_RE = re.compile(r"\b(uvicorn|vite|npm)\b")


def _venv_bin(name: str) -> str:
    scripts_dir = ROOT / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    suffixes = (".exe", ".cmd", "") if os.name == "nt" else ("",)
    for suffix in suffixes:
        candidate = scripts_dir / f"{name}{suffix}"
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(
        f"Could not find {name!r}. Create .venv and install fastapi + uvicorn first."
    )


def _npm_cmd() -> str:
    for name in (("npm.cmd", "npm") if os.name == "nt" else ("npm",)):
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError("Could not find 'npm' in PATH to build web/frontend.")


def _is_our_process(pid: int) -> bool:
    """Verify both PID liveness and process identity before sending termination signals."""
    if pid <= 0:
        return False
    if os.name == "nt":
        proc = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        for row in csv.reader(io.StringIO(proc.stdout)):
            if len(row) >= 2 and row[1].strip() == str(pid):
                return row[0].strip().lower() in WIN_OUR_IMAGES
        return False

    try:
        os.kill(pid, 0)
    except OSError:
        return False

    proc_cmdline = Path(f"/proc/{pid}/cmdline")
    if proc_cmdline.is_file():
        try:
            cmdline = proc_cmdline.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace")
            return bool(POSIX_OUR_CMD_RE.search(cmdline))
        except OSError:
            return False

    ps_proc = subprocess.run(
        ["ps", "-p", str(pid), "-o", "args="],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if ps_proc.returncode != 0:
        return False
    return bool(POSIX_OUR_CMD_RE.search(ps_proc.stdout))


def _stop_pid(pid: int) -> None:
    if not _is_our_process(pid):
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    for _ in range(25):
        if not _is_our_process(pid):
            return
        time.sleep(0.2)
    if _is_our_process(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def _remove_pid_file_if_owned(expected_content: str) -> None:
    if not expected_content or not PID_FILE.is_file():
        return
    try:
        current = PID_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return
    if current == expected_content.strip():
        PID_FILE.unlink(missing_ok=True)


def stop_existing() -> None:
    if not PID_FILE.is_file():
        return
    for raw in PID_FILE.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if raw.isdigit():
            pid = int(raw)
            if _is_our_process(pid):
                print(f"[tutor-studio] Stopping running process (PID {pid})...")
                _stop_pid(pid)
    PID_FILE.unlink(missing_ok=True)


def _wait_for_api(host: str, port: int, proc: subprocess.Popen[bytes]) -> bool:
    url = f"http://{host}:{port}/api/health"
    for _ in range(40):
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(url, timeout=0.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.25)
    return False


def _needs_frontend_build() -> bool:
    if not DIST_INDEX.is_file():
        return True
    dist_mtime = DIST_INDEX.stat().st_mtime
    index_html = FRONTEND_DIR / "index.html"
    if index_html.is_file() and index_html.stat().st_mtime > dist_mtime:
        return True
    src_dir = FRONTEND_DIR / "src"
    if src_dir.is_dir():
        for p in src_dir.rglob("*"):
            if p.is_file() and p.stat().st_mtime > dist_mtime:
                return True
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tutor Studio cross-platform local web launcher")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dev", action="store_true", help="Run FastAPI (--reload) + Vite HMR dev server")
    group.add_argument("--stop", action="store_true", help="Stop any running Tutor Studio server instance")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = parser.parse_args(argv)

    if args.stop:
        stop_existing()
        print("[tutor-studio] Stopped.")
        return 0

    try:
        uvicorn_bin = _venv_bin("uvicorn")
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    PID_DIR.mkdir(parents=True, exist_ok=True)
    stop_existing()

    procs: list[subprocess.Popen[bytes]] = []
    owned_content = ""
    try:
        if args.dev:
            npm_bin = _npm_cmd()
            api_proc = subprocess.Popen(
                [uvicorn_bin, "web.api:app", "--reload", "--host", HOST, "--port", str(args.port)],
                cwd=str(ROOT),
            )
            procs.append(api_proc)
            owned_content = f"{api_proc.pid}\n"
            PID_FILE.write_text(owned_content, encoding="utf-8")
            if not _wait_for_api(HOST, args.port, api_proc):
                print(f"[ERROR] Backend failed to start on http://{HOST}:{args.port}", file=sys.stderr)
                return 1
            vite_proc = subprocess.Popen(
                [npm_bin, "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173"],
                cwd=str(FRONTEND_DIR),
            )
            procs.append(vite_proc)
            owned_content = f"{api_proc.pid}\n{vite_proc.pid}\n"
            PID_FILE.write_text(owned_content, encoding="utf-8")
            print(f"[tutor-studio] Dev mode ready -> http://127.0.0.1:5173 (API: http://{HOST}:{args.port})")
            while all(p.poll() is None for p in procs):
                time.sleep(0.5)
            return 0

        if _needs_frontend_build():
            print("[tutor-studio] Building production frontend...")
            subprocess.run([_npm_cmd(), "--prefix", str(FRONTEND_DIR), "run", "build"], check=True)

        srv_proc = subprocess.Popen(
            [uvicorn_bin, "web.api:app", "--host", HOST, "--port", str(args.port), "--log-level", "warning"],
            cwd=str(ROOT),
        )
        procs.append(srv_proc)
        owned_content = f"{srv_proc.pid}\n"
        PID_FILE.write_text(owned_content, encoding="utf-8")
        if not _wait_for_api(HOST, args.port, srv_proc):
            print(f"[ERROR] Backend failed to become healthy on http://{HOST}:{args.port}", file=sys.stderr)
            return 1
        print(f"[tutor-studio] Ready at http://{HOST}:{args.port} (Ctrl+C or 'python web/start.py --stop' to exit)")
        return srv_proc.wait()
    except KeyboardInterrupt:
        print("\n[tutor-studio] Shutting down...")
        return 0
    finally:
        for p in reversed(procs):
            if p.poll() is None:
                _stop_pid(p.pid)
        _remove_pid_file_if_owned(owned_content)


if __name__ == "__main__":
    raise SystemExit(main())

"""Reliable Windows/cross-platform launcher for FarePulse."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = ROOT_DIR / "data" / "farepulse.duckdb"
APP_PATH = ROOT_DIR / "dashboard" / "app.py"
PORT = 8501
URL = f"http://localhost:{PORT}"


def _port_is_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def _ensure_no_email_prompt() -> None:
    """Create ~/.streamlit/credentials.toml with blank email so Streamlit never stalls."""
    cred_dir = Path.home() / ".streamlit"
    cred_file = cred_dir / "credentials.toml"
    if not cred_file.exists():
        cred_dir.mkdir(parents=True, exist_ok=True)
        cred_file.write_text('[general]\nemail = ""\n', encoding="utf-8")


def _open_browser_when_ready(url: str, port: int, timeout_s: float = 25.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if _port_is_open("127.0.0.1", port):
            webbrowser.open(url, new=2)
            return
        time.sleep(0.4)


def _check_dependencies() -> bool:
    try:
        import duckdb  # noqa: F401
        import plotly  # noqa: F401
        import scrapy  # noqa: F401
        import sklearn  # noqa: F401
        import streamlit  # noqa: F401
        import yaml  # noqa: F401
        from bs4 import BeautifulSoup  # noqa: F401

        return True
    except ImportError as exc:
        print(f"[INFO] Missing package: {exc.name}")
        return False


def main() -> int:
    os.chdir(ROOT_DIR)
    if str(ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(ROOT_DIR))

    print("========================================================")
    print("  FarePulse - Flight Search & Price Comparison System")
    print("========================================================")
    print()

    # If already running on port 8501, just open the browser to it!
    if _port_is_open("127.0.0.1", PORT):
        print(f"[OK] FarePulse is already running at {URL}")
        print("     Opening your web browser...")
        webbrowser.open(URL, new=2)
        return 0

    _ensure_no_email_prompt()

    if not _check_dependencies():
        print("[1/3] Installing required packages (first run may take 1-2 min)...")
        r1 = subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
        if r1.returncode != 0:
            print("[ERROR] Failed to install requirements.txt")
            return r1.returncode
        r2 = subprocess.run([sys.executable, "-m", "pip", "install", "-e", "."])
        if r2.returncode != 0:
            print("[ERROR] Failed to install farepulse package")
            return r2.returncode
    else:
        print("[1/3] All dependencies are installed.")

    # Ensure database exists and has offers
    if not DB_PATH.exists() or DB_PATH.stat().st_size == 0:
        print("[2/3] Initializing 30-day two-way demo flights & ML evaluation...")
        r3 = subprocess.run([sys.executable, str(ROOT_DIR / "scripts" / "run_pipeline.py")])
        if r3.returncode != 0:
            print("[ERROR] Failed to initialize data/farepulse.duckdb")
            return r3.returncode
    else:
        print(f"[2/3] Found database: {DB_PATH}")

    print(f"[3/3] Starting dashboard at {URL}")
    print("      Your browser will open automatically in a few seconds.")
    print("      Keep this window open while using FarePulse (Ctrl+C to stop).")
    print()

    opener = threading.Thread(target=_open_browser_when_ready, args=(URL, PORT), daemon=True)
    opener.start()

    env = os.environ.copy()
    env["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(APP_PATH),
            "--server.address",
            "localhost",
            "--server.port",
            str(PORT),
            "--server.headless",
            "true",
            "--browser.gatherUsageStats",
            "false",
        ],
        env=env,
    )
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())

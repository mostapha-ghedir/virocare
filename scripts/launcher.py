"""One-command local launcher (used by start_virocare.bat, works on any OS).

What it does, in order:
  1. checks the Python version and that the required packages are importable
  2. creates .env with a freshly generated random JWT secret (never overwrites an existing .env)
  3. creates / upgrades the SQLite database (Alembic migrations)
  4. on the FIRST run only: inserts synthetic demo data and writes the demo password to demo_accounts.txt
  5. starts the API (http://127.0.0.1:8000) and the web server (http://127.0.0.1:5500), waits until both answer
  6. opens the browser and keeps running until Ctrl+C (then stops both servers)

Options: --no-browser, --check (start, run a self-test, stop, exit 0/1), --reseed (WIPE the database and reseed).
Output is ASCII on purpose (Windows consoles).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_PORT, WEB_PORT = 8000, 5500          # fixed: the frontend finds the API from port 5500 -> 8000
API_URL, WEB_URL = f"http://127.0.0.1:{API_PORT}", f"http://127.0.0.1:{WEB_PORT}"
REQUIRED_MODULES = ["fastapi", "uvicorn", "sqlalchemy", "alembic", "pydantic", "pydantic_settings", "jwt",
                    "passlib", "bcrypt", "multipart", "email_validator", "slowapi"]
DEMO_ACCOUNTS = [
    ("admin_demo", "Administrator"),
    ("dr_benali / dr_haddad", "Doctors (the doctor space is their landing section)"),
    ("lab_nord", "Laboratory main account"),
    ("tech_nord", "Laboratory technician (sub-account of lab_nord)"),
    ("patient1 ... patient5", "Patients (patient1 = HIV, patient2 = HBV, patient3 = HCV follow-up)"),
    ("dr_pending / lab_pending", "Waiting for approval (log in as admin_demo to approve them)"),
]


def say(message: str = "") -> None:
    print(message, flush=True)


# ------------------------------------------------------------------ checks
def check_python() -> None:
    if sys.version_info < (3, 11):
        sys.exit(f"ERROR: Python 3.11+ is required (this is {sys.version.split()[0]}). Run start_virocare.bat.")


def missing_modules() -> list[str]:
    return [m for m in REQUIRED_MODULES if importlib.util.find_spec(m) is None]


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def http_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def virocare_api_running() -> bool:
    try:
        with urllib.request.urlopen(f"{API_URL}/api/health", timeout=2) as r:
            return json.loads(r.read()).get("status") == "ok"
    except (urllib.error.URLError, OSError, ValueError):
        return False


# ------------------------------------------------------------------ configuration
def ensure_env(root: Path) -> bool:
    """Creates .env with a generated secret. Returns True if it was created. Never overwrites."""
    path = root / ".env"
    if path.exists():
        return False
    path.write_text(
        "# Generated automatically by scripts/launcher.py - local development only. Never commit this file.\n"
        "ENVIRONMENT=development\n"
        "DATABASE_URL=sqlite:///./virocare.db\n"
        f"JWT_SECRET_KEY={secrets.token_urlsafe(64)}\n"
        "ACCESS_TOKEN_EXPIRE_MINUTES=30\n"
        "CORS_ORIGINS=http://localhost:5500,http://127.0.0.1:5500\n"
        "RATE_LIMIT_ENABLED=true\n", encoding="utf-8")
    return True


def read_env(root: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    path = root / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    return values


def sqlite_file(root: Path) -> Path | None:
    url = read_env(root).get("DATABASE_URL", "sqlite:///./virocare.db")
    if not url.startswith("sqlite:///"):
        return None
    return (root / url.removeprefix("sqlite:///")).resolve()


def run_step(label: str, command: list[str], root: Path) -> str:
    say(f"  - {label} ...")
    result = subprocess.run(command, cwd=root, capture_output=True, text=True)
    if result.returncode != 0:
        say((result.stdout + result.stderr).strip()[-2500:])
        sys.exit(f"ERROR: step failed: {label}")
    return result.stdout


def write_demo_accounts(root: Path, password: str) -> None:
    lines = ["VIROCARE demo accounts (synthetic data only - local use)", "=" * 56,
             f"Shared password : {password}", f"Web site        : {WEB_URL}/index.html", ""]
    lines += [f"{name:26} {role}" for name, role in DEMO_ACCOUNTS]
    lines += ["", "Keep this file private. It is listed in .gitignore."]
    (root / "demo_accounts.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def demo_password(root: Path) -> str | None:
    path = root / "demo_accounts.txt"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("Shared password"):
                return line.split(":", 1)[1].strip()
    return None


def prepare(root: Path, reseed: bool) -> str:
    """Environment, database, demo data. Returns 'first' | 'reseeded' | 'existing'."""
    created_env = ensure_env(root)
    say("  - configuration: .env " + ("created with a new random secret" if created_env else "found (kept as is)"))
    db_file = sqlite_file(root)
    first_run = db_file is not None and not db_file.exists()
    run_step("database schema (migrations)", [sys.executable, "-m", "scripts.init_db"], root)
    if first_run or reseed:
        password = secrets.token_urlsafe(9) + "aA1"
        command = [sys.executable, "-m", "scripts.seed_data", f"--password={password}"]
        if reseed:
            command.append("--reset")
        run_step("synthetic demo data" + (" (database wiped first)" if reseed else ""), command, root)
        write_demo_accounts(root, password)
        return "reseeded" if reseed else "first"
    return "existing"


# ------------------------------------------------------------------ servers
def start_servers(root: Path):
    logs = root / "logs"
    logs.mkdir(exist_ok=True)
    api_log, web_log = open(logs / "api.log", "ab"), open(logs / "web.log", "ab")
    api = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(API_PORT)],
                           cwd=root, stdout=api_log, stderr=subprocess.STDOUT)
    web = subprocess.Popen([sys.executable, "-m", "http.server", str(WEB_PORT), "--bind", "127.0.0.1", "--directory", "frontend"],
                           cwd=root, stdout=web_log, stderr=subprocess.STDOUT)
    return [("API", api), ("web server", web)], logs


def stop_servers(procs) -> None:
    for _, p in procs:
        if p.poll() is None:
            p.terminate()
    deadline = time.time() + 6
    for _, p in procs:
        try:
            p.wait(timeout=max(0.1, deadline - time.time()))
        except subprocess.TimeoutExpired:
            p.kill()


def wait_until_ready(procs, logs: Path, timeout: float = 60) -> None:
    end = time.time() + timeout
    while time.time() < end:
        for name, p in procs:
            if p.poll() is not None:
                tail = (logs / ("api.log" if name == "API" else "web.log")).read_text(errors="replace")[-1500:]
                stop_servers(procs)
                sys.exit(f"ERROR: the {name} stopped at startup.\n{tail}")
        if http_ok(f"{API_URL}/api/health") and http_ok(f"{WEB_URL}/index.html"):
            return
        time.sleep(0.4)
    stop_servers(procs)
    sys.exit(f"ERROR: the servers did not answer within {int(timeout)} s. See the files in {logs}.")


def post_form(url: str, data: dict) -> dict:
    body = urllib.parse.urlencode(data).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=10) as r:
        return json.loads(r.read())


def self_check(root: Path) -> bool:
    """End-to-end check of the running system. Prints one line per check."""
    ok = True

    def report(name: str, passed: bool) -> None:
        nonlocal ok
        ok &= passed
        say(f"  [{'PASS' if passed else 'FAIL'}] {name}")

    report("API health", http_ok(f"{API_URL}/api/health"))
    pages = ("index.html", "login.html", "register.html", "doctor_dashboard.html", "lab_dashboard.html",
             "patient_dashboard.html", "admin_dashboard.html")
    report("web pages (home, login, register, 4 dashboards)", all(http_ok(f"{WEB_URL}/{p}") for p in pages))
    try:
        with urllib.request.urlopen(f"{API_URL}/api/public/labs", timeout=5) as r:
            report("public laboratories endpoint", r.status == 200 and isinstance(json.loads(r.read()), list))
    except (urllib.error.URLError, OSError, ValueError):
        report("public laboratories endpoint", False)
    password = demo_password(root)
    if password:
        try:
            token = post_form(f"{API_URL}/api/auth/login", {"username": "admin_demo", "password": password})["access_token"]
            req = urllib.request.Request(f"{API_URL}/api/admin/stats", headers={"Authorization": f"Bearer {token}"})
            with urllib.request.urlopen(req, timeout=5) as r:
                stats = json.loads(r.read())
            report("admin login + statistics (%d patients)" % stats["total_patients"], stats["total_patients"] >= 5)
        except (urllib.error.URLError, OSError, ValueError, KeyError):
            report("admin login + statistics", False)
    return ok


# ------------------------------------------------------------------ main
def _raise_keyboard_interrupt(*_):
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start VIROCARE locally")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--check", action="store_true", help="start, run a self-test, stop, exit 0/1")
    parser.add_argument("--reseed", action="store_true", help="WIPE the database and insert fresh demo data")
    args = parser.parse_args(argv)

    check_python()
    say("VIROCARE launcher")
    missing = missing_modules()
    if missing:
        sys.exit("ERROR: missing Python packages: " + ", ".join(missing) + "\n       Run start_virocare.bat (it installs them).")

    if virocare_api_running():
        say(f"VIROCARE is already running: {WEB_URL}/index.html")
        if not args.no_browser:
            webbrowser.open(f"{WEB_URL}/index.html")
        return 0 if not args.check else (0 if self_check(ROOT) else 1)
    busy = [p for p in (API_PORT, WEB_PORT) if port_in_use(p)]
    if busy:
        sys.exit("ERROR: port(s) already in use by another program: " + ", ".join(map(str, busy)) +
                 ".\n       Close that program (or run stop_virocare.bat) and try again. The ports are fixed: API 8000, web 5500.")

    mode = prepare(ROOT, args.reseed)
    say("  - starting the servers ...")
    procs, logs = start_servers(ROOT)
    signal.signal(signal.SIGTERM, _raise_keyboard_interrupt)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, _raise_keyboard_interrupt)
    try:
        wait_until_ready(procs, logs)
        if args.check:
            say("Self-check:")
            return 0 if self_check(ROOT) else 1
        say("")
        say("=" * 60)
        say("  VIROCARE is running")
        say(f"  Web site : {WEB_URL}/index.html")
        say(f"  API docs : {API_URL}/docs")
        say("  Demo accounts and the shared password: demo_accounts.txt")
        if mode != "existing":
            say(f"  Shared demo password (also saved in that file): {demo_password(ROOT)}")
        say("  Logs     : logs\\ folder   |   Stop: press Ctrl+C or close this window")
        say("=" * 60)
        if not args.no_browser:
            webbrowser.open(f"{WEB_URL}/index.html")
        while True:
            time.sleep(1)
            for name, p in procs:
                if p.poll() is not None:
                    say(f"ERROR: the {name} stopped unexpectedly (see {logs}).")
                    return 1
    except KeyboardInterrupt:
        say("\nStopping VIROCARE ...")
        return 0
    finally:
        stop_servers(procs)


if __name__ == "__main__":
    sys.exit(main())

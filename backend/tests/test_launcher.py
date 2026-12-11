"""Tests for the one-click local setup: scripts/launcher.py (really executed) and start_virocare.bat (static checks only,
because Windows is not available in the test environment)."""
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from scripts import launcher

ROOT = Path(__file__).resolve().parents[2]
BAT = ROOT / "start_virocare.bat"
STOP_BAT = ROOT / "stop_virocare.bat"
SCRUB = {"DATABASE_URL", "JWT_SECRET_KEY", "BCRYPT_ROUNDS", "RATE_LIMIT_ENABLED", "CORS_ORIGINS", "ENVIRONMENT"}


# ============================================================ .bat static checks
def _strip_quoted(line: str) -> str:
    return re.sub(r'"[^"]*"', "", line)


@pytest.mark.parametrize("path", [BAT, STOP_BAT])
def test_bat_files_are_crlf_ascii(path):
    data = path.read_bytes()
    assert b"\n" in data and data.count(b"\n") == data.count(b"\r\n"), "every line must end with CRLF"
    assert all(b < 128 for b in data), "non-ASCII characters break cmd.exe in many code pages"


def test_bat_labels_and_jumps_are_consistent():
    text = BAT.read_text()
    labels = re.findall(r"^:([a-z_]+)\s*$", text, flags=re.M)
    assert len(labels) == len(set(labels)), "duplicate label"
    for target in re.findall(r"\bgoto\s+:?([a-z_]+)", text, flags=re.I) + re.findall(r"\bcall\s+:([a-z_]+)", text, flags=re.I):
        assert target in labels, f"jump to missing label :{target}"
    assert {"fail", "end", "python_ready", "find_python", "install_python_winget", "install_python_download"} <= set(labels)


def test_bat_parentheses_are_balanced_outside_quotes():
    depth = 0
    for number, raw in enumerate(BAT.read_text().splitlines(), 1):
        line = raw.strip()
        if line.lower().startswith("rem"):
            continue
        line = _strip_quoted(line).replace("^(", "").replace("^)", "")
        depth += line.count("(") - line.count(")")
        assert depth >= 0, f"line {number}: unexpected ')'"
    assert depth == 0, "unbalanced parentheses in the .bat file"


def test_bat_does_the_required_steps_safely():
    text = BAT.read_text()
    assert "requirements.txt" in text and "-m venv" in text and "scripts.launcher" in text
    assert "py -%%V" in text and "winget install" in text and "python-3.12.10-amd64.exe" in text
    assert "Get-AuthenticodeSignature" in text and "Python Software Foundation" in text      # installer signature verified
    assert text.index("Get-AuthenticodeSignature") < text.index('start "" /wait')            # ...BEFORE it is executed
    assert "InstallAllUsers=0" in text                                                        # per-user: no admin rights
    assert "EnableDelayedExpansion" not in text                                               # '!' in paths would break
    assert "%*" in text                                                                       # --check / --no-browser pass through
    assert "pause" in text.split(":fail", 1)[1].split("exit /b 1", 1)[0]                      # error window stays open
    assert "$PID" in STOP_BAT.read_text()                                                     # the stop script never kills itself


def test_requirements_are_pinned_and_gitignore_protects_secrets():
    for line in (ROOT / "requirements.txt").read_text().split():
        assert "==" in line, f"{line} is not pinned"
    ignored = (ROOT / ".gitignore").read_text().split()
    assert {".env", ".venv/", "logs/", "demo_accounts.txt"} <= set(ignored)


# ============================================================ launcher unit tests
def test_ensure_env_generates_a_strong_secret_and_never_overwrites(tmp_path):
    assert launcher.ensure_env(tmp_path) is True
    env = launcher.read_env(tmp_path)
    assert len(env["JWT_SECRET_KEY"]) >= 64 and env["ENVIRONMENT"] == "development" and env["RATE_LIMIT_ENABLED"] == "true"
    assert "localhost:5500" in env["CORS_ORIGINS"]
    first = (tmp_path / ".env").read_text()
    assert launcher.ensure_env(tmp_path) is False and (tmp_path / ".env").read_text() == first
    other = tmp_path / "other"
    other.mkdir()
    launcher.ensure_env(other)
    assert launcher.read_env(other)["JWT_SECRET_KEY"] != env["JWT_SECRET_KEY"]      # never the same secret twice


def test_ensure_env_keeps_a_users_existing_configuration(tmp_path):
    (tmp_path / ".env").write_text("JWT_SECRET_KEY=mine\nDATABASE_URL=sqlite:///./custom.db\n")
    assert launcher.ensure_env(tmp_path) is False
    assert launcher.sqlite_file(tmp_path) == (tmp_path / "custom.db").resolve()
    (tmp_path / ".env").write_text("DATABASE_URL=postgresql://x/y\n")
    assert launcher.sqlite_file(tmp_path) is None


def test_demo_accounts_file_roundtrip(tmp_path):
    launcher.write_demo_accounts(tmp_path, "Secret-123aA1")
    assert launcher.demo_password(tmp_path) == "Secret-123aA1"
    assert "admin_demo" in (tmp_path / "demo_accounts.txt").read_text()
    assert launcher.demo_password(tmp_path / "nowhere") is None


def test_port_detection():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        assert launcher.port_in_use(s.getsockname()[1]) is True
    assert launcher.missing_modules() == []          # the test environment has every required package


# ============================================================ launcher, really executed
def _ports_free():
    return not (launcher.port_in_use(8000) or launcher.port_in_use(5500))


@pytest.fixture()
def project(tmp_path):
    if not _ports_free():
        pytest.skip("ports 8000/5500 are busy")
    dest = tmp_path / "proj"
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".pytest_cache", "*.db", "logs",
                                                              ".env", "demo_accounts.txt", "node_modules"))
    return dest


def run_launcher(project, *args, timeout=240):
    env = {k: v for k, v in os.environ.items() if k not in SCRUB}
    return subprocess.run([sys.executable, "-m", "scripts.launcher", "--no-browser", *args], cwd=project, env=env,
                          capture_output=True, text=True, timeout=timeout)


def test_first_run_sets_everything_up_and_second_run_keeps_the_data(project):
    first = run_launcher(project, "--check")
    assert first.returncode == 0, first.stdout + first.stderr
    assert "[FAIL]" not in first.stdout and first.stdout.count("[PASS]") >= 4
    assert (project / ".env").exists() and (project / "virocare.db").exists() and (project / "demo_accounts.txt").exists()
    assert (project / "logs" / "api.log").exists()
    password = launcher.demo_password(project)
    assert password and len(password) >= 12
    env_before = (project / ".env").read_text()
    assert _ports_free(), "the launcher must stop both servers when it finishes"

    second = run_launcher(project, "--check")
    assert second.returncode == 0, second.stdout + second.stderr
    assert "found (kept as is)" in second.stdout and "synthetic demo data" not in second.stdout
    assert (project / ".env").read_text() == env_before and launcher.demo_password(project) == password
    assert _ports_free()


def test_busy_port_is_reported_without_touching_anything(project):
    with socket.socket() as blocker:
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)     # the previous test's sockets may be in TIME_WAIT
        blocker.bind(("127.0.0.1", 8000))
        blocker.listen()
        result = run_launcher(project, "--check")
    assert result.returncode != 0 and "already in use" in (result.stdout + result.stderr)
    assert not (project / ".env").exists() and not (project / "virocare.db").exists()


def test_second_instance_detects_the_running_one_and_signal_stops_servers(project):
    env = {k: v for k, v in os.environ.items() if k not in SCRUB}
    server = subprocess.Popen([sys.executable, "-m", "scripts.launcher", "--no-browser"], cwd=project, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        end = time.time() + 120
        while time.time() < end and not (launcher.virocare_api_running() and launcher.http_ok("http://127.0.0.1:5500/index.html")):
            assert server.poll() is None, server.stdout.read()
            time.sleep(0.5)
        assert launcher.virocare_api_running()
        again = run_launcher(project, "--check")
        assert again.returncode == 0 and "already running" in again.stdout
    finally:
        stopped_at = time.time()
        server.terminate()                      # what Ctrl+C / closing the window does
        output = server.communicate(timeout=30)[0]
        shutdown_seconds = time.time() - stopped_at
    assert "VIROCARE is running" in output and "demo_accounts.txt" in output
    assert shutdown_seconds < 5, f"graceful shutdown took {shutdown_seconds:.1f}s (children had to be killed)"
    time.sleep(1)
    assert _ports_free(), "children were left running after the launcher stopped"


def test_reseed_wipes_and_recreates_demo_data(project):
    assert run_launcher(project, "--check").returncode == 0
    old = launcher.demo_password(project)
    result = run_launcher(project, "--check", "--reseed")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "database wiped first" in result.stdout and launcher.demo_password(project) != old

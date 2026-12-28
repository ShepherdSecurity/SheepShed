"""The Docker deploy files stay consistent, and the self-updater does what its README says."""
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "deploy" / "docker"


def read(p):
    return p.read_text(encoding="utf-8")


def names(path):
    return set(re.findall(r"^([A-Z][A-Z0-9_]*)=", read(path), re.M))


def test_compose_matches_the_spec():
    c = read(D / "docker-compose.yml")
    for s in ("name: sheepshed", "container_name: sheepshed", "restart: unless-stopped", '"127.0.0.1:8093:8000"', "sheepshed.env", "data:/data", "name: sheepshed_data", "/health"):
        assert s in c
    assert "cloudflared" not in c.replace("No cloudflared", "")


def test_env_example_lists_every_setting_and_holds_no_secrets():
    n = names(D / "sheepshed.env.example")
    assert {"GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "ALLOWED_EMAILS", "SESSION_SECRET", "GITHUB_TOKEN", "SYNC_SECONDS", "ANTHROPIC_API_KEY", "AI_MODEL", "AI_BUDGET_USD"} <= n
    assert names(ROOT / ".env.example") <= n
    for line in read(D / "sheepshed.env.example").splitlines():
        if line.startswith(("GOOGLE_", "SESSION_SECRET", "GITHUB_TOKEN", "ANTHROPIC_API_KEY")):
            assert line.endswith("=")


def test_env_files_and_data_never_reach_git_or_the_image():
    ignore = read(ROOT / ".gitignore").splitlines()
    assert "*.env" in ignore and "!*.env.example" in ignore and "data/" in ignore
    assert "*.env" in read(ROOT / ".dockerignore") and "**/*.env" in read(ROOT / ".dockerignore")


def test_readme_covers_bruces_steps():
    text = read(D / "README.md")
    for s in ("docker compose up -d --build", "Self-update", "Contents: Read-only", "Authorized JavaScript origins", "localhost:8093", "/data/backups", "Put one back", "Rollback"):
        assert s in text


def test_setup_bat_is_sound():
    raw = (ROOT / "Setup-SheepShed.bat").read_bytes()
    assert raw.isascii() and "*.bat text eol=crlf" in read(ROOT / ".gitattributes")
    text = raw.decode().replace("\r\n", "\n")
    labels = set(re.findall(r"^:(\w+)$", text, re.M))
    assert set(re.findall(r"\b(?:goto|call) :?(\w+)", text)) == labels
    asked = set(re.findall(r"^echo +([A-Z][A-Z_]+[A-Z]) ", text, re.M)) | set(re.findall(r"^call :need (\w+)$", text, re.M))
    assert {"GOOGLE_CLIENT_ID", "ALLOWED_EMAILS", "SESSION_SECRET", "GITHUB_TOKEN"} <= asked - {"NOTE", "STILL"}
    assert asked - {"NOTE", "STILL"} <= names(D / "sheepshed.env.example")
    assert "docker compose up -d --build" in text and "down -v" not in text
    # what fills in SESSION_SECRET only touches a blank one
    blank = re.compile(r"(?m)^SESSION_SECRET=[ \t]*(?=\r?$)")
    assert "'(?m)^SESSION_SECRET=[ \\t]*(?=\\r?$)'" in text
    assert blank.sub("SESSION_SECRET=new", "A=1\r\nSESSION_SECRET=\r\nB=2") == "A=1\r\nSESSION_SECRET=new\r\nB=2"
    assert not blank.search("SESSION_SECRET=kept\n")


# --- the updater itself, run for real against a small local git repo (Linux only: it's a container script) ---

needs_linux = pytest.mark.skipif(os.name == "nt" or not all(map(shutil.which, ("sh", "git", "curl"))), reason="needs sh, git and curl")

APP = '''
def create_app():
    {boom}
    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        await send({{"type": "http.response.start", "status": 200, "headers": []}})
        await send({{"type": "http.response.body", "body": b"{version}"}})
    return app
'''


class Rig:
    def __init__(self, tmp):
        self.repo, self.srv, self.data, self.log = tmp / "repo", tmp / "srv", tmp / "data", tmp / "log.txt"
        for d in (self.repo, self.srv, self.data):
            d.mkdir()
        self.git("init", "-q", "-b", "main")
        self.publish("one")
        shutil.copytree(self.repo, self.srv / "current", ignore=shutil.ignore_patterns(".git"))
        sqlite3.connect(self.data / "sheepshed.db").close()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]

    def git(self, *a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a], cwd=self.repo, check=True, capture_output=True)

    def publish(self, version, boom="pass", test="assert True"):
        (self.repo / "app").mkdir(exist_ok=True)
        (self.repo / "app" / "__init__.py").write_text("")
        (self.repo / "app" / "main.py").write_text(APP.format(version=version, boom=boom))
        for f in ("db.py", "backup.py"):
            shutil.copy(ROOT / "app" / f, self.repo / "app")
        (self.repo / "test_it.py").write_text(
            f"import os\ndef test_it():\n    assert 'GITHUB_TOKEN' not in os.environ and os.environ['DATA_DIR'] != {str(self.data)!r}\n    {test}\n")
        (self.repo / "requirements-dev.txt").write_text("")
        self.git("add", "-A")
        self.git("commit", "-qm", version)

    def __enter__(self):
        env = {"PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}", "HOME": str(self.srv), "REPO_URL": f"file://{self.repo}", "GITHUB_TOKEN": "t",
               "SYNC_SECONDS": "1", "SRV_DIR": str(self.srv), "PORT": str(self.port), "DATA_DIR": str(self.data), "no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}
        self.out = self.log.open("w")
        self.proc = subprocess.Popen(["sh", str(D / "entrypoint.sh")], env=env, stdout=self.out, stderr=subprocess.STDOUT, start_new_session=True)
        return self

    def __exit__(self, *_):
        self.proc.send_signal(signal.SIGTERM)
        try:
            self.proc.wait(15)
        finally:
            self.out.close()
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def serving(self):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            return opener.open(f"http://127.0.0.1:{self.port}/health", timeout=2).read().decode()
        except OSError:
            return None

    def wait(self, what, seconds=60):
        end = time.time() + seconds
        while time.time() < end:
            if what():
                return
            time.sleep(0.2)
        raise AssertionError(self.log.read_text())

    def says(self, text):
        return text in self.log.read_text()


@needs_linux
def test_updater_swaps_in_good_versions_and_keeps_the_old_one_otherwise(tmp_path):
    with Rig(tmp_path) as rig:
        rig.wait(lambda: rig.serving() == "one" and rig.says("now running"))

        rig.publish("two")
        rig.wait(lambda: rig.serving() == "two")
        assert list((rig.data / "backups").glob("*.db"))
        build = json.loads((rig.srv / "current" / "BUILD.json").read_text())
        assert len(build["commit"]) == 40 and build["updatedAt"]

        rig.publish("red", test="assert False")
        rig.wait(lambda: rig.says("update checks failed, keeping the running version"))
        assert rig.serving() == "two"

        rig.publish("broken", boom="raise RuntimeError('will not start')")
        rig.wait(lambda: rig.says("putting the old version back"))
        rig.wait(lambda: rig.serving() == "two")

        rig.publish("three")
        rig.wait(lambda: rig.serving() == "three")

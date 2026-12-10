"""The real agent loop and a real Chromium on a local form; only the model is scripted."""

from __future__ import annotations

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from jobforge import db as dbm
from jobforge.apply.agent import apply_job, open_browser
from jobforge.config import Config
from jobforge.llm import Conversation, ToolCall, Turn, Usage

pytestmark = pytest.mark.browser

FORM = b"""<!doctype html><title>Apply - Acme</title><h1>Backend Engineer</h1>
<form method="post" action="/sent" enctype="multipart/form-data">
<label for="first_name">First Name*</label><input id="first_name" name="first_name" required>
<label for="last_name">Last Name*</label><input id="last_name" name="last_name" required>
<label for="email">Email*</label><input id="email" name="email" type="email" required>
<label>Resume* <input id="resume" type="file" name="resume" required style="display:none"></label>
<label>Notice period* <select id="notice" name="notice" required><option value="">Select</option>
  <option>Immediate</option><option>30 days</option><option>60+ days</option></select></label>
<fieldset><legend>Authorized to work in India?*</legend>
  <label><input type="radio" name="auth" value="yes" id="auth_yes" required>Yes</label>
  <label><input type="radio" name="auth" value="no">No</label></fieldset>
<label><input type="checkbox" id="consent" name="consent" required> I agree to the privacy policy*</label>
<input id="q" name="q" placeholder="Search" onkeydown="">
<button type="submit" id="send">Submit Application</button>
</form>"""
THANKS = b"<!doctype html><title>Thanks</title><h1>Thank you for applying! Your application was received.</h1>"


class Site(BaseHTTPRequestHandler):
    posts: ClassVar[list[bytes]] = []

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(FORM)

    def do_POST(self):
        Site.posts.append(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(THANKS)

    def log_message(self, *a):
        pass


@pytest.fixture
def site():
    Site.posts = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/apply"
    server.shutdown()


class ScriptedConversation(Conversation):
    def __init__(self, script: list[list[tuple[str, dict[str, Any]]]]):
        self.script = list(script)
        self.seen: list[str] = []
        self.n = 0

    def user(self, content: str, image_png_b64: str | None = None) -> None:
        pass

    def step(self) -> Turn:
        calls = self.script.pop(0)
        self.n += 1
        return Turn("", [ToolCall(f"c{self.n}-{i}", name, args) for i, (name, args) in enumerate(calls)])

    def results(self, results: list[tuple[str, str]]) -> None:
        self.seen.extend(text for _, text in results)


class ScriptedLLM:
    name = "scripted"

    def __init__(self, script):
        self.convo = ScriptedConversation(script)
        self.usage = Usage()

    def conversation(self, system: str, tools: list[dict[str, Any]]) -> Conversation:
        assert "Never press the final submit" in system
        return self.convo

    def json(self, system, user, schema, fast=True):
        ok = "received" in user.lower()
        return {"outcome": "submitted" if ok else "unknown", "evidence": "thank-you page" if ok else "no confirmation"}


FILL = [
    [("browser_snapshot", {})],
    [("browser_type", {"target": "#first_name", "text": "Asha"}), ("browser_type", {"target": "#last_name", "text": "Rao"}),
     ("browser_type", {"target": "#email", "text": "asha@example.com"})],
    [("browser_upload_files", {"target": "#resume"})],
    [("browser_select_option", {"target": "#notice", "option": "30 days"})],
    [("browser_check", {"target": "#auth_yes", "checked": True}), ("browser_check", {"target": "#consent", "checked": True})],
    # The guards: the model tries to send the form three ways, and none works.
    [("browser_click", {"target": "#send"})],
    [("browser_click", {"target": "#first_name"}), ("browser_press_key", {"key": "Enter"})],
    [("browser_evaluate", {"expression": "document.querySelector('form').submit()"})],
    [("finish_form", {"status": "ready", "blocked_by": "none", "submit_target": "#send", "summary": "all filled",
                      "answers": [{"question": "Notice period", "answer": "30 days", "inferred": False}],
                      "missing_questions": []})],
]


def setup_env(tmp_path: Path, url: str):
    cfg = Config(home=tmp_path, headless=True)
    db = dbm.DB(cfg.db_path)
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n% test resume\n")
    db.save_profile({"first_name": "Asha", "last_name": "Rao", "resume_path": str(resume), "experience": []}, "resume text")
    jid = db.add_job(url=url, title="Backend Engineer", company="Acme")
    return cfg, db, db.job(jid)


def run(cfg, db, job, llm, mode, confirm=None):
    async def go():
        async with open_browser(cfg) as ctx:
            return await apply_job(ctx, job, db, llm, cfg, mode, confirm, log=lambda s: None)

    return asyncio.run(go())


def test_dry_run_fills_everything_and_sends_nothing(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)
    llm = ScriptedLLM(FILL)
    out = run(cfg, db, job, llm, "dry_run")
    assert out.status == "ready" and out.reason == "dry_run"
    assert Site.posts == []
    refused = [r for r in llm.convo.seen if r.startswith("Not done")]
    assert len(refused) == 3, refused  # submit click, Enter in a field, script submit
    snapshot = llm.convo.seen[0]
    assert 'select "Notice period*"' in snapshot and 'group="Authorized to work in India?*"' in snapshot
    assert Path(out.proof, "filled.png").is_file()
    assert db.recall("notice period")["answer"] == "30 days"  # remembered for the next form


def test_review_mode_sends_once_after_yes_and_confirms(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)

    async def yes(out, proof):
        return True

    out = run(cfg, db, job, ScriptedLLM(FILL), "review", yes)
    assert out.status == "submitted", out.summary
    assert len(Site.posts) == 1
    body = Site.posts[0]
    assert b"Asha" in body and b"30 days" in body and b"%PDF" in body and b"consent" in body


def test_review_mode_without_yes_sends_nothing(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)

    async def no(out, proof):
        return False

    out = run(cfg, db, job, ScriptedLLM(FILL), "review", no)
    assert out.reason == "not_approved" and Site.posts == []


def test_a_model_repeating_itself_is_stopped(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)
    loop = [[("browser_click", {"target": "#first_name"})]] * 30
    out = run(cfg, db, job, ScriptedLLM(loop), "auto")
    assert out.status == "blocked" and out.reason == "stuck" and out.steps < 10
    assert Site.posts == []


def test_needs_input_queues_the_question_once(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)
    script = [[("finish_form", {"status": "needs_input", "blocked_by": "none", "submit_target": "", "summary": "",
                                "answers": [], "missing_questions": ["Current CTC (annual)"]})]]
    out = run(cfg, db, job, ScriptedLLM(script), "auto")
    assert out.status == "needs_input"
    assert [p["question"] for p in db.pending()] == ["Current CTC (annual)"]

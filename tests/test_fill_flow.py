"""The fill engine on a two-step local form with a Workday-style custom list; the model is scripted and counted."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

from jobforge import db as dbm
from jobforge.apply.agent import open_browser
from jobforge.apply.answers import match_option
from jobforge.apply.flow import apply_job
from jobforge.config import Config
from jobforge.llm import Usage

pytestmark = pytest.mark.browser

FORM = b"""<!doctype html><title>Careers - Acme</title>
<div id="landing"><h1>Software Engineer</h1><p>Join us.</p><button id="apply" onclick="document.getElementById('landing').hidden=true;document.getElementById('form').hidden=false">Apply</button></div>
<form id="form" method="post" action="/sent" enctype="multipart/form-data" hidden>
<section id="s1"><h2>My Information</h2>
  <label for="fn">First Name*</label><input id="fn" name="fn" required autocomplete="given-name">
  <label for="ln">Last Name*</label><input id="ln" name="ln" required>
  <label for="em">Email Address*</label><input id="em" name="em" type="email" required>
  <label for="ph">Phone Number*</label><input id="ph" name="ph" required>
  <label for="cv">Upload Resume*</label><input id="cv" type="file" name="cv" required>
  <label for="src">How did you hear about us?*</label>
  <select id="src" name="src" required><option value="">Select</option><option>Referral</option><option>Company Website</option><option>LinkedIn</option></select>
  <button type="button" id="next" onclick="if(fn.value&&ln.value&&em.value&&ph.value&&cv.files.length){s1.hidden=true;s2.hidden=false}else{err.textContent='Please fill all required fields'}">Next</button>
  <div id="err" role="alert"></div>
</section>
<section id="s2" hidden><h2>Application Questions</h2>
  <label id="nl">Notice period*</label>
  <button type="button" id="notice" aria-haspopup="listbox" aria-labelledby="nl" aria-required="true"
    onclick="list.hidden=false">Select One</button>
  <input type="hidden" name="notice" id="noticev">
  <ul id="list" role="listbox" hidden>
    <li role="option" onclick="notice.textContent=this.textContent;noticev.value=this.textContent;list.hidden=true">Immediate</li>
    <li role="option" onclick="notice.textContent=this.textContent;noticev.value=this.textContent;list.hidden=true">1 Month</li>
    <li role="option" onclick="notice.textContent=this.textContent;noticev.value=this.textContent;list.hidden=true">2 Months</li>
  </ul>
  <fieldset><legend>How many years of Java experience do you have?*</legend>
    <label><input type="radio" name="java" value="0-1" required>0-1 years</label>
    <label><input type="radio" name="java" value="1-3">1-3 years</label>
    <label><input type="radio" name="java" value="3+">3+ years</label></fieldset>
  <label for="ctc">Current CTC (LPA)*</label><input id="ctc" name="ctc" required>
  <label for="gender">Gender</label><select id="gender" name="gender"><option value="">Select</option><option>Male</option><option>Female</option><option>Decline to self-identify</option></select>
  <label><input type="checkbox" name="consent" required> I agree to the privacy policy*</label>
  <button type="submit" id="send">Submit Application</button>
</section></form>"""
THANKS = b"<!doctype html><h1>Thank you! Your application was received.</h1>"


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
    yield f"http://127.0.0.1:{server.server_port}/job/1"
    server.shutdown()


class CountingLLM:
    """Answers the form questions the way a model would; counts what it was asked."""

    name = "scripted"

    def __init__(self):
        self.usage = Usage()
        self.asked: list[list[str]] = []

    def json(self, system, user, schema, fast=True):
        self.usage.add(0, 0)
        if "FIELDS" in user:
            fields = json.loads(user.rsplit("FIELDS\n", 1)[1])
            self.asked.append([f["question"] for f in fields])
            answers = []
            for f in fields:
                if "Java" in f["question"]:
                    answers.append({"ref": f["ref"], "value": "0-1 years", "inferred": False, "needs_user": False})
                else:
                    answers.append({"ref": f["ref"], "value": "", "inferred": False, "needs_user": True})
            return {"answers": answers}
        ok = "received" in user.lower()
        return {"outcome": "submitted" if ok else "unknown", "evidence": "thank-you page"}

    def conversation(self, system, tools):
        raise AssertionError("the agent fallback should not be needed on this form")


def setup_env(tmp_path: Path, url: str):
    cfg = Config(home=tmp_path, headless=True)
    db = dbm.DB(cfg.db_path)
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n% test resume\n")
    profile = {"first_name": "Asha", "last_name": "Rao", "email": "asha@example.com", "phone": "+91 9000000000",
               "city": "Pune", "resume_path": str(resume), "experience": [], "total_years_experience": 0.5}
    db.save_profile(profile, "Java developer trainee, 6 months")
    db.remember("Notice period", "30 days", "user")  # a saved answer, worded differently from the list's "1 Month"
    jid = db.add_job(url=url, title="Software Engineer", company="Acme")
    return cfg, db, db.job(jid)


def run(cfg, db, job, llm, mode, confirm=None):
    async def go():
        async with open_browser(cfg) as ctx:
            return await apply_job(ctx, job, db, llm, cfg, mode, confirm, log=lambda s: None)

    return asyncio.run(go())


def test_ctc_is_never_guessed_and_is_asked_once(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)
    llm = CountingLLM()
    out = run(cfg, db, job, llm, "dry_run")
    assert out.status == "needs_input", out.summary
    assert any("CTC" in q for q in out.missing)
    assert not any("CTC" in q for batch in llm.asked for q in batch)  # the model never saw it
    assert any("CTC" in p["question"] for p in db.pending())
    assert Site.posts == []


def test_two_pages_filled_with_one_model_call_and_sent_once_after_yes(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)
    db.remember("Current CTC (LPA)", "3.5", "user")
    llm = CountingLLM()

    async def yes(out, proof):
        return True

    out = run(cfg, db, job, llm, "review", yes)
    assert out.status == "submitted", (out.status, out.reason, out.summary)
    assert len(llm.asked) == 1 and len(llm.asked[0]) == 1  # one call, for the Java question only
    sources = {a["question"]: a["source"] for a in out.answers}
    assert sources["First Name*"] == "profile" and sources["Notice period*"] == "memory"
    assert sources["How did you hear about us?*"] == "default"
    assert len(Site.posts) == 1
    body = Site.posts[0]
    for expected in (b"Asha", b"asha@example.com", b"Company Website", b"1 Month", b"0-1", b"3.5", b"%PDF", b"consent"):
        assert expected in body, expected
    assert b"Male" not in body  # optional demographic left alone


def test_dry_run_reaches_submit_and_sends_nothing(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)
    db.remember("Current CTC (LPA)", "3.5", "user")
    out = run(cfg, db, job, CountingLLM(), "dry_run")
    assert out.status == "ready" and out.reason == "dry_run"
    assert Site.posts == []


@pytest.mark.parametrize(("value", "options", "expected"), [
    ("30 days", ["Immediate", "1 Month", "2 Months"], "1 Month"),
    ("45 days", ["Immediate", "1 Month", "2 Months"], None),  # no clear match: left to the model, not guessed
    ("1 month", ["Immediate", "1 Month", "2 Months"], "1 Month"),
    ("yes", ["Yes, I am authorized", "No, I need sponsorship"], "Yes, I am authorized"),
    ("2", ["0-1 years", "1-3 years", "3+ years"], "1-3 years"),
    ("5", ["Less than 2", "2-4", "5 or more"], "5 or more"),
    ("Company Website", ["Referral", "Company Website"], "Company Website"),
])
def test_match_option(value, options, expected):
    assert match_option(value, options) == expected


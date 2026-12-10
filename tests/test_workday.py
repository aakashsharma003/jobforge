"""A fake Workday site with the real one's automation ids: account creation, email verification, sign-in, a form step,
review and submit. The honeypot must stay empty, and a dry run must not create an account."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from jobforge import db as dbm
from jobforge.apply.agent import open_browser
from jobforge.apply.flow import apply_job
from jobforge.apply.platforms import workday
from jobforge.config import Config
from jobforge.llm import Usage
from jobforge.secret import account_password

pytestmark = pytest.mark.browser

A = 'data-automation-id'
HONEYPOT = f'<label>This input is for robots only<input name="website" {A}="beecatcher" id="bee"></label>'
CHOOSER = f"""<h2>Create Account/Sign In</h2><button {A}="SignInWithEmailButton" onclick="show('signin')">Sign in with email</button>
<button>Sign in with Google</button>
<div id="signin" hidden><input {A}="email" id="si_e"><input type="password" {A}="password" id="si_p">{HONEYPOT}
  <button {A}="signInSubmitButton" onclick="post('/signin', {{email: si_e.value, password: si_p.value, bee: bee.value}})">Sign In</button>
  <button {A}="createAccountLink" onclick="show('create')">Create Account</button></div>
<div id="create" hidden><input {A}="email" id="ca_e"><input type="password" {A}="password" id="ca_p">
  <input type="password" {A}="verifyPassword" id="ca_v"><input type="checkbox" {A}="createAccountCheckbox" id="ca_c">{HONEYPOT.replace('bee"', 'bee2"')}
  <button {A}="createAccountSubmitButton" onclick="post('/create', {{email: ca_e.value, password: ca_p.value, verify: ca_v.value, agreed: ca_c.checked, bee: bee2.value}})">Create Account</button></div>
<div {A}="errorMessage" id="err"></div>"""
SCRIPT = """<script>
function show(id){ document.querySelectorAll('#signin,#create').forEach(e=>e.hidden=true); document.getElementById(id).hidden=false; }
async function post(url, body){ const r = await fetch(url,{method:'POST',body:JSON.stringify(body)}); const t = await r.text();
  if (t === 'ok') location.reload(); else document.getElementById('err').textContent = t; }
</script>"""
FORM = f"""<h2>My Information</h2>
<label for="fn">First Name*</label><input id="fn" {A}="legalNameSection_firstName" required>
<label for="ln">Last Name*</label><input id="ln" {A}="legalNameSection_lastName" required>
<label for="ph">Phone Number*</label><input id="ph" {A}="phone-number" required>
<button {A}="bottom-navigation-next-button" onclick="if(fn.value&&ln.value&&ph.value) fetch('/info',{{method:'POST',body:fn.value+'|'+ph.value}}).then(()=>location.reload())">Save and Continue</button>"""
REVIEW = f"""<h2>Review</h2><p>Check your answers.</p>
<button {A}="bottom-navigation-next-button" onclick="fetch('/sent',{{method:'POST'}}).then(()=>location.href='/jobTasks/completed/application')">Submit</button>"""
DONE = "<h2>Application submitted</h2><p>Thank you for applying.</p>"


class Workday(BaseHTTPRequestHandler):
    state: ClassVar[dict[str, Any]] = {}

    def _page(self, body: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(f"<!doctype html><title>Careers</title>{body}{SCRIPT}".encode())

    def do_GET(self):
        st = Workday.state
        if self.path.startswith("/jobTasks/completed"):
            return self._page(DONE)
        if st["view"] == "anon":
            return self._page(CHOOSER)
        if st["view"] == "unverified":
            return self._page("<p>Please verify your email: we sent you a link.</p>" + CHOOSER)
        return self._page(REVIEW if st.get("info") else FORM)

    def do_POST(self):
        st = Workday.state
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        reply = "ok"
        if self.path == "/create":
            d = json.loads(body)
            st["created"] = d
            if d["bee"]:
                reply = "robot detected"
            elif d["password"] != d["verify"] or not d["agreed"]:
                reply = "passwords differ or terms not accepted"
            else:
                st["view"] = "unverified"
        elif self.path == "/signin":
            d = json.loads(body)
            st["signins"] = st.get("signins", 0) + 1
            if d["bee"] or not st.get("verified") or d["password"] != st["created"]["password"]:
                reply = "Please verify your email first" if not st.get("verified") else "wrong password"
            else:
                st["view"] = "in"
        elif self.path == "/info":
            st["info"] = body
        elif self.path == "/sent":
            st["sent"] = st.get("sent", 0) + 1
        self.send_response(200)
        self.end_headers()
        self.wfile.write(reply.encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def site(monkeypatch):
    Workday.state = {"view": "anon"}
    monkeypatch.setattr(workday, "VERIFY_POLL_S", 0.5)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Workday)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/en-US/careers/job/1/apply"
    server.shutdown()


class NoModel:
    name = "none"

    def __init__(self):
        self.usage = Usage()

    def json(self, system, user, schema, fast=True):
        raise AssertionError("this form needs no model")

    def conversation(self, system, tools):
        raise AssertionError("this form needs no agent")


def setup_env(tmp_path: Path, url: str):
    cfg = Config(home=tmp_path, headless=True)
    db = dbm.DB(cfg.db_path)
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n")
    db.save_profile({"first_name": "Asha", "last_name": "Rao", "email": "asha@example.com", "phone": "+91 9000000000",
                     "resume_path": str(resume), "experience": []}, "resume")
    return cfg, db, db.job(db.add_job(url=url, title="Engineer", company="Acme"))


def run(cfg, db, job, mode, **kw):
    async def go():
        async with open_browser(cfg) as ctx:
            return await apply_job(ctx, job, db, NoModel(), cfg, mode, log=lambda s: None, **kw)

    return asyncio.run(go())


def test_dry_run_never_creates_an_account(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)
    out = run(cfg, db, job, "dry_run")
    assert out.status == "blocked" and "--accounts" in out.summary
    assert "created" not in Workday.state and db.accounts() == []


def test_account_created_verified_signed_in_filled_and_sent(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)

    async def user_clicks_the_link(message: str) -> None:
        assert "asha@example.com" in message
        Workday.state["verified"] = True

    async def yes(out, proof):
        return True

    out = run(cfg, db, job, "review", wait_for_user=user_clicks_the_link, confirm=yes)
    assert out.status == "submitted", (out.status, out.reason, out.summary)
    created = Workday.state["created"]
    password, _ = account_password(db, cfg.home)
    assert created["email"] == "asha@example.com" and created["password"] == password and created["bee"] == ""
    assert Workday.state["info"] == "Asha|+91 9000000000"
    assert Workday.state["sent"] == 1
    assert [a["status"] for a in db.accounts()] == ["verified"]
    assert len(password) == 16 and "SEALED" not in (db.setting("account_password") or "")  # stored encrypted
    assert password not in (db.setting("account_password") or "")


def test_a_known_account_signs_in_once_and_a_wrong_password_is_never_retried(site, tmp_path):
    cfg, db, job = setup_env(tmp_path, site)
    Workday.state.update(view="anon", verified=True, created={"password": "someone-elses"})
    db.set_account(workday.site_key(site), "asha@example.com", "verified")
    out = run(cfg, db, job, "dry_run")
    assert out.status == "blocked" and "not retried" in out.summary
    assert Workday.state["signins"] == 1

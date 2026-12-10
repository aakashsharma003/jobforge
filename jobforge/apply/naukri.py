"""Naukri: apply with Naukri's own apply request, sent from inside its page in your logged-in Chrome.

Opening the job page lets Naukri's scripts do the work JobForge must not fake: they load the job's details and send
the `nkparam` header its API checks. JobForge reads both from that traffic, then sends the one apply request the
Apply button would send, with the page's own cookies. Nothing is hard-coded, so nothing goes stale.

The request and the questionnaire format follow naukri-ninja (a working CLI): questions come back as
`jobs[i].questionnaire` (questionId, questionName, questionType, answerOption) and go back as
`applyData = {jobId: {answers: {questionId: text | [option labels]}}}`.

Naukri has no dry run: the first apply request applies at once unless the job has questions. So a dry run stops on
the job page, and only review (after your yes) or auto sends the request.
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import BrowserContext, Page

from jobforge.apply.agent import Confirm, Outcome, _done, _screenshot, open_session
from jobforge.apply.answers import resolve
from jobforge.apply.fields import Field
from jobforge.config import Config
from jobforge.db import DB
from jobforge.llm import LLM

APPLY_URL = "https://www.naukri.com/cloudgateway-workflow/workflow-services/apply-workflow/v1/apply"
LOGIN_URL = "https://www.naukri.com/nlogin/login"
GAP_S = (40.0, 110.0)  # auto mode: a random pause between two Naukri applications
HEADERS = {"accept": "application/json", "content-type": "application/json", "appid": "121", "systemid": "Naukri",
           "clientid": "d3skt0p", "gid": "LOCATION,INDUSTRY,EDUCATION,FAREA_ROLE", "x-requested-with": "XMLHttpRequest"}
EXPIRED = re.compile(r"(job|this posting) (has )?expired|no longer (accepting|available)|job (is )?closed", re.IGNORECASE)
KINDS = {"Text Box": "text", "Radio Button": "select", "List Menu": "select", "Check Box": "checkboxes"}
_last_sent = 0.0


def is_naukri(url: str) -> bool:
    host = (urlsplit(url or "").hostname or "").lower()
    return host == "naukri.com" or host.endswith(".naukri.com")


def job_id(url: str) -> str:
    """"…-coforge-noida-5-to-10-years-261126033639" -> "261126033639" (or a jobId=… parameter)."""
    parts = urlsplit(url or "")
    if (q := parse_qs(parts.query).get("jobId")) and q[0].isdigit():
        return q[0]
    m = re.search(r"-(\d{9,})/?$", parts.path)
    return m.group(1) if m else ""


async def logged_in(ctx: BrowserContext) -> str:
    """The access token of your Naukri session in this Chrome profile, or ""."""
    cookies = await ctx.cookies("https://www.naukri.com")
    return next((c["value"] for c in cookies if c["name"] == "nauk_at" and c["value"]), "")


# ---- questionnaire -----------------------------------------------------------------------------------------------
def to_fields(questionnaire: list[dict[str, Any]]) -> list[Field]:
    """Naukri's questions as the fields the answer engine already knows (every question counts as required)."""
    out = []
    for q in questionnaire:
        options = [str(v) for v in (q.get("answerOption") or {}).values() if str(v).strip()]
        kind = KINDS.get(q.get("questionType") or "", "text")
        if kind != "text" and not options:
            kind = "text"
        out.append(Field(ref=str(q.get("questionId")), kind=kind, label=str(q.get("questionName") or "").strip(),
                         required=True, options=options))
    return out


def to_answers(fields: list[Field], values: dict[str, str]) -> dict[str, Any]:
    """Answers in Naukri's form: text for a text box, a list of option labels for a choice."""
    out: dict[str, Any] = {}
    for f in fields:
        v = values.get(f.ref, "")
        if f.kind == "checkboxes":
            out[f.ref] = [p.strip() for p in v.split(";") if p.strip()]
        elif f.kind == "select":
            out[f.ref] = [v] if v else []
        else:
            out[f.ref] = v
    return out


# ---- the request ----------------------------------------------------------------------------------------------------
def apply_body(jid: str, details: dict[str, Any] | None, apply_data: dict[str, Any] | None = None) -> dict[str, Any]:
    sid = str(int(time.time() * 1000))
    skills = ((details or {}).get("jobDetails") or {}).get("keySkills") or {}
    names = lambda key: [s.get("label") for s in skills.get(key) or [] if isinstance(s, dict) and s.get("label")]
    body: dict[str, Any] = {"strJobsarr": [jid]}
    if apply_data:
        body["applyData"] = apply_data
    body.update({"logstr": f"--drecomm_profile-2-F-0-1--{sid}-", "flowtype": "show", "crossdomain": True, "jquery": 1,
                 "rdxMsgId": "", "chatBotSDK": True, "mandatory_skills": names("preferred"),
                 "optional_skills": names("other"), "applyTypeId": "107", "closebtn": "y",
                 "applySrc": "drecomm_profile", "sid": sid, "mid": ""})
    return body


async def post_apply(page: Page, token: str, nkparam: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Sends the apply request from inside the Naukri page (its cookies, its origin). Returns (HTTP status, JSON)."""
    headers = {**HEADERS, "authorization": f"Bearer {token}", **({"nkparam": nkparam} if nkparam else {})}
    got = await page.evaluate(
        """async ([url, headers, body]) => {
            const r = await fetch(url, {method: "POST", headers, body: JSON.stringify(body), credentials: "include"});
            let data = {};
            try { data = await r.json(); } catch (e) {}
            return [r.status, data];
        }""", [APPLY_URL, headers, body])
    return int(got[0]), got[1] or {}


def read_reply(http: int, data: dict[str, Any], jid: str) -> tuple[str, str, list[dict[str, Any]]]:
    """("applied" | "questions" | "already" | "login" | "error", message, questionnaire)."""
    if http in (401, 403):
        return "login", data.get("message") or f"HTTP {http}", []
    jobs = data.get("jobs") or []
    mine = next((j for j in jobs if str(j.get("jobId")) == jid), jobs[0] if jobs else {})
    message = str(mine.get("message") or data.get("message") or "")
    if mine.get("questionnaire"):
        return "questions", message, mine["questionnaire"]
    if mine.get("status") == 200:
        return "applied", message or "applied", []
    if re.search(r"already applied", message + json.dumps(data)[:2000], re.IGNORECASE):
        return "already", message or "already applied", []
    return "error", message or f"HTTP {http}: {json.dumps(data)[:300]}", []


# ---- one job ------------------------------------------------------------------------------------------------------
async def apply_job(ctx: BrowserContext, job: Any, db: DB, llm: LLM, cfg: Config, mode: str,
                    confirm: Confirm | None = None, log: Callable[[str], None] = print,
                    company_site: Callable[[dict[str, Any]], Any] | None = None) -> Outcome:
    """`company_site`: what to do with a job whose Apply leads to the company's own site (the form engine)."""
    jid = job_id(job["url"])
    seen: dict[str, Any] = {"nkparam": "", "details": None}

    def on_request(req) -> None:
        if not seen["nkparam"] and "naukri.com" in req.url and (v := req.headers.get("nkparam")):
            seen["nkparam"] = v

    async def on_response(resp) -> None:
        if jid and f"/jobapi/v4/job/{jid}" in resp.url and seen["details"] is None:
            try:
                seen["details"] = await resp.json()
            except Exception:  # noqa: BLE001  Read below from the page instead.
                seen["details"] = {}

    ctx.on("request", on_request)
    ctx.on("response", on_response)
    try:
        if not jid:
            return Outcome("failed", "bad_url", f"no Naukri job id in {job['url']}")
        token = await logged_in(ctx)
        if not token:
            return Outcome("blocked", "login", "not logged in to Naukri: run `jobforge login naukri` once")
        s = await open_session(ctx, job, db, cfg)
        if isinstance(s, Outcome):
            return s
        try:
            return await _apply(s, ctx, job, jid, seen, db, llm, cfg, mode, confirm, log, company_site)
        finally:
            await s.browser.page.close()
    finally:
        ctx.remove_listener("request", on_request)
        ctx.remove_listener("response", on_response)


async def _apply(s, ctx, job, jid, seen, db, llm, cfg, mode, confirm, log, company_site) -> Outcome:
    global _last_sent
    page = s.browser.page
    for _ in range(10):  # the details request and a first API call (for nkparam) come with the page's scripts
        if seen["details"] is not None and seen["nkparam"]:
            break
        await asyncio.sleep(1)
    details = seen["details"] or {}
    (s.proof / "naukri_job.json").write_text(json.dumps(details, indent=2)[:200000], encoding="utf-8")
    text = await page.inner_text("body")
    buttons = [t.strip() for t in await page.locator("button").all_inner_texts() if t.strip()]
    s.transcript.append(f"[naukri] job {jid} nkparam={'yes' if seen['nkparam'] else 'no'} "
                        f"details={'yes' if details else 'no'} buttons={buttons[:12]}")
    log(f"  · Naukri job {jid}: details {'read' if details else 'not seen'}, "
        f"nkparam {'captured' if seen['nkparam'] else 'not seen'}")
    jd = details.get("jobDetails") or {}
    redirect = jd.get("applyRedirectUrl") or ""
    if any(re.fullmatch(r"applied", b, re.IGNORECASE) for b in buttons):
        return _done(Outcome("submitted", "already applied on Naukri", "Naukri shows this job as applied"),
                     s.proof, s.transcript, s.started)
    if EXPIRED.search(text) and not any(re.fullmatch(r"apply", b, re.IGNORECASE) for b in buttons):
        return _done(Outcome("blocked", "closed", "the posting is closed"), s.proof, s.transcript, s.started)
    if redirect or any(re.search(r"company site", b, re.IGNORECASE) for b in buttons):
        if not redirect:
            return _done(Outcome("blocked", "company_site", "Apply leads to the company's site, link not found"),
                         s.proof, s.transcript, s.started)
        log(f"  · Naukri: Apply leads to the company's site: {redirect[:90]}")
        s.transcript.append(f"[naukri] company site {redirect}")
        _done(Outcome("blocked", "company_site", redirect), s.proof, s.transcript, s.started)
        if company_site is None:
            return Outcome("blocked", "company_site", redirect, proof=str(s.proof))
        return await company_site({**dict(job), "url": redirect})
    if not any(re.fullmatch(r"apply", b, re.IGNORECASE) for b in buttons):
        return _done(Outcome("blocked", "not_a_form", f"no Apply button on the page (buttons: {buttons[:8]})"),
                     s.proof, s.transcript, s.started)

    await _screenshot(s.browser, s.proof / "filled.png")
    out = Outcome("ready", "none", f"Naukri Apply for {job['title']} @ {job['company']} (job {jid}). Naukri shows "
                  "any screening questions only after Apply; they are answered from your info and shown first.")
    if mode == "dry_run":
        out.reason = "dry_run"
        return _done(out, s.proof, s.transcript, s.started)
    if mode == "review" and not (confirm and await confirm(out, s.proof)):
        out.reason = "not_approved"
        return _done(out, s.proof, s.transcript, s.started)
    if mode == "auto":
        if db.sent_today() >= cfg.daily_cap:
            out.reason = "daily_cap"
            return _done(out, s.proof, s.transcript, s.started)
        if (wait := random.uniform(*GAP_S) - (time.monotonic() - _last_sent)) > 0 and _last_sent:
            log(f"  · waiting {wait:.0f}s before the next Naukri application")
            await asyncio.sleep(wait)

    token = await logged_in(ctx)
    http, data = await post_apply(page, token, seen["nkparam"], apply_body(jid, details))
    _last_sent = time.monotonic()
    (s.proof / "naukri_reply1.json").write_text(json.dumps(data, indent=2)[:200000], encoding="utf-8")
    kind, message, questionnaire = read_reply(http, data, jid)
    s.transcript.append(f"[naukri] apply -> HTTP {http} {kind}: {message[:200]}")
    if kind == "questions":
        return await _questions(s, ctx, job, jid, details, seen["nkparam"], questionnaire, db, llm, mode, confirm,
                                log)
    return _done(_result(kind, message), s.proof, s.transcript, s.started)


async def _questions(s, ctx, job, jid, details, nkparam, questionnaire, db, llm, mode, confirm, log) -> Outcome:
    fields = to_fields(questionnaire)
    log(f"  · Naukri asks {len(fields)} question(s)")
    res = await asyncio.to_thread(resolve, fields, s.profile, s.resume_text, job, db, llm)
    record = [{"question": f.label, "answer": res.answers[f.ref].value, "source": res.answers[f.ref].source,
               "inferred": res.answers[f.ref].inferred, "result": "ok"} for f in fields if f.ref in res.answers]
    missing = res.missing + [q for q in res.unanswered if q not in res.missing]
    for r in record:
        log(f"  · {r['question'][:45]:45} ← {r['answer'][:40]} [{r['source']}]")
    if missing:  # never sent half-answered: the questions wait for you
        for q in missing:
            db.ask_later(q, job["id"])
        return _done(Outcome("needs_input", "missing_info", "questions only you can answer", answers=record,
                             missing=missing), s.proof, s.transcript, s.started)
    out = Outcome("ready", "none", f"Naukri's questions for job {jid}, answered", answers=record)
    if mode == "review" and not (confirm and await confirm(out, s.proof)):
        out.reason = "not_approved"
        return _done(out, s.proof, s.transcript, s.started)
    for f in fields:  # the same question gets the same answer next time, without the model
        a = res.answers[f.ref]
        if a.source == "ai":
            db.remember(f.label, a.value, "ai")
    answers = to_answers(fields, {ref: a.value for ref, a in res.answers.items()})
    token = await logged_in(ctx)
    http, data = await post_apply(s.browser.page, token, nkparam, apply_body(jid, details, {jid: {"answers": answers}}))
    (s.proof / "naukri_reply2.json").write_text(json.dumps(data, indent=2)[:200000], encoding="utf-8")
    kind, message, _ = read_reply(http, data, jid)
    s.transcript.append(f"[naukri] answers -> HTTP {http} {kind}: {message[:200]}")
    if kind == "questions":
        kind, message = "error", "Naukri asked its questions again after the answers were sent"
    out = _result(kind, message)
    out.answers = record
    return _done(out, s.proof, s.transcript, s.started)


def _result(kind: str, message: str) -> Outcome:
    if kind == "applied":
        return Outcome("submitted", "", f"Naukri: {message}")
    if kind == "already":
        return Outcome("submitted", "already applied", f"Naukri: {message}")
    if kind == "login":
        return Outcome("blocked", "login", f"Naukri refused the session ({message}): run `jobforge login naukri`")
    return Outcome("unconfirmed", message[:200], f"Naukri's reply was not a clear yes: {message}")

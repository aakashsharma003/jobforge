"""The desktop app's backend: JobForge as a local HTTP + WebSocket API (`jobforge serve`).

Local only: it listens on 127.0.0.1, and every request carries the token the app generated at start
(`Authorization: Bearer <token>`, or `?token=` where a header cannot be set: images, the WebSocket).

One event stream (/api/events) carries everything live: apply progress, the review question, background tasks.
Secrets (API keys, the Gmail app password, the account password) are stored by the backend and never returned,
except the account password when you ask to reveal it.
"""

from __future__ import annotations

import asyncio
import contextlib
import imaplib
import os
import re
import secrets
import shutil
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import (
    Depends,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from jobforge import config as config_mod
from jobforge import db as dbm
from jobforge import me
from jobforge.config import PROVIDERS, ConfigError
from jobforge.sites import PLATFORM_INFO, POPULAR, allowed, blocked_by, found_on, platform_of
from jobforge.system import chrome_path

VERSION = "0.2.0"
ORIGINS = ["tauri://localhost", "http://tauri.localhost", "https://tauri.localhost", "http://localhost:1420",
           "http://127.0.0.1:1420"]
STATUSES = ("new", "ranked", "skipped", "duplicate", "queued", "ready", "needs_input", "blocked", "submitted", "closed",
            "unconfirmed", "failed")
EDITABLE = {"provider": str, "model": str, "fast_model": str, "base_url": str, "daily_cap": int, "min_score": int,
            "skip_companies": list, "skip_platforms": list, "headless": bool, "live_view": bool, "live_dwell_ms": int,
            "search_titles": list, "search_location": str, "failure_log": bool}
ONBOARDED = "onboarded"
REQUIRED_DETAILS = (("first_name", "First name"), ("last_name", "Last name"), ("email", "Email"), ("phone", "Phone"))


def mail_problem(error: Exception) -> str:
    """What went wrong signing in to Gmail, in words a person can act on."""
    text = str(error)
    if isinstance(error, OSError) and not isinstance(error, imaplib.IMAP4.error):
        return "Couldn't reach Gmail. Check your internet connection (or a firewall blocking port 993) and try again."
    if "Application-specific password required" in text:
        return "Gmail wants an app password here, not your normal password. Make one at myaccount.google.com/apppasswords."
    if "AUTHENTICATIONFAILED" in text or "Invalid credentials" in text:
        return ("Gmail said the address or app password is wrong. Copy the 16 letters again, or make a new app "
                "password. (Changing your Google password cancels old app passwords.)")
    if "IMAP" in text and ("disabled" in text or "not enabled" in text):
        return "IMAP is off for this account. Turn it on in Gmail: Settings, See all settings, Forwarding and POP/IMAP."
    return f"Gmail refused the sign-in: {text[:200]}"


# ---- live events ------------------------------------------------------------------------------------------------
class Hub:
    """Publishes events to every open WebSocket; keeps the last few for a window that connects late."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.subscribers: set[asyncio.Queue] = set()
        self.recent: deque[dict[str, Any]] = deque(maxlen=400)
        self.seq = 0

    def publish(self, kind: str, data: dict[str, Any]) -> None:
        """Safe from any thread."""
        if self.loop is None:
            return
        if self._in_loop():
            self._publish(kind, data)
        else:  # a search or rank thread
            self.loop.call_soon_threadsafe(self._publish, kind, data)

    def _in_loop(self) -> bool:
        try:
            return asyncio.get_running_loop() is self.loop
        except RuntimeError:
            return False

    def _publish(self, kind: str, data: dict[str, Any]) -> None:
        self.seq += 1
        event = {"seq": self.seq, "kind": kind, "data": data, "at": time.time()}
        self.recent.append(event)
        for q in list(self.subscribers):
            with contextlib.suppress(asyncio.QueueFull):
                q.put_nowait(event)


# ---- background tasks: search, rank, resume import --------------------------------------------------------------
class Tasks:
    def __init__(self, hub: Hub) -> None:
        self.hub = hub
        self.state: dict[str, dict[str, Any]] = {}
        self._running: set[asyncio.Task] = set()

    def running(self, kind: str) -> bool:
        return bool(self.state.get(kind, {}).get("running"))

    def start(self, kind: str, label: str, work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        if self.running(kind):
            raise HTTPException(409, f"{kind} is already running")
        st = {"kind": kind, "label": label, "running": True, "started": time.time(), "finished": None,
              "result": None, "error": None}
        self.state[kind] = st
        self.hub.publish("task", st)

        async def go() -> None:
            try:
                st["result"] = await asyncio.to_thread(work)
            except Exception as error:  # noqa: BLE001  Reported to the app, never a crash.
                st["error"] = str(error) or type(error).__name__
            finally:
                st["running"], st["finished"] = False, time.time()
                self.hub.publish("task", st)
                self.hub.publish("data_changed", {"what": kind})

        task = asyncio.ensure_future(go())
        self._running.add(task)  # held until done: the event loop keeps only weak references to tasks
        task.add_done_callback(self._running.discard)
        return st


# ---- request bodies --------------------------------------------------------------------------------------------
class AddJob(BaseModel):
    url: str
    title: str = ""
    company: str = ""


class JobPatch(BaseModel):
    status: str


class SearchBody(BaseModel):
    titles: list[str] = Field(default_factory=list)
    location: str = ""
    sites: list[str] = Field(default_factory=lambda: ["naukri", "linkedin", "indeed"])
    per_title: int = Field(30, ge=1, le=200)
    hours_old: int = Field(72, ge=1, le=24 * 60)


class RankBody(BaseModel):
    limit: int = Field(200, ge=1, le=2000)


class ApplyBody(BaseModel):
    job_ids: list[str] = Field(default_factory=list)
    top: int = Field(5, ge=1, le=100)
    mode: str = "review"
    accounts: bool | None = None
    engine: str = "fill"


class Decision(BaseModel):
    send: bool


class AnswerBody(BaseModel):
    question: str
    answer: str


class KeyBody(BaseModel):
    provider: str
    key: str


class MailBody(BaseModel):
    address: str
    app_password: str


# ---- the app ---------------------------------------------------------------------------------------------------
class Backend:
    """Everything one running backend holds: settings, the database, the browser, the apply run."""

    def __init__(self, home: Path | None = None) -> None:
        from jobforge.apply.runner import BrowserHost

        self.cfg = config_mod.load(home)
        self.db = self._db()
        self.hub = Hub()
        self.tasks = Tasks(self.hub)
        self.browser = BrowserHost(self.cfg)
        self.runner = None
        self.run_task: asyncio.Task | None = None
        self.review: dict[str, Any] | None = None  # the application waiting for your Send/Skip
        self._decision: asyncio.Future | None = None
        self.sync_error = ""

    def _db(self) -> dbm.DB:
        """A fresh connection: one per thread of work (SQLite connections are not shared across threads here)."""
        return dbm.DB(self.cfg.db_path)

    def sync_info(self) -> None:
        """my_info.yaml read in again: your edits there apply without restarting the app."""
        try:
            me.sync(self.db, self.cfg.resume)
            self.sync_error = ""
        except me.InfoError as error:
            self.sync_error = str(error)

    def llm(self):
        from jobforge.llm import LLM, LLMError

        try:
            return LLM(self.cfg)
        except (ConfigError, LLMError) as error:
            raise HTTPException(400, f"AI provider: {error}") from error


def create_app(token: str, home: Path | None = None) -> FastAPI:
    be = Backend(home)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        be.hub.loop = asyncio.get_running_loop()
        be.sync_info()
        yield
        if be.runner:
            await be.runner.cancel()
        await be.browser.close()

    app = FastAPI(title="JobForge", version=VERSION, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["*"], allow_headers=["*"])
    app.state.backend = be

    def auth(request: Request) -> None:
        given = request.headers.get("authorization", "").removeprefix("Bearer ").strip() or \
            request.query_params.get("token", "")
        if not secrets.compare_digest(given, token):
            raise HTTPException(401, "bad token")

    guard = [Depends(auth)]

    # ---- overview ------------------------------------------------------------------------------------------------
    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "version": VERSION}

    @app.get("/api/overview", dependencies=guard)
    async def overview() -> dict[str, Any]:
        db = be.db
        stored = db.profile()
        prof = stored[0] if stored else None
        outcomes = {r["outcome"]: r["n"] for r in db.conn.execute(
            "SELECT outcome, COUNT(*) n FROM applications WHERE mode != 'dry_run' GROUP BY outcome")}
        week = db.conn.execute("SELECT COUNT(*) FROM applications WHERE outcome IN ('submitted','unconfirmed') "
                               "AND mode != 'dry_run' AND at >= datetime('now','-7 days')").fetchone()[0]
        by_day = [dict(r) for r in db.conn.execute(
            "SELECT substr(at,1,10) day, SUM(outcome IN ('submitted','unconfirmed')) sent, COUNT(*) tried "
            "FROM applications WHERE at >= date('now','-13 days') GROUP BY day ORDER BY day")]
        try:
            spec = be.cfg.provider_spec()
            ai = {"provider": spec.name, "model": be.cfg.model or spec.model, "ok": True, "error": ""}
        except ConfigError as error:
            ai = {"provider": "", "model": "", "ok": False, "error": str(error)}
        from jobforge.mail import Mailbox

        rows = db.conn.execute("SELECT url, source, score FROM jobs WHERE status IN ('ranked','ready')").fetchall()
        ready_now = sum(1 for url, source, score in rows
                        if (score or 0) >= be.cfg.min_score and allowed(url, be.cfg.skip_platforms, source))
        return {
            "ready_now": ready_now, "skip_platforms": be.cfg.skip_platforms,
            "profile": None if not prof else {
                "name": f"{prof.get('first_name', '')} {prof.get('last_name', '')}".strip(),
                "title": prof.get("current_title") or "", "years": prof.get("total_years_experience"),
                "email": prof.get("email") or "", "targets": prof.get("target_titles") or []},
            "counts": db.counts(), "outcomes": outcomes, "sent_today": db.sent_today(), "sent_week": week,
            "by_day": by_day, "daily_cap": be.cfg.daily_cap, "min_score": be.cfg.min_score,
            "pending_questions": len(db.pending()), "ai": ai,
            "mailbox": Mailbox.from_store(db, be.cfg.home) is not None, "info_error": be.sync_error,
            "run": run_state(), "tasks": be.tasks.state, "review": be.review,
        }

    # ---- jobs ----------------------------------------------------------------------------------------------------
    @app.get("/api/jobs", dependencies=guard)
    async def list_jobs(status: str | None = None, q: str = "", source: str = "", min_score: int | None = None,
                        sort: str = "score", limit: int = Query(100, le=1000), offset: int = 0) -> dict[str, Any]:
        # Only fixed SQL text is built here; every value the app sends goes in as a parameter.
        where, args = [], []
        if status:
            wanted = [s for s in status.split(",") if s in STATUSES]
            where.append(f"j.status IN ({','.join('?' * len(wanted)) or 'NULL'})")
            args += wanted
        if q:
            where.append("(j.title LIKE ? OR j.company LIKE ? OR j.location LIKE ?)")
            args += [f"%{q}%"] * 3
        if source:
            where.append("j.source = ?")
            args.append(source)
        if min_score is not None:
            where.append("j.score >= ?")
            args.append(min_score)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        order = {"score": "j.score IS NULL, j.score DESC, j.found_at DESC", "new": "j.found_at DESC",
                 "company": "j.company COLLATE NOCASE, j.title"}.get(sort, "j.score DESC")
        total = be.db.conn.execute(f"SELECT COUNT(*) FROM jobs j{clause}", args).fetchone()[0]
        rows = be.db.conn.execute(
            "SELECT j.id, j.title, j.company, j.location, j.url, j.source, j.score, j.score_reason, j.status, "
            "j.found_at, j.posted_at, (SELECT outcome FROM applications a WHERE a.job_id=j.id ORDER BY a.id DESC "
            f"LIMIT 1) last_outcome FROM jobs j{clause} ORDER BY {order} LIMIT ? OFFSET ?",
            [*args, limit, offset]).fetchall()
        sources = [r[0] for r in be.db.conn.execute("SELECT DISTINCT source FROM jobs WHERE source != ''")]
        return {"items": [dict(r) | job_platform(r) for r in rows], "total": total,
                "sources": sources}

    @app.get("/api/jobs/{jid}", dependencies=guard)
    async def get_job(jid: str) -> dict[str, Any]:
        job = be.db.job(jid)
        if not job:
            raise HTTPException(404, "no such job")
        apps = [dict(r) for r in be.db.conn.execute(
            "SELECT * FROM applications WHERE job_id=? ORDER BY id DESC", (jid,))]
        for a in apps:
            a["screenshot"] = proof_url(a.get("proof"), "filled.png")
        return dict(job) | job_platform(job) | {"applications": apps}

    @app.post("/api/jobs", dependencies=guard)
    async def add_job(body: AddJob) -> dict[str, Any]:
        if not re.match(r"^https?://", body.url.strip()):
            raise HTTPException(400, "a job link starts with http:// or https://")
        jid = be.db.add_job(url=body.url.strip(), title=body.title or "(title not given)",
                            company=body.company or "(company not given)", source="manual")
        if jid is None:
            raise HTTPException(409, "this job is already in your list")
        be.db.set_job(jid, status=dbm.RANKED, score=100, score_reason="added by you")
        be.hub.publish("data_changed", {"what": "jobs"})
        return {"id": jid}

    @app.patch("/api/jobs/{jid}", dependencies=guard)
    async def patch_job(jid: str, body: JobPatch) -> dict[str, Any]:
        if body.status not in STATUSES:
            raise HTTPException(400, f"status must be one of {', '.join(STATUSES)}")
        if not be.db.job(jid):
            raise HTTPException(404, "no such job")
        be.db.set_job(jid, status=body.status)
        be.hub.publish("data_changed", {"what": "jobs"})
        return {"ok": True}

    # ---- search, rank, resume ------------------------------------------------------------------------------------
    @app.post("/api/tasks/search", dependencies=guard)
    async def search(body: SearchBody) -> dict[str, Any]:
        titles = [t.strip() for t in body.titles if t.strip()] or list(be.cfg.search_titles)
        if not titles:
            stored = be.db.profile()
            if not stored:
                raise HTTPException(400, "add your resume first, or give job titles")
            titles = stored[0]["target_titles"][:4]
        body.location = body.location.strip() or be.cfg.search_location or "India"

        def work() -> dict[str, Any]:
            from jobforge.discover import search as run

            res = run(be._db(), titles, body.location, tuple(body.sites), body.per_title, body.hours_old)
            return {"found": res.found, "added": res.added, "duplicates": res.duplicates, "errors": res.errors}

        return be.tasks.start("search", f"Searching {', '.join(titles)} in {body.location}", work)

    @app.post("/api/tasks/rank", dependencies=guard)
    async def rank(body: RankBody) -> dict[str, Any]:
        llm = be.llm()

        def work() -> dict[str, Any]:
            from jobforge.rank import rank as run

            res = run(be._db(), llm, be.cfg, body.limit)
            return {"ranked": res.ranked, "gated": res.gated, "failed": res.failed,
                    "tokens": llm.usage.input_tokens + llm.usage.output_tokens}

        return be.tasks.start("rank", "Ranking new jobs against your profile", work)

    @app.post("/api/tasks/resume", dependencies=guard)
    async def resume(file: UploadFile = File(...)) -> dict[str, Any]:  # noqa: B008
        name = Path(file.filename or "resume.pdf").name
        if not name.lower().endswith(".pdf"):
            raise HTTPException(400, "The resume must be a PDF. Export it as PDF from Word or Google Docs first.")
        llm = be.llm()  # no AI set up: say so before anything is written
        data = await file.read()
        if not data.startswith(b"%PDF"):
            raise HTTPException(400, "That file isn't a real PDF (it may be renamed). Export the resume as PDF again.")
        if len(data) > 15 * 2**20:
            raise HTTPException(400, "That PDF is over 15 MB. A resume is usually under 1 MB: export it without images.")
        folder = be.cfg.home / "resume"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        tmp = folder / f".{name}.uploading"
        tmp.write_bytes(data)
        old_info = me.path_for(be.cfg.resume) if be.cfg.resume else None

        def work() -> dict[str, Any]:
            from jobforge.profile import import_resume, resume_text

            try:
                resume_text(tmp)
            except ValueError as error:
                tmp.unlink(missing_ok=True)
                raise ValueError("This PDF has almost no text, so it's probably a scanned image. "
                                 "Upload a PDF made from Word or Google Docs instead.") from error
            except Exception as error:
                tmp.unlink(missing_ok=True)
                raise ValueError(f"Couldn't open this PDF ({str(error)[:120]}). Is it password-protected?") from error
            tmp.replace(target)
            db = be._db()
            profile = import_resume(db, llm, target)
            be.cfg.resume = str(target.resolve())
            be.cfg.save()
            # Your details and answers stay with you, not with one resume file: bring them along, then apply them.
            new_info = me.path_for(be.cfg.resume)
            if old_info and new_info and old_info.is_file() and not new_info.exists() and old_info != new_info:
                shutil.copy2(old_info, new_info)
            with contextlib.suppress(me.InfoError):
                me.sync(db, be.cfg.resume)
            stored = db.profile()
            profile = stored[0] if stored else profile
            return {"name": f"{profile.get('first_name', '')} {profile.get('last_name', '')}".strip(),
                    "skills": profile.get("skills", [])[:25], "targets": profile.get("target_titles", []),
                    "experience": len(profile.get("experience") or []), "education": len(profile.get("education") or [])}

        return be.tasks.start("resume", f"Reading {name}", work)

    @app.get("/api/tasks", dependencies=guard)
    async def tasks() -> dict[str, Any]:
        return be.tasks.state

    # ---- applying ------------------------------------------------------------------------------------------------
    def run_state() -> dict[str, Any]:
        if be.runner is None:
            return {"running": False, "results": [], "total": 0, "index": 0, "job": None, "mode": "",
                    "stopping": False, "paused": False, "your_turn": False}
        state = be.runner.state.public(be.browser.view)
        state["results"] = [r | {"screenshot": proof_url(r.get("proof"), "filled.png")} for r in state["results"]]
        return state

    @app.post("/api/apply", dependencies=guard)
    async def apply(body: ApplyBody) -> dict[str, Any]:
        from jobforge.apply.runner import MODES, Runner, pick_targets

        if body.mode not in MODES:
            raise HTTPException(400, f"mode must be one of {', '.join(MODES)}")
        if be.run_task and not be.run_task.done():
            raise HTTPException(409, "an apply run is already going: one at a time")
        be.sync_info()
        if be.sync_error:
            raise HTTPException(400, f"my_info.yaml: {be.sync_error}")
        run_db = be._db()
        targets = pick_targets(run_db, be.cfg, body.job_ids, body.top)
        if not targets:
            off = f" (switched off: {', '.join(be.cfg.skip_platforms)})" if be.cfg.skip_platforms else ""
            raise HTTPException(400, "nothing to apply to: rank jobs first, pick some, or switch a platform back on" + off)
        llm = be.llm()

        async def decide(out, proof: Path, job) -> bool:
            from jobforge.apply.runner import job_dict

            be._decision = asyncio.get_running_loop().create_future()
            be.review = {"job": job_dict(job), "summary": out.summary, "answers": out.answers,
                         "screenshot": proof_url(str(proof), "filled.png"), "asked_at": time.time()}
            be.hub.publish("review", be.review)
            try:
                return bool(await be._decision)
            finally:
                be.review, be._decision = None, None
                be.hub.publish("review", None)

        def emit(kind: str, data: dict[str, Any]) -> None:
            if kind == "job_done" and data.get("proof"):
                data = data | {"screenshot": proof_url(data["proof"], "filled.png")}
            if kind == "run_state":
                data = run_state()
            be.hub.publish(kind, data)
            if kind in ("job_done", "run_done"):
                be.hub.publish("data_changed", {"what": "jobs"})

        be.runner = Runner(be.cfg, run_db, llm, be.browser, emit, decide, body.engine)
        be.run_task = asyncio.ensure_future(be.runner.run(targets, body.mode, body.accounts))
        be.run_task.add_done_callback(lambda _: run_db.conn.close())  # each run has its own connection
        return {"started": True, "total": len(targets)}

    @app.get("/api/apply", dependencies=guard)
    async def apply_state() -> dict[str, Any]:
        return run_state() | {"review": be.review}

    @app.post("/api/apply/review", dependencies=guard)
    async def review(body: Decision) -> dict[str, Any]:
        if be._decision is None or be._decision.done():
            raise HTTPException(409, "no application is waiting for your decision")
        be._decision.set_result(body.send)
        return {"ok": True}

    @app.post("/api/apply/stop", dependencies=guard)
    async def stop(now: bool = False) -> dict[str, Any]:
        if be.runner is None or not be.runner.state.running:
            raise HTTPException(409, "nothing is running")
        if be._decision is not None and not be._decision.done():
            be._decision.set_result(False)  # a stop is never a yes
        if now:
            await be.runner.cancel()
        else:
            be.runner.stop()
        return {"ok": True}

    @app.post("/api/apply/{signal}", dependencies=guard)
    async def pause(signal: str) -> dict[str, Any]:
        if signal not in ("pause", "resume", "continue"):
            raise HTTPException(404, "unknown")
        if be.browser.view is None:
            raise HTTPException(409, "the live view is off")
        await be.browser.view.signal(signal)
        be.hub.publish("run_state", run_state())
        return {"ok": True}

    # ---- questions and answers -----------------------------------------------------------------------------------
    @app.get("/api/questions", dependencies=guard)
    async def questions() -> list[dict[str, Any]]:
        rows = be.db.conn.execute(
            "SELECT p.key, p.question, p.job_id, p.asked_at, j.title, j.company FROM pending_questions p "
            "LEFT JOIN jobs j ON j.id = p.job_id ORDER BY p.asked_at").fetchall()
        return [dict(r) for r in rows]

    @app.post("/api/questions", dependencies=guard)
    async def answer_question(body: AnswerBody) -> dict[str, Any]:
        if not body.question.strip() or not body.answer.strip():
            raise HTTPException(400, "a question and an answer are needed")
        be.db.remember(body.question, body.answer.strip(), "user")
        requeued = 0
        if not be.db.pending():  # every question answered: the jobs that waited on them go back in the queue
            for job in be.db.jobs(dbm.NEEDS_INPUT, limit=1000):
                be.db.set_job(job["id"], status=dbm.RANKED)
                requeued += 1
        be.hub.publish("data_changed", {"what": "questions"})
        return {"ok": True, "requeued": requeued}

    @app.delete("/api/questions/{key}", dependencies=guard)
    async def dismiss_question(key: str) -> dict[str, Any]:
        with be.db.tx() as c:
            c.execute("DELETE FROM pending_questions WHERE key=?", (key,))
        be.hub.publish("data_changed", {"what": "questions"})
        return {"ok": True}

    @app.get("/api/answers", dependencies=guard)
    async def answers() -> list[dict[str, Any]]:
        return [dict(r) for r in be.db.answers()]

    @app.put("/api/answers", dependencies=guard)
    async def put_answer(body: AnswerBody) -> dict[str, Any]:
        if not body.question.strip():
            raise HTTPException(400, "a question is needed")
        be.db.remember(body.question, body.answer.strip(), "user")
        return {"ok": True}

    @app.delete("/api/answers/{key}", dependencies=guard)
    async def delete_answer(key: str) -> dict[str, Any]:
        with be.db.tx() as c:
            c.execute("DELETE FROM answers WHERE key=?", (key,))
        return {"ok": True}

    # ---- profile, accounts, history ------------------------------------------------------------------------------
    @app.get("/api/profile", dependencies=guard)
    async def profile() -> dict[str, Any]:
        be.sync_info()
        stored = be.db.profile()
        info = me.path_for(be.cfg.resume) if be.cfg.resume else None
        return {"profile": stored[0] if stored else None, "resume": be.cfg.resume,
                "my_info": str(info) if info else "", "info_error": be.sync_error}

    @app.get("/api/accounts", dependencies=guard)
    async def accounts() -> list[dict[str, Any]]:
        return [dict(r) for r in be.db.accounts()]

    @app.post("/api/accounts/password", dependencies=guard)
    async def reveal_password() -> dict[str, Any]:
        from jobforge.secret import account_password

        password, new = account_password(be.db, be.cfg.home)
        return {"password": password, "new": new}

    @app.get("/api/history", dependencies=guard)
    async def history(limit: int = Query(100, le=1000)) -> list[dict[str, Any]]:
        out = []
        for r in be.db.applications(limit):
            row = dict(r)
            row["screenshot"] = proof_url(row.get("proof"), "filled.png")
            out.append(row)
        return out

    @app.get("/api/proof/{rest:path}", dependencies=guard)
    async def proof(rest: str) -> FileResponse:
        base = be.cfg.proof_dir.resolve()
        target = (base / rest).resolve()
        if base not in target.parents or not target.is_file():  # never a file outside the proof folder
            raise HTTPException(404, "not found")
        return FileResponse(target)

    def proof_url(folder: str | None, name: str) -> str:
        """The screenshot of a try: the filled form, or the page after sending (the agent engine names it so)."""
        if not folder:
            return ""
        for candidate in (name, "after-submit.png", "filled.png"):
            path = Path(folder) / candidate
            try:
                rel = path.resolve().relative_to(be.cfg.proof_dir.resolve())
            except ValueError:
                return ""
            if path.is_file():
                return f"/api/proof/{rel.as_posix()}"
        return ""

    # ---- settings ------------------------------------------------------------------------------------------------
    @app.get("/api/settings", dependencies=guard)
    async def get_settings() -> dict[str, Any]:
        from jobforge.mail import ADDRESS

        providers = []
        for name, spec in PROVIDERS.items():
            value = os.environ.get(spec.key_env, "") if spec.key_env else ""
            providers.append({"name": name, "model": spec.model, "fast_model": spec.fast_model,
                              "needs_key": bool(spec.key_env), "key_set": bool(value),
                              "key_hint": f"…{value[-4:]}" if len(value) > 8 else ""})
        return {"settings": {k: getattr(be.cfg, k) for k in EDITABLE}, "providers": providers,
                "resume": be.cfg.resume, "home": str(be.cfg.home), "mailbox": be.db.setting(ADDRESS) or "",
                "chrome": chrome_path() is not None,
                "popular_platforms": list(POPULAR), "all_platforms": list(PLATFORM_INFO)}

    @app.put("/api/settings", dependencies=guard)
    async def put_settings(body: dict[str, Any]) -> dict[str, Any]:
        for key, value in body.items():
            kind = EDITABLE.get(key)
            if kind is None:
                raise HTTPException(400, f"{key} cannot be changed here")
            if kind is list:
                value = [str(v).strip() for v in (value or []) if str(v).strip()]
            elif kind is bool:
                value = bool(value)
            elif kind is int:
                try:
                    value = int(value)
                except (TypeError, ValueError) as error:
                    raise HTTPException(400, f"{key} must be a number") from error
            else:
                value = str(value or "").strip()
            if key == "provider" and value and value not in PROVIDERS:
                raise HTTPException(400, f"unknown provider {value}")
            if key == "skip_platforms":
                unknown = [v for v in value if v not in PLATFORM_INFO]
                if unknown:
                    raise HTTPException(400, f"unknown platform {', '.join(unknown)}")
            setattr(be.cfg, key, value)
        be.cfg.save()
        be.browser.cfg = be.cfg
        return await get_settings()

    @app.post("/api/settings/key", dependencies=guard)
    async def put_key(body: KeyBody) -> dict[str, Any]:
        spec = PROVIDERS.get(body.provider)
        if spec is None or not spec.key_env:
            raise HTTPException(400, "this provider takes no key")
        value = body.key.strip()
        if len(value) < 8:
            raise HTTPException(400, "that does not look like an API key")
        config_mod.save_key(be.cfg.home, spec.key_env, value)
        os.environ[spec.key_env] = value
        be.cfg.provider = body.provider
        be.cfg.save()
        return {"ok": True, "key_hint": f"…{value[-4:]}"}

    @app.post("/api/settings/email", dependencies=guard)
    async def put_mail(body: MailBody) -> dict[str, Any]:
        from jobforge.mail import Mailbox

        address = body.address.strip()
        if "@" not in address or "." not in address.rsplit("@", 1)[-1]:
            raise HTTPException(400, "That doesn't look like an email address.")
        password = "".join(body.app_password.split())  # Google shows it as 4 groups of 4: spaces don't belong in it
        if len(password) != 16 or not password.isalpha():
            raise HTTPException(400, "An app password is 16 letters (Google shows it as 4 groups of 4). "
                                     "Your normal Gmail password won't work here.")
        box = Mailbox(address, password)
        try:
            count = await asyncio.to_thread(box.check)
        except (imaplib.IMAP4.error, OSError) as error:
            raise HTTPException(400, mail_problem(error)) from error
        box.save(be.db, be.cfg.home)
        return {"ok": True, "inbox": count}

    # ---- onboarding: everything set up from the app, no files to edit ------------------------------------------
    def info_path() -> Path | None:
        return me.path_for(be.cfg.resume) if be.cfg.resume else None

    @app.get("/api/onboarding", dependencies=guard)
    async def onboarding() -> dict[str, Any]:
        from jobforge.mail import Mailbox
        from jobforge.profile import ASK_UPFRONT
        from jobforge.system import chrome_path

        try:
            be.cfg.provider_spec()
            ai = True
        except ConfigError:
            ai = False
        stored = be.db.profile()
        path = info_path()
        personal = {}
        if path and path.is_file():
            with contextlib.suppress(me.InfoError):
                personal = me.load(path).get("personal") or {}
        profile = stored[0] if stored else {}
        missing = [label for key, label in REQUIRED_DETAILS
                   if not str(personal.get(key) or profile.get(key) or "").strip()]
        steps = {
            "ai": ai, "resume": bool(stored),
            "details": bool(stored) and not missing,
            "answers": all(be.db.recall(q) for q in ASK_UPFRONT),
            "preferences": bool(be.cfg.search_titles or be.cfg.search_location),
            "gmail": Mailbox.from_store(be.db, be.cfg.home) is not None,
            "browser": chrome_path() is not None,
        }
        flag = be.db.setting(ONBOARDED)
        # A setup made before the app (resume, my_info.yaml and an AI key already there) counts as done.
        done = flag == "1" or (flag is None and steps["ai"] and steps["resume"] and steps["details"])
        return {"done": done, "steps": steps, "home": str(be.cfg.home), "missing_details": missing if stored else [],
                "pending": len(be.db.pending()), "jobs_waiting": be.db.counts().get(dbm.NEEDS_INPUT, 0)}

    @app.post("/api/onboarding", dependencies=guard)
    async def set_onboarded(body: dict[str, Any]) -> dict[str, Any]:
        be.db.set_setting(ONBOARDED, "1" if body.get("done", True) else "0")
        be.hub.publish("data_changed", {"what": "onboarding"})
        return {"ok": True}

    @app.post("/api/ai/test", dependencies=guard)
    async def test_ai() -> dict[str, Any]:
        llm = be.llm()
        schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
        try:
            await asyncio.to_thread(llm.json, "Reply with JSON only.", 'Return {"ok": true}.', schema, True)
        except Exception as error:
            raise HTTPException(400, f"The AI provider didn't answer: {str(error)[:300]}") from error
        return {"ok": True, "provider": llm.name}

    @app.get("/api/me", dependencies=guard)
    async def get_me() -> dict[str, Any]:
        from jobforge.profile import ASK_UPFRONT

        path = info_path()
        if path and path.is_file():
            try:
                data, source = me.load(path), "file"
            except me.InfoError as error:
                raise HTTPException(400, str(error)) from error
        else:
            stored = be.db.profile()
            data, source = me.from_profile(stored[0] if stored else {}), "resume"
        answers = {str(q): str(a) for q, a in (data.get("answers") or {}).items()}
        for q in ASK_UPFRONT:  # the questions every form asks: shown even before they're answered
            if q not in answers:
                row = be.db.recall(q)
                answers[q] = row["answer"] if row else ""
        data["answers"] = answers
        return {"data": data, "source": source, "path": str(path) if path else "", "upfront": ASK_UPFRONT}

    @app.put("/api/me", dependencies=guard)
    async def put_me(body: dict[str, Any]) -> dict[str, Any]:
        path = info_path()
        if not path:
            raise HTTPException(400, "add your resume first: your details are kept next to it")
        try:
            me.save(path, body)
            me.sync(be.db, be.cfg.resume)
        except me.InfoError as error:
            raise HTTPException(400, str(error)) from error
        for q, a in (body.get("answers") or {}).items():  # answered here: no longer an open question
            if str(a).strip():
                with be.db.tx() as c:
                    c.execute("DELETE FROM pending_questions WHERE key=?", (dbm.question_key(str(q)),))
        be.sync_error = ""
        be.hub.publish("data_changed", {"what": "profile"})
        return {"ok": True, "path": str(path)}

    @app.get("/api/system", dependencies=guard)
    async def system_info() -> dict[str, Any]:
        import platform

        from jobforge.system import browser_ready

        return {"os": platform.system(), "browser": await asyncio.to_thread(browser_ready)}

    @app.post("/api/browser/install", dependencies=guard)
    async def install_browser() -> dict[str, Any]:
        from jobforge.system import install_chromium

        return be.tasks.start("browser", "Downloading a browser for JobForge (about 150 MB)", lambda: {"result": install_chromium()})

    def job_platform(row: Any) -> dict[str, Any]:
        """Where a job's application lives, where it was found, and the switched-off platform ruling it out."""
        return {"platform": platform_of(row["url"]), "found_on": found_on(row["source"]),
                "off": blocked_by(row["url"], row["source"], be.cfg.skip_platforms)}

    # ---- failure log (beta): why applications didn't go through ----------------------------------------------------
    @app.get("/api/failures", dependencies=guard)
    async def get_failures(limit: int = 300) -> dict[str, Any]:
        from jobforge import failures

        entries = await asyncio.to_thread(failures.read, be.cfg.home, max(1, min(limit, 2000)))
        failed_before = be.db.conn.execute(
            "SELECT COUNT(*) FROM applications WHERE outcome NOT IN ('submitted','ready','skipped')").fetchone()[0]
        logs = be.cfg.home / "logs"
        return {"enabled": be.cfg.failure_log, "entries": entries, "summary": failures.summary(entries),
                "log_path": str(logs / failures.LOG_NAME), "folder": str(logs), "history_failures": failed_before}

    @app.get("/api/failures/text", dependencies=guard)
    async def failures_text() -> dict[str, str]:
        from jobforge import failures

        path = be.cfg.home / "logs" / failures.LOG_NAME
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        return {"text": text[-400_000:]}  # the newest part when it's big

    @app.post("/api/failures/rebuild", dependencies=guard)
    async def rebuild_failures() -> dict[str, Any]:
        from jobforge import failures

        count = await asyncio.to_thread(failures.rebuild, be.cfg.home, be._db())
        be.hub.publish("data_changed", {"what": "failures"})
        return {"ok": True, "count": count}

    @app.delete("/api/failures", dependencies=guard)
    async def clear_failures() -> dict[str, Any]:
        from jobforge import failures

        failures.clear(be.cfg.home)
        be.hub.publish("data_changed", {"what": "failures"})
        return {"ok": True}

    # ---- connections: what JobForge is linked to, and how far it goes on each platform ---------------------------
    @app.get("/api/connections", dependencies=guard)
    async def connections() -> dict[str, Any]:
        from jobforge.apply import naukri
        from jobforge.mail import ADDRESS, Mailbox

        try:
            spec = be.cfg.provider_spec()
            ai = {"ok": True, "provider": spec.name, "model": be.cfg.model or spec.model, "error": ""}
        except ConfigError as error:
            ai = {"ok": False, "provider": "", "model": "", "error": str(error)}
        naukri_in = None
        if be.browser.ctx is not None:
            with contextlib.suppress(Exception):
                naukri_in = bool(await naukri.logged_in(be.browser.ctx))
        stats: dict[str, dict[str, int]] = {}
        for url, source, status in be.db.conn.execute("SELECT url, source, status FROM jobs"):
            row = stats.setdefault(platform_of(url), {"jobs": 0})
            row["jobs"] += 1
            row[status] = row.get(status, 0) + 1
            if board := found_on(source):
                found = stats.setdefault(board, {"jobs": 0})
                found["found"] = found.get("found", 0) + 1
        accounts = [dict(r) for r in be.db.accounts()]
        platforms = []
        for name, (level, how) in PLATFORM_INFO.items():
            st = stats.get(name, {"jobs": 0})
            platforms.append({
                "name": name, "level": level, "how": how, "jobs": st["jobs"], "found": st.get("found", 0),
                "enabled": name not in be.cfg.skip_platforms,
                "applied": st.get("submitted", 0) + st.get("unconfirmed", 0), "ready": st.get("ranked", 0) + st.get("ready", 0),
                "needs_input": st.get("needs_input", 0), "blocked": st.get("blocked", 0) + st.get("failed", 0),
                "accounts": sum(1 for a in accounts if platform_of("https://" + a["host"]) == name)})
        platforms.sort(key=lambda p: (-p["jobs"], p["name"]))
        return {
            "gmail": {"connected": Mailbox.from_store(be.db, be.cfg.home) is not None, "address": be.db.setting(ADDRESS) or ""},
            "ai": ai,
            "chrome": {"found": chrome_path() is not None,
                       "open": be.browser.ctx is not None, "profile": str(be.cfg.browser_profile),
                       "live_view": be.cfg.live_view and not be.cfg.headless},
            "naukri": {"logged_in": naukri_in, "browser_open": be.browser.ctx is not None},
            "platforms": platforms,
        }

    @app.post("/api/settings/email/check", dependencies=guard)
    async def check_mail() -> dict[str, Any]:
        from jobforge.mail import Mailbox

        box = Mailbox.from_store(be.db, be.cfg.home)
        if box is None:
            raise HTTPException(409, "Gmail isn't connected")
        try:
            return {"ok": True, "inbox": await asyncio.to_thread(box.check), "address": box.address}
        except (imaplib.IMAP4.error, OSError) as error:
            raise HTTPException(400, mail_problem(error)) from error

    @app.delete("/api/settings/email", dependencies=guard)
    async def forget_mail() -> dict[str, Any]:
        from jobforge.mail import ADDRESS, PASSWORD

        with be.db.tx() as c:
            c.execute("DELETE FROM settings WHERE key IN (?, ?)", (ADDRESS, PASSWORD))
        return {"ok": True}

    # ---- Naukri --------------------------------------------------------------------------------------------------
    @app.get("/api/naukri", dependencies=guard)
    async def naukri_status() -> dict[str, Any]:
        from jobforge.apply import naukri

        if be.browser.ctx is None:
            return {"logged_in": None, "browser_open": False}
        return {"logged_in": bool(await naukri.logged_in(be.browser.ctx)), "browser_open": True}

    @app.post("/api/naukri/login", dependencies=guard)
    async def naukri_login() -> dict[str, Any]:
        from jobforge.apply import naukri

        if be.run_task and not be.run_task.done():
            raise HTTPException(409, "wait for the apply run to finish (it uses the same browser)")
        ctx = await be.browser.get()
        if await naukri.logged_in(ctx):
            return {"logged_in": True}
        page = await ctx.new_page()
        await page.goto(naukri.LOGIN_URL, wait_until="domcontentloaded")
        with contextlib.suppress(Exception):
            await page.bring_to_front()
        return {"logged_in": False, "opened": True}

    # ---- events --------------------------------------------------------------------------------------------------
    @app.websocket("/api/events")
    async def events(ws: WebSocket) -> None:
        if not secrets.compare_digest(ws.query_params.get("token", ""), token):
            await ws.close(code=4401)
            return
        await ws.accept()
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)
        since = int(ws.query_params.get("since", "0") or 0)
        for event in list(be.hub.recent):
            if event["seq"] > since:
                q.put_nowait(event)
        q.put_nowait({"seq": be.hub.seq, "kind": "snapshot", "at": time.time(),
                      "data": {"run": run_state(), "review": be.review, "tasks": be.tasks.state}})
        be.hub.subscribers.add(q)

        async def send() -> None:
            while True:
                await ws.send_json(await q.get())

        async def until_closed() -> None:  # a quiet stream would otherwise never notice the app went away
            while (await ws.receive())["type"] != "websocket.disconnect":
                pass

        tasks = [asyncio.ensure_future(send()), asyncio.ensure_future(until_closed())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            be.hub.subscribers.discard(q)

    return app


def serve(host: str, port: int, token: str, parent_pid: int | None = None) -> None:
    import uvicorn

    if parent_pid:  # the app went away (even if it crashed): so does its backend
        from jobforge.system import process_alive

        def watch() -> None:
            while True:
                time.sleep(2)
                if not process_alive(parent_pid):
                    os._exit(0)

        threading.Thread(target=watch, daemon=True).start()
    app = create_app(token)
    print(f"JOBFORGE_READY {port}", flush=True)  # the desktop shell also polls /api/health
    uvicorn.run(app, host=host, port=port, log_level="warning")

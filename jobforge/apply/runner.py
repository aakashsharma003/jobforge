"""Applying to a list of jobs, one at a time, in one Chrome: the loop the CLI and the desktop app share.

Everything the outside sees goes through two callbacks:
- `emit(kind, data)`: progress events (job_start, log, review, job_done, run_done) for a terminal or a UI;
- `decide(outcome, proof, job)`: your yes or no on sending one application (review mode).
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext

from jobforge import db as dbm
from jobforge import failures, sites
from jobforge.apply import live, naukri
from jobforge.apply.agent import Outcome, open_browser
from jobforge.config import Config
from jobforge.db import DB
from jobforge.llm import LLM

JOB_TIMEOUT_S = 20 * 60  # one application, start to finish (paused time and your turn do not count)
MODES = ("dry_run", "review", "auto")

Emit = Callable[[str, dict[str, Any]], None]
Decide = Callable[[Outcome, Path, Any], Awaitable[bool]]


def pick_targets(db: DB, cfg: Config, job_ids: list[str] | None = None, top: int = 5) -> list[Any]:
    """The jobs to apply to: these ids, or the best-ranked ones at or above your minimum score. Never a job on a
    platform you switched off, even one you picked."""
    on = [j for j in ((db.job(i) for i in job_ids) if job_ids else db.jobs(dbm.RANKED, limit=2000)) if j
          and sites.allowed(j["url"], cfg.skip_platforms, j["source"])]
    if job_ids:
        return on
    return [j for j in on if (j["score"] or 0) >= cfg.min_score][:top]


class BrowserHost:
    """The one Chrome JobForge uses (a profile can be open only once): opened on first use, reopened if you closed
    it, with its live view."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.ctx: BrowserContext | None = None
        self.view: live.LiveView | None = None
        self._stack: contextlib.AsyncExitStack | None = None
        self._lock = asyncio.Lock()

    async def get(self) -> BrowserContext:
        async with self._lock:
            if self.ctx is not None and await self._alive():
                return self.ctx
            await self._close()
            self._stack = contextlib.AsyncExitStack()
            self.ctx = await self._stack.enter_async_context(open_browser(self.cfg))
            self.view = None
            if self.cfg.live_view and not self.cfg.headless:
                try:
                    self.view = await live.LiveView(self.ctx, dwell_ms=self.cfg.live_dwell_ms).start()
                except Exception:  # noqa: BLE001  Applying works without it.
                    self.view = None
            return self.ctx

    async def _alive(self) -> bool:
        try:
            page = await asyncio.wait_for(self.ctx.new_page(), 20)
            await page.close()
            return True
        except Exception:  # noqa: BLE001
            return False

    async def _close(self) -> None:
        if self.view:
            self.view.stop()
            self.view = None
        if self._stack is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._stack.aclose(), 30)
        self._stack, self.ctx = None, None

    async def close(self) -> None:
        async with self._lock:
            await self._close()


@dataclass
class RunState:
    mode: str = ""
    total: int = 0
    index: int = 0  # 1-based number of the job in progress; 0 before the first
    job: dict[str, Any] | None = None
    running: bool = False
    stopping: bool = False
    results: list[dict[str, Any]] = field(default_factory=list)
    started: float = 0.0  # wall-clock seconds (time.time) when the run began
    job_started: float = 0.0

    def public(self, view: live.LiveView | None) -> dict[str, Any]:
        return {"mode": self.mode, "total": self.total, "index": self.index, "job": self.job, "running": self.running,
                "stopping": self.stopping, "results": self.results, "started": self.started,
                "job_started": self.job_started,
                "paused": bool(view and view.paused), "your_turn": bool(view and view.turn)}


def job_dict(job: Any) -> dict[str, Any]:
    keys = ("id", "title", "company", "location", "url", "source", "score", "status")
    names = set(job.keys())  # a sqlite3.Row: `in` on the row itself tests values, not column names
    return {k: job[k] for k in keys if k in names}


class Runner:
    def __init__(self, cfg: Config, db: DB, llm: LLM, browser: BrowserHost, emit: Emit, decide: Decide,
                 engine: str = "fill"):
        self.cfg, self.db, self.llm, self.browser = cfg, db, llm, browser
        self.emit, self.decide, self.engine = emit, decide, engine
        self.state = RunState()
        self._task: asyncio.Task | None = None

    def stop(self) -> None:
        """Stops after the job in progress (that one is not cut off mid-form)."""
        self.state.stopping = True
        self.emit("run_state", self.state.public(self.browser.view))

    async def cancel(self) -> None:
        """Stops now: the job in progress ends as failed/cancelled."""
        self.state.stopping = True
        if self._task and not self._task.done():
            self._task.cancel()

    async def run(self, targets: list[Any], mode: str, accounts: bool | None = None) -> list[Outcome]:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.state = RunState(mode=mode, total=len(targets), running=True, started=time.time())
        outcomes: list[Outcome] = []
        self.emit("run_state", self.state.public(self.browser.view))
        try:
            for i, job in enumerate(targets, start=1):
                if self.state.stopping:
                    break
                self.state.index, self.state.job, self.state.job_started = i, job_dict(job), time.time()
                self.emit("job_start", {"index": i, "total": len(targets), "job": self.state.job})
                self.emit("run_state", self.state.public(self.browser.view))
                out = await self._one(job, mode, accounts)
                outcomes.append(out)
                result = {"job": self.state.job, "status": out.status, "reason": out.reason, "summary": out.summary,
                          "steps": out.steps, "seconds": out.seconds, "proof": out.proof, "missing": out.missing,
                          "answers": out.answers}
                self.state.results.append(result)
                self.emit("job_done", result)
        finally:
            self.state.running, self.state.job = False, None
            self.emit("run_done", {"results": self.state.results, "usage": {
                "calls": self.llm.usage.calls, "input_tokens": self.llm.usage.input_tokens,
                "output_tokens": self.llm.usage.output_tokens}})
            self.emit("run_state", self.state.public(self.browser.view))
        return outcomes

    async def _one(self, job: Any, mode: str, accounts: bool | None) -> Outcome:
        if self.engine == "agent":
            from jobforge.apply.agent import apply_job
        else:
            from jobforge.apply.flow import apply_job
        ctx = await self.browser.get()
        view = self.browser.view

        def log(text: str) -> None:
            self.emit("log", {"text": text})
            live.note(text)

        async def confirm(out: Outcome, proof: Path) -> bool:
            if view:  # the tab is yours to look at (and fix) while you decide
                await view.your_turn("Check the form in this tab, then choose Send or Skip")
            try:
                return await self.decide(out, proof, job)
            finally:
                if view:
                    await view.take_back()

        kwargs = {"accounts": accounts} if self.engine == "fill" else {}
        if naukri.is_naukri(job["url"]):  # Naukri's own apply; "Apply on company site" goes to the form engine
            def site(j: Any) -> Awaitable[Outcome]:
                return apply_job(ctx, j, self.db, self.llm, self.cfg, mode, confirm, log=log, **kwargs)
            work = naukri.apply_job(ctx, job, self.db, self.llm, self.cfg, mode, confirm, log=log, company_site=site)
        else:
            work = apply_job(ctx, job, self.db, self.llm, self.cfg, mode, confirm, log=log, **kwargs)

        before = set(ctx.pages)
        # A link may move on to a platform you switched off (a company page forwarding to Workday, say): stop there.
        moved: dict[str, str] = {}

        def watch_frame(frame: Any) -> None:
            if frame.parent_frame is not None or moved or self._task is None:
                return
            if where := sites.redirect_blocked(frame.url, self.cfg.skip_platforms):
                moved.update(to=where, url=frame.url)
                log(f"this job moved to {where}, which you switched off: stopping it")
                self._task.cancel()

        def watch_page(page: Any) -> None:
            page.on("framenavigated", watch_frame)

        for page in ctx.pages:
            watch_page(page)
        ctx.on("page", watch_page)
        if view:
            view.on_change = lambda: self.emit("run_state", self.state.public(view))  # Pause/Continue pressed in Chrome
            view.on_activity = lambda verb, text: self.emit(  # every phase and action, for the app's timeline
                "activity", {"verb": verb, "text": text, "index": self.state.index})
            view.begin_job()
        started = time.monotonic()
        self._task = asyncio.ensure_future(work)
        try:
            out = await within(self._task, JOB_TIMEOUT_S if mode != "review" else None, view)
        except TimeoutError:
            out = Outcome("failed", "timeout", f"stopped after {JOB_TIMEOUT_S // 60} minutes", seconds=JOB_TIMEOUT_S)
        except asyncio.CancelledError:
            if moved:
                out = Outcome("skipped", "platform_off", f"the application moved to {moved['to']}, which you switched off "
                              f"({moved['url'][:120]})", seconds=round(time.monotonic() - started, 1))
            elif not self.state.stopping:
                raise
            else:
                out = Outcome("failed", "cancelled", "stopped by you", seconds=round(time.monotonic() - started, 1))
        except Exception as error:  # noqa: BLE001  One broken job never ends the batch.
            out = Outcome("failed", "error", f"{type(error).__name__}: {str(error)[:300]}",
                          seconds=round(time.monotonic() - started, 1))
        finally:
            self._task = None
            ctx.remove_listener("page", watch_page)
            for page in ctx.pages:
                with contextlib.suppress(Exception):
                    page.remove_listener("framenavigated", watch_frame)
            if view:
                await view.end_job()
            for tab in [p for p in ctx.pages if p not in before]:  # one job at a time: its tabs close with it
                with contextlib.suppress(Exception):
                    await tab.close()
        status = {"ready": dbm.READY, "skipped": dbm.SKIPPED}.get(out.status, out.status)
        self.db.set_job(job["id"], status=status)
        self.db.record_application(job["id"], mode, out.status, out.reason, out.summary, out.proof, out.steps,
                                   self.llm.usage.input_tokens, self.llm.usage.output_tokens, self.llm.name)
        if self.cfg.failure_log and failures.is_failure(out.status, out.reason):
            asked = [r["question"] for r in self.db.conn.execute(
                "SELECT question FROM pending_questions WHERE job_id=?", (job["id"],))]
            entry = failures.build(job, mode, out.status, out.reason, out.summary, missing=[*out.missing, *asked],
                                   steps=out.steps, seconds=out.seconds, model=self.llm.name, proof=out.proof)
            failures.record(self.cfg.home, entry)
            self.emit("failure_logged", {"gap": entry.gap, "kind": entry.kind})
        return out


async def within(task: asyncio.Future, budget_s: float | None, view: live.LiveView | None) -> Any:
    """Awaits `task` with a time budget that does not count the time you spend paused or on your turn."""
    spent, tick = 0.0, 2.0
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=tick)
            if done:
                return task.result()
            if not (view and (view.paused or view.turn)):
                spent += tick
            if budget_s is not None and spent >= budget_s:
                raise TimeoutError
    finally:
        if not task.done():
            task.cancel()
            with contextlib.suppress(BaseException):
                await task

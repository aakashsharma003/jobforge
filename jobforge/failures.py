"""Failure log (beta): every application that didn't go through, explained and kept on this computer.

Two files in ~/.jobforge/logs/:
  failures.log    for people: one block per failure (what happened, why, what data was missing, which capability
                  JobForge lacks, what would fix it, the last steps it took)
  failures.jsonl  the same entries, one JSON object per line, for the app's Failure log page

Each failure is sorted into a kind: missing_data (answers only you can give), capability (something JobForge can't
do yet), site (the job's page itself: closed, broken), setup (AI provider, Naukri login) or bug (an error in
JobForge). Nothing here is sent anywhere.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from jobforge import sites

LOG_NAME, DATA_NAME = "failures.log", "failures.jsonl"
MAX_BYTES = 5 * 2**20  # each file rolls over to .1 past this, so it never grows without end
TAIL_LINES = 14
OK = {"submitted", "ready", "skipped", "handback"}  # not failures: sent, filled for your review, or your choice
QUIET = {"cancelled", "platform_off"}  # you stopped it, or switched the platform off: not a gap to report
_lock = threading.Lock()


@dataclass(frozen=True)
class Diagnosis:
    kind: str  # missing_data | capability | site | setup | bug
    gap: str  # short name of what held it back, grouped on in the app
    why: str  # what it means
    fix: str  # what would get it through


KINDS = {
    "missing_data": "Missing data",
    "capability": "Capability gap",
    "site": "Site problem",
    "setup": "Setup",
    "bug": "Bug in JobForge",
}

# reason -> diagnosis. Reasons come from the engines' Outcome(status, reason, ...).
RULES: dict[str, Diagnosis] = {
    "missing_info": Diagnosis(
        "missing_data", "Answers only you can give",
        "The form asked something JobForge never guesses (salary, notice period, date of birth, a yes/no about you).",
        "Answer the questions on the Questions page (or in the reminder when the app opens). The job goes back "
        "in the queue once every question is answered."),
    "login": Diagnosis(
        "capability", "Sites that need an account",
        "The application sits behind a sign-in or create-account page that JobForge can't pass on its own here.",
        "Sign in to this site once in JobForge's Chrome window, or allow account creation for it (Workday is "
        "supported). SuccessFactors, Oracle and Taleo accounts aren't automated yet."),
    "captcha": Diagnosis(
        "capability", "Captcha puzzles",
        "A picture or puzzle captcha needs a person. JobForge only ticks simple 'I'm not a robot' boxes.",
        "Apply in Review mode with the live view on: the tab turns green and waits for you to solve it."),
    "step_limit": Diagnosis(
        "capability", "Long or unusual forms",
        "The AI agent used all its steps before the form was done: many pages, unusual widgets, or a field it kept "
        "retrying.",
        "Check the last steps below for the field it got stuck on. Try Review mode to finish it yourself; a site "
        "guide or adapter for this platform would fix it for good."),
    "too_many_pages": Diagnosis(
        "capability", "Long or unusual forms",
        "The form had more pages than JobForge allows for one application.",
        "Finish it yourself in Review mode. A dedicated adapter for this platform would handle the extra pages."),
    "stuck": Diagnosis(
        "capability", "Long or unusual forms",
        "JobForge repeated the same actions with the same result, so it stopped instead of looping.",
        "The last steps show the field or button that didn't respond. Finish it in Review mode."),
    "model_stopped": Diagnosis(
        "capability", "Long or unusual forms",
        "The AI agent stopped without saying the form was ready or blocked.",
        "Try again, or a stronger model in Settings (form filling needs good tool calling)."),
    "not_a_form": Diagnosis(
        "capability", "Couldn't find the application form",
        "The page had no application form and no Apply button JobForge could follow.",
        "Open the job page: if the form is behind a link JobForge missed, add that link with Add job."),
    "company_site": Diagnosis(
        "capability", "Couldn't find the application form",
        "Apply led to the company's own site and JobForge couldn't find the way there.",
        "Open the job, follow Apply yourself, and add the company's application link with Add job."),
    "broken_page": Diagnosis(
        "site", "Broken or unloadable pages",
        "The page didn't work as a form (errors, missing parts).", "Try again later, or apply by hand."),
    "page_did_not_load": Diagnosis(
        "site", "Broken or unloadable pages",
        "The page didn't load in time.", "Check the internet connection and try again later."),
    "bad_url": Diagnosis(
        "site", "Broken or unloadable pages",
        "The job's link isn't one JobForge can use.", "Open the job and add the right application link with Add job."),
    "closed": Diagnosis(
        "site", "Postings already closed",
        "The posting is closed or gone. Nothing was missing on your side.",
        "Nothing to fix. Search again for fresh jobs; older listings close fast."),
    "timeout": Diagnosis(
        "capability", "Slow sites",
        "The application took longer than the time allowed for one job.",
        "Try again when the site is faster, or finish it in Review mode (time paused or on your turn doesn't count)."),
    "model_error": Diagnosis(
        "setup", "AI provider errors",
        "The AI provider returned an error: often a quota or rate limit, or a key that stopped working.",
        "In Settings, Save & test the AI key. On a free tier, apply fewer jobs per run or switch provider."),
    "error": Diagnosis(
        "bug", "Unexpected errors",
        "Something in JobForge broke on this page. The error is below.",
        "Try again. If it repeats on the same site, this log entry has what's needed to fix it."),
    "unconfirmed": Diagnosis(
        "capability", "Sent but not confirmed",
        "The form was sent, but the page didn't clearly confirm it.",
        "Check your email for a confirmation from the company."),
}
BROWSER_GONE = Diagnosis(
    "capability", "Browser closed mid-application",
    "The Chrome tab or window JobForge was using closed while it worked (closed by hand, crashed, or the app quit).",
    "Leave JobForge's Chrome window open while it applies; use Pause in the tab to take over instead of closing it. "
    "Then apply to this job again.")
# Engines and the AI sometimes give a generic reason when the text says what really happened.
BY_TEXT = (
    (("targetclosederror", "target page, context or browser has been closed", "browser target page was closed",
      "browser has been closed", "browser was closed"), BROWSER_GONE),
    (("rate limit", "ratelimiterror", "quota", "resource_exhausted", "insufficient credits"), RULES["model_error"]),
)
OTHER = Diagnosis("capability", "Other", "JobForge stopped here for a reason it couldn't name.",
                  "The last steps below show where; finish it in Review mode.")


def diagnose(status: str, reason: str, summary: str = "") -> Diagnosis:
    text = summary.lower()
    for needles, rule in BY_TEXT:
        if any(n in text for n in needles):
            return rule
    if status == "unconfirmed":
        return RULES["unconfirmed"]
    if rule := RULES.get(reason):
        return rule
    low = reason.lower()  # a few engines put a sentence in `reason` (Naukri's "already applied", login notes)
    if "login" in low or "logged in" in low or "session" in low:
        return RULES["login"]
    return OTHER


def is_failure(status: str, reason: str) -> bool:
    return status not in OK and reason not in QUIET


def folder(home: Path) -> Path:
    path = home / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Entry:
    at: str
    job_id: str
    title: str
    company: str
    url: str
    platform: str
    found_on: str
    mode: str
    status: str
    reason: str
    summary: str
    kind: str
    gap: str
    why: str
    fix: str
    missing: list[str] = field(default_factory=list)
    steps: int = 0
    seconds: float = 0.0
    model: str = ""
    proof: str = ""
    last_steps: list[str] = field(default_factory=list)


def build(job: Any, mode: str, status: str, reason: str, summary: str, *, missing: list[str] | None = None,
          steps: int = 0, seconds: float = 0.0, model: str = "", proof: str = "", at: str | None = None) -> Entry:
    d = diagnose(status, reason or "", summary or "")
    return Entry(
        at=at or datetime.now().isoformat(timespec="seconds"), job_id=job["id"], title=job["title"] or "",
        company=job["company"] or "", url=job["url"] or "", platform=sites.platform_of(job["url"]),
        found_on=sites.found_on(job["source"]) or "", mode=mode, status=status, reason=reason or "",
        summary=(summary or "")[:600], kind=d.kind, gap=d.gap, why=d.why, fix=d.fix,
        missing=sorted({m.strip() for m in missing or [] if m and m.strip()}), steps=steps or 0,
        seconds=round(seconds or 0, 1), model=model or "", proof=proof or "", last_steps=last_steps(proof))


def last_steps(proof: str) -> list[str]:
    """The end of the attempt's transcript: where it stopped."""
    if not proof:
        return []
    p = Path(proof)
    transcript = (p if p.is_dir() else p.parent) / "transcript.txt"
    try:
        lines = [ln.rstrip() for ln in transcript.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    except OSError:
        return []
    return [ln[:240] for ln in lines[-TAIL_LINES:]]


def as_text(e: Entry) -> str:
    stamp = e.at.replace("T", " ")
    where = e.platform + (f" (found on {e.found_on})" if e.found_on and e.found_on != e.platform else "")
    run = f"{e.mode}" + (f" · {e.steps} steps" if e.steps else "") + (f" · {e.seconds:g} s" if e.seconds else "") + \
        (f" · {e.model}" if e.model else "")
    lines = [
        f"==== {stamp}  {e.status.upper()} · {e.reason or 'no reason given'}",
        f"Job:        {e.title} at {e.company}",
        f"Link:       {e.url}",
        f"Platform:   {where}",
        f"Run:        {run}",
        f"Kind:       {KINDS.get(e.kind, e.kind)} · {e.gap}",
        f"What happened: {e.summary or '(no summary)'}",
        f"Why:        {e.why}",
    ]
    if e.missing:
        lines.append("Missing data:")
        lines += [f"  - {m}" for m in e.missing]
    lines.append(f"What would fix it: {e.fix}")
    if e.proof:
        lines.append(f"Proof:      {e.proof} (screenshots, transcript)")
    if e.last_steps:
        lines.append("Last steps:")
        lines += [f"  | {s}" for s in e.last_steps]
    return "\n".join(lines) + "\n\n"


def _roll(path: Path) -> None:
    if path.is_file() and path.stat().st_size > MAX_BYTES:
        os.replace(path, path.with_name(path.name + ".1"))


def record(home: Path, entry: Entry) -> None:
    """Appends the entry to both files. Never raises: a log must not break applying."""
    try:
        logs = folder(home)
        with _lock:
            for name, text in ((LOG_NAME, as_text(entry)), (DATA_NAME, json.dumps(asdict(entry), ensure_ascii=False) + "\n")):
                path = logs / name
                _roll(path)
                with path.open("a", encoding="utf-8") as out:
                    out.write(text)
    except OSError:
        pass


def read(home: Path, limit: int = 500) -> list[dict[str, Any]]:
    """Newest first."""
    path = home / "logs" / DATA_NAME
    if not path.is_file():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a line cut short by a crash: skip it, keep the rest
    return entries[::-1][:limit]


def summary(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """What's holding applications back, biggest first."""
    gaps: dict[str, dict[str, Any]] = {}
    missing: dict[str, int] = {}
    platforms: dict[str, int] = {}
    kinds: dict[str, int] = {}
    for e in entries:
        g = gaps.setdefault(e["gap"], {"gap": e["gap"], "kind": e["kind"], "count": 0, "why": e["why"], "fix": e["fix"],
                                       "platforms": {}})
        g["count"] += 1
        g["platforms"][e["platform"]] = g["platforms"].get(e["platform"], 0) + 1
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
        platforms[e["platform"]] = platforms.get(e["platform"], 0) + 1
        for m in e.get("missing") or []:
            missing[m] = missing.get(m, 0) + 1
    ranked = sorted(gaps.values(), key=lambda g: -g["count"])
    for g in ranked:
        g["platforms"] = sorted(g["platforms"].items(), key=lambda kv: -kv[1])[:4]
    return {"total": len(entries), "kinds": kinds, "gaps": ranked,
            "missing": sorted(missing.items(), key=lambda kv: -kv[1])[:20],
            "platforms": sorted(platforms.items(), key=lambda kv: -kv[1])[:8]}


def rebuild(home: Path, db: Any) -> int:
    """Writes the log afresh from the application history (for attempts made before the log existed)."""
    rows = db.conn.execute(
        "SELECT a.*, j.id jid, j.title, j.company, j.url, j.source FROM applications a JOIN jobs j ON j.id = a.job_id "
        "ORDER BY a.id").fetchall()
    asked: dict[str, list[str]] = {}
    for r in db.conn.execute("SELECT job_id, question FROM pending_questions"):
        asked.setdefault(r["job_id"], []).append(r["question"])
    logs = folder(home)
    with _lock:
        for name in (LOG_NAME, DATA_NAME):
            (logs / name).unlink(missing_ok=True)
    count = 0
    for r in rows:
        if not is_failure(r["outcome"], r["reason"] or ""):
            continue
        job = {"id": r["jid"], "title": r["title"], "company": r["company"], "url": r["url"], "source": r["source"]}
        record(home, build(job, r["mode"], r["outcome"], r["reason"] or "", r["summary"] or "",
                           missing=asked.get(r["jid"]) if r["outcome"] == "needs_input" else None, steps=r["steps"] or 0,
                           model=r["model"] or "", proof=r["proof"] or "", at=r["at"]))
        count += 1
    return count


def clear(home: Path) -> None:
    logs = home / "logs"
    with _lock:
        for name in (LOG_NAME, DATA_NAME, LOG_NAME + ".1", DATA_NAME + ".1"):
            (logs / name).unlink(missing_ok=True)

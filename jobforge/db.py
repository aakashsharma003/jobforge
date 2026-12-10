"""SQLite store: jobs, applications, the candidate profile, and the answer memory."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,           -- hash of the canonical URL
    dedupe TEXT,                   -- company + title, to spot one job posted on several sites
    title TEXT, company TEXT, location TEXT,
    url TEXT, source TEXT, description TEXT,
    posted_at TEXT, found_at TEXT,
    score INTEGER, score_reason TEXT,
    status TEXT NOT NULL DEFAULT 'new'
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS jobs_dedupe ON jobs(dedupe);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL, at TEXT NOT NULL,
    mode TEXT NOT NULL,            -- dry_run | review | auto
    outcome TEXT NOT NULL,         -- submitted | unconfirmed | ready | needs_input | blocked | failed
    reason TEXT, summary TEXT, proof TEXT,
    steps INTEGER, input_tokens INTEGER, output_tokens INTEGER, model TEXT
);

CREATE TABLE IF NOT EXISTS profile (id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL, resume_text TEXT);

CREATE TABLE IF NOT EXISTS answers (
    key TEXT PRIMARY KEY, question TEXT NOT NULL, answer TEXT NOT NULL,
    source TEXT NOT NULL,          -- user | profile | form
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- Job-site accounts JobForge made or signed in to, by host (a Workday account belongs to one company's site).
CREATE TABLE IF NOT EXISTS accounts (
    host TEXT PRIMARY KEY, email TEXT NOT NULL,
    status TEXT NOT NULL,          -- created | verified | failed
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pending_questions (
    key TEXT PRIMARY KEY, question TEXT NOT NULL, job_id TEXT, asked_at TEXT NOT NULL
);
"""

# Statuses a job moves through.
NEW, RANKED, SKIPPED, DUPLICATE = "new", "ranked", "skipped", "duplicate"
QUEUED, READY, NEEDS_INPUT, BLOCKED = "queued", "ready", "needs_input", "blocked"
SUBMITTED, UNCONFIRMED, FAILED = "submitted", "unconfirmed", "failed"

TRACKING = re.compile(r"^(utm_.*|gh_src|ref|refid|src|source|trk|lever-.*|from|fbclid|gclid)$", re.IGNORECASE)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not TRACKING.match(k)])
    host = (parts.hostname or "").lower().removeprefix("www.")
    return urlunsplit(("https", host, parts.path.rstrip("/"), query, ""))


def job_id(url: str) -> str:
    return hashlib.sha1(canonical_url(url).encode()).hexdigest()[:16]


def dedupe_key(company: str, title: str) -> str:
    def norm(s: str) -> str:
        s = re.sub(r"\(.*?\)|\[.*?\]", " ", (s or "").lower())
        s = re.sub(r"\b(pvt|private|ltd|limited|inc|llc|technologies|technology|solutions|india)\b", " ", s)
        return " ".join(re.findall(r"[a-z0-9+#]+", s))

    return f"{norm(company)}|{norm(title)}"


def question_key(question: str) -> str:
    """Two wordings of the same question share a key: case, punctuation, '*' and filler words are dropped."""
    words = re.findall(r"[a-z0-9]+", question.lower())
    filler = {"please", "the", "a", "an", "your", "you", "do", "are", "is", "what", "of", "in", "to", "required", "enter"}
    return " ".join(w for w in words if w not in filler)


# The same question in other words: one concept each, so an answer saved under any wording answers them all.
# Order matters: the first concept that matches a question is its concept.
CONCEPTS: list[tuple[str, re.Pattern]] = [(name, re.compile(rx, re.IGNORECASE)) for name, rx in [
    ("notice_negotiable", r"notice.{0,40}negotiab|negotiab.{0,40}notice|buy.?out"),
    ("expected_ctc", (r"expect\w*.{0,40}(ctc|salary|compensation|package|pay|remuneration|lpa|lacs|lakhs|increase)|"
                     r"(ctc|salary|compensation|package)\s.{0,20}expect|desired.{0,20}(salary|ctc|compensation|pay)")),
    ("current_ctc", (r"current\w*.{0,40}(ctc|salary|compensation|package|pay|remuneration)|"
                    r"(ctc|salary|compensation|package).{0,20}(current|present|drawn)|present (ctc|salary)")),
    ("other_offers", r"(holding|have|hold)\s.{0,20}offers?|offers?\s.{0,10}in hand|other offers?|pending offers?"),
    ("notice_period", r"notice period|serving notice|last working day|\blwd\b|how soon can you join|joining time"),
    ("worked_here_before", (r"(previously|ever|before|formerly|in the past).{0,40}(worked|employed|been an? employee)|"
                           r"(worked|employed).{0,60}(before|previously|in the past|formerly)|former employee")),
    ("referral_known", r"know (anyone|someone|any).{0,40}(work|employ)|relatives?.{0,30}(work|employ)|referred by"),
    ("total_experience", (r"total.{0,20}experience|years of (total |overall |professional |relevant )?experience|"
                         r"overall experience|total exp\b|experience \(in years\)")),
    ("current_company", r"current (company|employer|organi[sz]ation)|current company.?s name|present employer"),
    ("age_18", r"(at least|over|above) (the age of )?18|18 years (of age|or older)|legal age"),
    ("current_location", r"current (location|city)|where are you (currently )?(based|located)|location \(city"),
    ("relocate", r"relocat"),
    ("work_authorization", r"(legally )?authori[sz]ed to work|right to work|work authori[sz]ation|eligible to work"),
    ("sponsorship", r"sponsor"),
    ("office_days", r"(work|be) (in|from) (the )?office|return to office|\brto\b|on.?site.{0,20}days"),
    ("date_of_birth", r"date of birth|\bdob\b|birth ?date"),
    # An address split in boxes ("postal: Address*", from fields._tell_apart): postal first, it says "Address" too.
    ("postal_code", r"\b(postal|zip|post ?code|pin ?code)\b"),
    ("address_line_2", r"address (line )?2\b|address2"),
    ("street_address", r"address (line )?1\b|street address|^\W*(street )?address\b(?!.*(line )?2\b)|^address: address"),
    ("gender", r"^\W*gender|\bsex\b"),
]]


def concept(question: str) -> str:
    return next((name for name, rx in CONCEPTS if rx.search(question or "")), "")


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        # One connection, used by one task at a time; model calls run in a worker thread, so it crosses threads.
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self.conn.row_factory = sqlite3.Row
        # Several connections at once (the desktop app's API, its apply run, a search): readers never wait for the
        # writer, and a writer waits its turn instead of failing with "database is locked".
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=10000")
        self.conn.executescript(SCHEMA)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self.conn:
            yield self.conn

    # ---- jobs --------------------------------------------------------------------------------------------------
    def add_job(self, *, url: str, title: str, company: str, location: str = "", source: str = "",
                description: str = "", posted_at: str = "") -> str | None:
        """Adds a job; returns its id, or None when it is already known (same URL)."""
        jid = job_id(url)
        dk = dedupe_key(company, title)
        with self.tx() as c:
            if c.execute("SELECT 1 FROM jobs WHERE id=?", (jid,)).fetchone():
                return None
            dup = c.execute("SELECT 1 FROM jobs WHERE dedupe=? AND status!=?", (dk, DUPLICATE)).fetchone()
            c.execute(
                "INSERT INTO jobs (id, dedupe, title, company, location, url, source, description, posted_at, found_at, status)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (jid, dk, title, company, location, url, source, description, posted_at, now(), DUPLICATE if dup else NEW),
            )
        return jid

    def job(self, jid: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM jobs WHERE id=? OR id LIKE ?", (jid, jid + "%")).fetchone()

    def jobs(self, status: str | None = None, limit: int = 200, order: str = "score DESC, found_at DESC") -> list[sqlite3.Row]:
        if status:
            return self.conn.execute(f"SELECT * FROM jobs WHERE status=? ORDER BY {order} LIMIT ?", (status, limit)).fetchall()
        return self.conn.execute(f"SELECT * FROM jobs ORDER BY {order} LIMIT ?", (limit,)).fetchall()

    def set_job(self, jid: str, **fields: Any) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        with self.tx() as c:
            c.execute(f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), jid))

    def counts(self) -> dict[str, int]:
        return {r["status"]: r["n"] for r in self.conn.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}

    # ---- applications ------------------------------------------------------------------------------------------
    def record_application(self, job_id_: str, mode: str, outcome: str, reason: str, summary: str, proof: str,
                           steps: int, input_tokens: int, output_tokens: int, model: str) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO applications (job_id, at, mode, outcome, reason, summary, proof, steps, input_tokens,"
                " output_tokens, model) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (job_id_, now(), mode, outcome, reason, summary, proof, steps, input_tokens, output_tokens, model),
            )

    def sent_today(self) -> int:
        today = datetime.now(UTC).date().isoformat()
        row = self.conn.execute(
            "SELECT COUNT(*) FROM applications WHERE outcome IN ('submitted','unconfirmed') AND at >= ?", (today,)
        ).fetchone()
        return row[0]

    def applications(self, limit: int = 50) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT a.*, j.title, j.company FROM applications a LEFT JOIN jobs j ON j.id=a.job_id ORDER BY a.id DESC LIMIT ?",
            (limit,),
        ).fetchall()

    # ---- profile -----------------------------------------------------------------------------------------------
    def save_profile(self, data: dict[str, Any], resume_text: str) -> None:
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO profile (id, data, resume_text) VALUES (1, ?, ?)", (json.dumps(data), resume_text))

    def profile(self) -> tuple[dict[str, Any], str] | None:
        row = self.conn.execute("SELECT data, resume_text FROM profile WHERE id=1").fetchone()
        return (json.loads(row["data"]), row["resume_text"] or "") if row else None

    # ---- answer memory -----------------------------------------------------------------------------------------
    def remember(self, question: str, answer: str, source: str) -> None:
        """A user's answer always wins; a remembered form answer never overwrites one the user gave."""
        key = question_key(question)
        if not key:
            return
        with self.tx() as c:
            old = c.execute("SELECT source FROM answers WHERE key=?", (key,)).fetchone()
            if old and old["source"] == "user" and source != "user":
                return
            c.execute(
                "INSERT OR REPLACE INTO answers (key, question, answer, source, updated_at) VALUES (?,?,?,?,?)",
                (key, question.strip(), answer, source, now()),
            )
            if source == "user":
                c.execute("DELETE FROM pending_questions WHERE key=?", (key,))

    def recall(self, question: str) -> sqlite3.Row | None:
        """The remembered answer to this question, or to the closest wording of it (most shared words, at least 70%)."""
        key = question_key(question)
        row = self.conn.execute("SELECT * FROM answers WHERE key=?", (key,)).fetchone()
        if row or not key:
            return row
        if c := concept(question):  # the same question in other words; your own answer first
            same = [r for r in self.conn.execute("SELECT * FROM answers") if concept(r["question"]) == c]
            if same:
                return min(same, key=lambda r: {"user": 0, "profile": 1}.get(r["source"], 2))
        want = set(key.split())
        best, best_score = None, 0.0
        for cand in self.conn.execute("SELECT * FROM answers"):
            have = set(cand["key"].split())
            score = len(want & have) / max(len(want | have), 1)
            if score > best_score:
                best, best_score = cand, score
        return best if best_score >= 0.7 else None

    def answers(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM answers ORDER BY source, question").fetchall()

    def ask_later(self, question: str, job_id_: str) -> None:
        key = question_key(question)
        if key and not self.recall(question):
            with self.tx() as c:
                c.execute("INSERT OR IGNORE INTO pending_questions (key, question, job_id, asked_at) VALUES (?,?,?,?)",
                          (key, question.strip(), job_id_, now()))

    # ---- settings and accounts -------------------------------------------------------------------------------
    def setting(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def set_setting(self, key: str, value: str) -> None:
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))

    def account(self, host: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM accounts WHERE host=?", (host,)).fetchone()

    def set_account(self, host: str, email: str, status: str) -> None:
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO accounts (host, email, status, updated_at) VALUES (?,?,?,?)",
                      (host, email, status, now()))

    def accounts(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM accounts ORDER BY updated_at DESC").fetchall()

    def pending(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM pending_questions ORDER BY asked_at").fetchall()

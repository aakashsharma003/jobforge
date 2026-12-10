"""my_info.yaml: your details and answers in one file you edit by hand. Read on every run; it wins over the resume.

It lives next to the resume (resume/my_info.yaml). Its answers go into the answer bank as your own answers (source
"user", which nothing overwrites); an answer deleted from the file is deleted from the bank on the next run.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from jobforge.db import DB, question_key
from jobforge.profile import SEEDS

FILE = "my_info.yaml"
SYNCED = "my_info_keys"  # setting: the answer keys this file put in the bank, to remove ones you delete

PERSONAL = ("first_name", "last_name", "email", "phone", "linkedin", "github", "website")
ADDRESS_QUESTIONS = {
    "line_1": "Address Line 1", "line_2": "Address Line 2", "city": "City", "state": "State", "postal_code": "Postal Code", "country": "Country",
}


class InfoError(ValueError):
    pass


def path_for(resume: str) -> Path | None:
    return Path(resume).expanduser().parent / FILE if resume else None


def load(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        raise InfoError(f"{path} is not valid YAML: {error}") from error
    if not isinstance(data, dict):
        raise InfoError(f"{path} should hold sections like 'personal:' and 'answers:'")
    for section in ("personal", "address", "answers"):
        if not isinstance(data.get(section) or {}, dict):
            raise InfoError(f"{path}: '{section}:' should be a list of 'name: value' lines")
    for section in ("work_experience", "education"):
        if not isinstance(data.get(section) or [], list):
            raise InfoError(f"{path}: '{section}:' should be a list of entries starting with '-'")
    return data


HEADER = """# Your details and answers for JobForge. Edited in the app (Profile & answers), or here by hand: both work.
# Empty values are ignored; these win over what was read from your resume.
"""


def save(path: Path, data: dict[str, Any]) -> None:
    """Writes the file (the app's editor). The first time, a hand-written file is kept as my_info.yaml.bak."""
    for section, kind in (("personal", dict), ("address", dict), ("answers", dict), ("work_experience", list),
                          ("education", list), ("skills", list)):
        if data.get(section) is not None and not isinstance(data[section], kind):
            raise InfoError(f"'{section}' should be a {'list' if kind is list else 'set of name: value pairs'}")
    clean = {
        "personal": {k: _s((data.get("personal") or {}).get(k)) for k in PERSONAL},
        "address": {k: _s((data.get("address") or {}).get(k)) for k in ADDRESS_QUESTIONS},
        "work_experience": [{k: _s(j.get(k)) for k in ("title", "company", "location", "start", "end")}
                            for j in data.get("work_experience") or [] if isinstance(j, dict) and _s(j.get("company") or j.get("title"))],
        "education": [{**{k: _s(e.get(k)) for k in ("school", "degree", "field", "start", "end", "grade")},
                       "also_known_as": [_s(x) for x in e.get("also_known_as") or [] if _s(x)]}
                      for e in data.get("education") or [] if isinstance(e, dict) and _s(e.get("school"))],
        "skills": [_s(x) for x in data.get("skills") or [] if _s(x)],
        "answers": {_s(q): _s(a) for q, a in (data.get("answers") or {}).items() if _s(q) and _s(a)},
    }
    if years := _s(data.get("total_experience_years")):
        clean["total_experience_years"] = years
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = path.with_suffix(".yaml.bak")
    if path.is_file() and not backup.exists():
        backup.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    text = HEADER + yaml.safe_dump(clean, allow_unicode=True, sort_keys=False, width=120)
    load_text(text, path)  # never write a file the next run could not read
    path.write_text(text, encoding="utf-8")


def load_text(text: str, path: Path) -> None:
    tmp = path.with_suffix(".yaml.check")
    tmp.write_text(text, encoding="utf-8")
    try:
        load(tmp)
    finally:
        tmp.unlink(missing_ok=True)


def from_profile(profile: dict[str, Any]) -> dict[str, Any]:
    """A first my_info from what the resume said, for the app to show before you have a file."""
    return {
        "personal": {k: _s(profile.get(k)) for k in PERSONAL},
        "address": {"line_1": _s(profile.get("address_line_1")), "line_2": "", "city": _s(profile.get("city")),
                    "state": _s(profile.get("state")), "postal_code": _s(profile.get("postal_code")),
                    "country": _s(profile.get("country"))},
        "work_experience": [{k: _s(j.get(k)) for k in ("title", "company", "location", "start", "end")}
                            for j in profile.get("experience") or [] if isinstance(j, dict)],
        "education": [{**{k: _s(e.get(k)) for k in ("school", "degree", "field", "start", "end", "grade")}, "also_known_as": []}
                      for e in profile.get("education") or [] if isinstance(e, dict)],
        "skills": [_s(x) for x in profile.get("skills") or [] if _s(x)],
        "answers": {},
    }


def _s(value: Any) -> str:
    return "" if value is None else str(value).strip()


def apply(data: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    """The profile with the file's values on top (empty values in the file leave the profile's)."""
    out = dict(profile)
    for key in PERSONAL:
        if v := _s((data.get("personal") or {}).get(key)):
            out[key] = v
    address = data.get("address") or {}
    for key in ("city", "country", "state", "postal_code"):
        if v := _s(address.get(key)):
            out[key] = v
    if v := _s(address.get("line_1")):
        out["address_line_1"] = v
    if jobs := data.get("work_experience"):
        out["experience"] = [{k: _s(j.get(k)) for k in ("title", "company", "location", "start", "end")}
                             for j in jobs if isinstance(j, dict)]
        current = out["experience"][0] if out["experience"] else None
        if current and current["end"].lower() in ("present", "current", ""):
            out["current_title"], out["current_company"] = current["title"], current["company"]
    if (years := _s(data.get("total_experience_years"))) or out.get("experience"):
        out["total_years_experience"] = float(years) if years else experience_years(out.get("experience") or [])
    if schools := data.get("education"):
        out["education"] = [{**{k: _s(e.get(k)) for k in ("school", "degree", "field", "start", "end", "grade")},
                             "also_known_as": [_s(x) for x in (e.get("also_known_as") or []) if _s(x)]}
                            for e in schools if isinstance(e, dict)]
    if skills := data.get("skills"):
        out["skills"] = [_s(x) for x in skills if _s(x)]
    return out


def experience_years(jobs: list[dict[str, Any]], today: date | None = None) -> float:
    """Years worked, from the jobs' start/end months ("Present" is this month); overlaps count once."""
    from jobforge.apply.platforms.workday import PRESENT, month_year

    today = today or date.today()
    months: set[tuple[int, int]] = set()
    for job in jobs:
        start = month_year(job.get("start", ""))
        end = (str(today.month).zfill(2), str(today.year)) if PRESENT.match(job.get("end", "")) else \
            month_year(job.get("end", ""))
        if not start or not end or not start[0] or not end[0]:
            continue
        y, m = int(start[1]), int(start[0])
        while (y, m) < (int(end[1]), int(end[0])):
            months.add((y, m))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return round(len(months) / 12, 1)


def answers_of(data: dict[str, Any]) -> dict[str, str]:
    out = {q: _s(a) for q, a in (data.get("answers") or {}).items() if _s(q) and _s(a)}
    address = data.get("address") or {}
    for key, question in ADDRESS_QUESTIONS.items():
        if v := _s(address.get(key)):
            out[question] = v
    # Facts that follow from your own answers, never guesses: 18+ from your date of birth.
    dob = next((a for q, a in out.items() if re.search(r"date of birth|\bdob\b", q, re.IGNORECASE)), "")
    if m := re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$", dob):
        born = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        today = date.today()
        age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        out.setdefault("Are you at least 18 years of age?", "Yes" if age >= 18 else "No")
    return out


def sync(db: DB, resume: str) -> Path | None:
    """Reads the file into the profile and the answer bank. Returns its path, or None when there is none."""
    path = path_for(resume)
    if not path or not path.is_file():
        return None
    data = load(path)
    stored = db.profile()
    if stored:
        profile, text = stored
        new = apply(data, profile)
        if new != profile:
            db.save_profile(new, text)
        for question, field in SEEDS.items():  # the profile's answers in the bank follow the file too
            value = f"{new.get('first_name', '')} {new.get('last_name', '')}".strip() if field is None else new.get(field)
            if value not in (None, "", []):
                value = f"{value:g}" if isinstance(value, float) else str(value)
                old = db.recall(question)
                if not old or old["answer"] != value:
                    db.remember(question, value, "profile")
    answers = answers_of(data)
    for question, answer in answers.items():
        db.remember(question, answer, "user")
    keys = {question_key(q) for q in answers}
    before = set(filter(None, (db.setting(SYNCED) or "").split("\n")))
    gone = before - keys
    if gone:
        with db.tx() as c:
            c.executemany("DELETE FROM answers WHERE key=? AND source='user'", [(k,) for k in gone])
    db.set_setting(SYNCED, "\n".join(sorted(keys)))
    return path


NEW_QUESTIONS = "new_questions.yaml"
NEW_HEADER = """# Questions JobForge met that your my_info.yaml doesn't answer, with the answer the AI gave (already reused on
# other sites, so the same question gets the same answer). Check them: copy any you agree with, or correct, into the
# `answers:` section of my_info.yaml — your answer then wins everywhere. This file is only appended to.
"""


def log_new_question(resume: str, question: str, answer: str, company: str, options: list[str]) -> None:
    """Appends a question the AI answered (once per question, by wording key) to resume/new_questions.yaml."""
    path = path_for(resume)
    if not path:
        return
    log = path.parent / NEW_QUESTIONS
    text = log.read_text(encoding="utf-8") if log.is_file() else NEW_HEADER
    key = question_key(question)
    seen = yaml.safe_load(text) or []
    if any(question_key(e.get("question", "")) == key for e in seen if isinstance(e, dict)):
        return
    entry = {"question": question.strip(), "ai_answer": answer, "company": company}
    if options:
        entry["options"] = options[:20]
    text += "\n" + yaml.safe_dump([entry], allow_unicode=True, sort_keys=False, width=110)
    log.write_text(text, encoding="utf-8")

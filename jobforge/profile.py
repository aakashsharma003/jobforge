"""The candidate profile: read from the resume once, kept in the database, and seeded into the answer memory."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pypdf import PdfReader

from jobforge.db import DB
from jobforge.llm import LLM

_STR = {"type": "string"}
PROFILE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "first_name", "last_name", "email", "phone", "city", "country", "linkedin", "github", "website",
        "headline", "summary", "total_years_experience", "current_title", "current_company", "skills",
        "target_titles", "highest_degree", "experience", "education", "address_line_1", "state", "postal_code",
    ],
    "properties": {
        "first_name": _STR, "last_name": _STR, "email": _STR, "phone": _STR,
        "city": _STR, "country": _STR, "address_line_1": _STR, "state": _STR, "postal_code": _STR, "linkedin": _STR, "github": _STR, "website": _STR,
        "headline": _STR, "summary": _STR,
        "total_years_experience": {"type": "number"},
        "current_title": _STR, "current_company": _STR,
        "skills": {"type": "array", "items": _STR, "description": "every skill, language, framework, tool and database named"},
        "target_titles": {"type": "array", "items": _STR, "description": "3-6 job titles this person should search for"},
        "highest_degree": _STR,
        "experience": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["title", "company", "location", "start", "end"],
                "properties": {"title": _STR, "company": _STR, "location": _STR, "start": _STR, "end": _STR},
            },
        },
        "education": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["school", "degree", "field", "start", "end", "grade"],
                "properties": {"school": _STR, "degree": _STR, "field": _STR, "start": _STR, "end": _STR, "grade": _STR},
            },
        },
    },
}

SYSTEM = """You read a resume and extract the candidate's details exactly as written. Use an empty string or empty \
list for anything the resume does not state; never invent contact details, employers, dates or degrees. \
total_years_experience is the professional experience the dates add up to (0 for a student). target_titles are the \
job titles this candidate is most likely to be hired for next, at their current level.
Dates: MM/YYYY when the month is given ("May 2021" is "05/2021"), YYYY when only the year is; "Present" for a current job or course. Dates often sit on the same line as the title or the location: read them from there. education: every degree or school, with the field of study (e.g. degree "Bachelor of Engineering", field "Computer Science") and the grade as written (CGPA, percentage). skills: all of them, from the skills section and the tools named in experience and projects, each once."""


def resume_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        reader = PdfReader(str(path))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
    if len(text.strip()) < 100:
        raise ValueError(f"{path} has almost no text (is it a scanned image?)")
    return text


# Questions answered straight from the profile; anything else the agent works out or asks once.
SEEDS = {
    "First name": "first_name", "Last name": "last_name", "Full name": None, "Email": "email",
    "Phone number": "phone", "City": "city", "Country": "country", "LinkedIn profile URL": "linkedin",
    "GitHub URL": "github", "Website or portfolio URL": "website", "Current job title": "current_title",
    "Current company": "current_company", "Total years of experience": "total_years_experience",
    "Highest degree": "highest_degree",
}

# Asked once up front: forms in India ask these constantly, and a resume rarely states them.
ASK_UPFRONT = [
    "Current CTC (annual)", "Expected CTC (annual)", "Notice period", "Are you willing to relocate?",
    "Are you legally authorized to work in this country?", "Will you require visa sponsorship?",
    "Date of birth", "Gender",
]


def import_resume(db: DB, llm: LLM, path: Path) -> dict[str, Any]:
    text = resume_text(path)
    data = llm.json(SYSTEM, text[:40000], PROFILE_SCHEMA, fast=True)
    data["resume_path"] = str(path.resolve())
    db.save_profile(data, text)
    for question, field in SEEDS.items():
        value = f"{data.get('first_name', '')} {data.get('last_name', '')}".strip() if field is None else data.get(field)
        if value not in (None, "", []):
            db.remember(question, str(value), "profile")
    for question in ASK_UPFRONT:
        db.ask_later(question, "")
    return data


def candidate_brief(profile: dict[str, Any]) -> str:
    """The profile as the agent reads it."""
    lines = [f"{k}: {v}" for k, v in profile.items()
             if k not in ("experience", "education", "resume_path") and v not in ("", [], None)]
    for job in profile.get("experience") or []:
        lines.append(f"experience: {job['title']} at {job['company']} ({job['start']} - {job['end']})")
    for e in profile.get("education") or []:
        what = " in ".join(x for x in (e.get("degree"), e.get("field")) if x)
        grade = f", {e['grade']}" if e.get("grade") else ""
        lines.append(f"education: {what} at {e.get('school', '')} ({e.get('start', '')} - {e.get('end', '')}{grade})")
    return "\n".join(lines)

"""Job platforms: which one a job link belongs to, what JobForge does there, and which ones you switched off."""

from __future__ import annotations

from collections.abc import Iterable

PLATFORMS = (("myworkdayjobs", "Workday"), ("myworkdaysite", "Workday"), ("naukri.com", "Naukri"),
             ("linkedin.com", "LinkedIn"), ("indeed.com", "Indeed"), ("greenhouse", "Greenhouse"), ("grnh", "Greenhouse"),
             ("lever.co", "Lever"), ("ashbyhq", "Ashby"), ("smartrecruiters", "SmartRecruiters"),
             ("successfactors", "SuccessFactors"), ("sapsf", "SuccessFactors"), ("oraclecloud", "Oracle"),
             ("taleo", "Taleo"), ("icims", "iCIMS"), ("workable", "Workable"), ("applytojob", "JazzHR"),
             ("keka", "Keka"), ("ripplehire", "RippleHire"), ("dayforcehcm", "Dayforce"), ("pinpointhq", "Pinpoint"))


# What JobForge does on each platform: (level, how). Levels: full = its own adapter; engine = the general form
# engine; login = needs a site account; parked = not applied on directly (the link to the company's site is followed).
PLATFORM_INFO: dict[str, tuple[str, str]] = {
    "Workday": ("full", ("Own adapter: makes the account (with your OK), reads the email code, fills every page, "
                         "experience sections and the review page.")),
    "Naukri": ("full", ("Applies from your Naukri login through Naukri's own apply API, answers screening "
                        "questions, keeps to your daily cap.")),
    "Greenhouse": ("engine", "Form engine: reads every field, fills from your profile and answers, uploads your resume."),
    "Lever": ("engine", "Form engine: reads every field, fills from your profile and answers, uploads your resume."),
    "Ashby": ("engine", "Form engine: reads every field, fills from your profile and answers, uploads your resume."),
    "SmartRecruiters": ("engine", "Form engine, with the AI agent for multi-step pages."),
    "Workable": ("engine", "Form engine: tested on real Workable forms, re-answers stale drafts."),
    "JazzHR": ("engine", "Form engine: tested on real JazzHR forms (hidden resume inputs, rating dropdowns)."),
    "Pinpoint": ("engine", "Form engine."),
    "iCIMS": ("engine", "Form engine. Often shows a puzzle captcha: handed to you."),
    "Keka": ("engine", "Form engine."),
    "RippleHire": ("engine", "Form engine."),
    "Company site": ("engine", "Form engine plus the AI agent for anything unusual. Stops on logins and puzzles."),
    "SuccessFactors": ("login", "Needs a site account: stops at the sign-in until you allow accounts here."),
    "Oracle": ("login", "Needs a site account: stops at the sign-in until you allow accounts here."),
    "Taleo": ("login", "Needs a site account: stops at the sign-in until you allow accounts here."),
    "Dayforce": ("login", "Needs a site account: stops at the sign-in."),
    "LinkedIn": ("parked", "Easy Apply is parked: JobForge follows the link to the company's own site."),
    "Indeed": ("parked", "Indeed Apply is parked: JobForge follows the link to the company's own site."),
}


def platform_of(url: str | None) -> str:
    u = (url or "").lower()
    return next((name for key, name in PLATFORMS if key in u), "Company site")


# The ones most people want a quick switch for (Settings shows these; Connections shows all).
POPULAR = ("LinkedIn", "Indeed", "Naukri", "Workday", "Greenhouse", "Lever", "SuccessFactors", "Oracle", "Company site")


# Job boards a job can be found on (the `source` search stored), by the platform name the switches use.
SOURCES = {"indeed": "Indeed", "linkedin": "LinkedIn", "naukri": "Naukri", "glassdoor": "Glassdoor",
           "google": "Google Jobs", "zip_recruiter": "ZipRecruiter"}


def found_on(source: str | None) -> str | None:
    """The board a job was found on ("Indeed" for a job JobSpy found on Indeed), or None when added by hand."""
    return SOURCES.get((source or "").strip().lower())


def blocked_by(url: str | None, source: str | None, skip: Iterable[str]) -> str | None:
    """The switched-off platform that rules this job out, or None when it may be applied to.

    Switching a platform off covers both jobs whose application lives there and jobs found there: an Indeed
    listing that links to a company's Workday page counts as an Indeed job when Indeed is off."""
    off = set(skip)
    if not off:
        return None
    if (where := platform_of(url)) in off:
        return where
    if (board := found_on(source)) and board in off:
        return board
    return None


def allowed(url: str | None, skip: Iterable[str], source: str | None = None) -> bool:
    """False when the job's link or the board it was found on is a platform you switched off."""
    return blocked_by(url, source, skip) is None


def redirect_blocked(url: str | None, skip: Iterable[str]) -> str | None:
    """A switched-off named platform a job's page moved to while applying (never "Company site": sign-in and
    captcha pages on other domains are part of applying anywhere)."""
    where = platform_of(url)
    return where if where != "Company site" and where in set(skip) else None

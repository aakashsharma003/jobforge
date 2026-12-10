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


def allowed(url: str | None, skip: Iterable[str]) -> bool:
    """False when the job's platform is one you switched off."""
    return platform_of(url) not in set(skip)

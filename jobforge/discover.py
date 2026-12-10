"""Finding jobs: JobSpy for the big boards (Naukri, LinkedIn, Indeed, Glassdoor, Google), or a link added by hand."""

from __future__ import annotations

import math
from dataclasses import dataclass

from jobforge.db import DB

SITES = ("naukri", "linkedin", "indeed", "glassdoor", "google")


@dataclass
class SearchResult:
    found: int
    added: int
    duplicates: int
    errors: list[str]


def _s(value: object) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return str(value)


def search(db: DB, titles: list[str], location: str, sites: tuple[str, ...] = ("naukri", "linkedin", "indeed"),
           per_title: int = 30, hours_old: int = 72, country: str = "India") -> SearchResult:
    try:
        from jobspy import scrape_jobs
    except ImportError as error:
        raise RuntimeError("job search needs JobSpy: pip install 'jobforge[search]'") from error
    found = added = dupes = 0
    errors: list[str] = []
    for title in titles:
        try:
            frame = scrape_jobs(
                site_name=list(sites), search_term=title, google_search_term=f"{title} jobs near {location}",
                location=location, results_wanted=per_title, hours_old=hours_old, country_indeed=country,
                linkedin_fetch_description=True, description_format="markdown", verbose=0,
            )
        except Exception as error:  # noqa: BLE001  One board failing must not stop the others.
            errors.append(f"{title}: {type(error).__name__}: {error}"[:300])
            continue
        for row in frame.to_dict("records"):
            found += 1
            # The company's own application link, when the board gives one, is what the agent can apply on.
            url = _s(row.get("job_url_direct")) or _s(row.get("job_url"))
            if not url:
                continue
            jid = db.add_job(
                url=url, title=_s(row.get("title")), company=_s(row.get("company")),
                location=_s(row.get("location")), source=_s(row.get("site")),
                description=_s(row.get("description"))[:20000], posted_at=_s(row.get("date_posted")),
            )
            if jid is None:
                continue
            added += 1
            if db.job(jid)["status"] == "duplicate":
                dupes += 1
    return SearchResult(found, added, dupes, errors)

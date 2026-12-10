"""jobforge: init -> answers -> search -> rank -> apply."""

from __future__ import annotations

import asyncio
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from jobforge import config as config_mod
from jobforge import db as dbm
from jobforge.config import PROVIDERS, ConfigError
from jobforge.system import chrome_path

console = Console()


def _ctx() -> tuple[config_mod.Config, dbm.DB]:
    """Config and database, with resume/my_info.yaml read in first (your edits apply on every run)."""
    from jobforge import me

    cfg = config_mod.load()
    db = dbm.DB(cfg.db_path)
    try:
        me.sync(db, cfg.resume)
    except me.InfoError as error:
        raise click.ClickException(str(error)) from error
    return cfg, db


def _llm(cfg: config_mod.Config):
    from jobforge.llm import LLM, LLMError

    try:
        return LLM(cfg)
    except (ConfigError, LLMError) as error:
        raise click.ClickException(str(error)) from error


@click.group()
def main() -> None:
    """Find jobs that fit your resume and apply to them."""


@main.command()
@click.option("--provider", type=click.Choice(sorted(PROVIDERS)), help="AI provider (default: first key found)")
@click.option("--model", help="Model for filling forms")
@click.option("--fast-model", help="Model for ranking and parsing")
@click.option("--base-url", help="Custom endpoint, e.g. a remote Ollama")
@click.option("--daily-cap", type=int)
@click.option("--min-score", type=int)
@click.option("--skip-company", multiple=True, help="Never apply to this company (repeatable)")
@click.option("--headless/--headed", default=None, help="Hide the browser window")
def setup(provider, model, fast_model, base_url, daily_cap, min_score, skip_company, headless) -> None:
    """Change settings, then show them and check what is installed."""
    cfg, _ = _ctx()
    for key, value in {"provider": provider, "model": model, "fast_model": fast_model, "base_url": base_url,
                       "daily_cap": daily_cap, "min_score": min_score, "headless": headless}.items():
        if value is not None:
            setattr(cfg, key, value)
    if skip_company:
        cfg.skip_companies = sorted(set(cfg.skip_companies) | set(skip_company))
    cfg.save()
    try:
        spec = cfg.provider_spec()
        console.print(f"AI: [bold]{spec.name}[/] form model={cfg.model or spec.model} fast model={cfg.fast_model or spec.fast_model}")
    except ConfigError as error:
        console.print(f"[red]AI: {error}[/]")
    console.print(f"Data: {cfg.home}   daily cap: {cfg.daily_cap}   min score: {cfg.min_score}   headless: {cfg.headless}")
    console.print(f"Google Chrome: {'yes' if chrome_path() else 'no (Playwright Chromium will be used)'}")
    try:
        import jobspy  # noqa: F401

        console.print("Job search (JobSpy): installed")
    except ImportError:
        console.print("Job search (JobSpy): [yellow]not installed[/] - pip install 'jobforge[search]'")


@main.command()
@click.option("--provider", type=click.Choice(sorted(p for p in PROVIDERS if PROVIDERS[p].key_env)), default="anthropic",
              show_default=True)
def key(provider: str) -> None:
    """Save an API key (typed hidden) to ~/.jobforge/keys.env, readable by you only."""
    cfg = config_mod.load()
    spec = PROVIDERS[provider]
    value = click.prompt(f"{spec.key_env}", hide_input=True).strip()
    if not value:
        raise click.ClickException("no key given")
    config_mod.save_key(cfg.home, spec.key_env, value)
    cfg.provider = provider
    cfg.save()
    console.print(f"Saved {spec.key_env} (ends …{value[-4:]}) and set the provider to {provider}.")


@main.command(name="email")
@click.option("--address", help="Gmail address (default: the email on your resume)")
def email_cmd(address: str | None) -> None:
    """Let JobForge read verification mails (Gmail IMAP + an app password, typed hidden, stored encrypted)."""
    import imaplib

    from jobforge.mail import Mailbox

    cfg, db = _ctx()
    stored = db.profile()
    address = address or (stored[0].get("email") if stored else None) or click.prompt("Gmail address")
    value = click.prompt(f"App password for {address}", hide_input=True).strip()
    box = Mailbox(address, value)
    try:
        count = box.check()
    except (imaplib.IMAP4.error, OSError) as error:
        raise click.ClickException(f"Gmail refused the sign-in ({error}). Check the app password; nothing was saved.")
    box.save(db, cfg.home)
    console.print(f"Signed in to {address} ({count} mails in the inbox). Saved encrypted; JobForge only reads mail.")


@main.command()
@click.argument("resume", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def init(resume: Path) -> None:
    """Read your resume into a profile."""
    from jobforge.profile import import_resume

    cfg, db = _ctx()
    llm = _llm(cfg)
    with console.status("Reading your resume…"):
        profile = import_resume(db, llm, resume)
    cfg.resume = str(resume.resolve())
    cfg.save()
    console.print(f"[green]Profile saved[/] for {profile['first_name']} {profile['last_name']} "
                  f"({profile['total_years_experience']:g} years, {profile['current_title'] or 'no current title'})")
    console.print("Skills: " + ", ".join(profile["skills"][:25]))
    console.print("Will search for: " + ", ".join(profile["target_titles"]))
    console.print(f"\n{len(db.pending())} questions are waiting for you: run [bold]jobforge answers[/]")


@main.command()
@click.option("--list", "show", is_flag=True, help="Show saved answers")
@click.option("--set", "pair", nargs=2, help='Save one answer: --set "Notice period" "30 days"')
def answers(show: bool, pair: tuple[str, str] | None) -> None:
    """Answer the questions forms asked that only you can answer. Each is asked once."""
    _, db = _ctx()
    if pair:
        db.remember(pair[0], pair[1], "user")
        console.print("saved")
        return
    if show:
        t = Table("question", "answer", "from")
        for r in db.answers():
            t.add_row(r["question"], r["answer"], r["source"])
        console.print(t)
        return
    pending = db.pending()
    if not pending:
        console.print("No questions waiting.")
        return
    console.print(f"{len(pending)} questions. Press Enter to skip one.\n")
    for row in pending:
        answer = click.prompt(row["question"], default="", show_default=False).strip()
        if answer:
            db.remember(row["question"], answer, "user")
    left = len(db.pending())
    if left == 0:
        blocked = db.jobs(dbm.NEEDS_INPUT)
        for job in blocked:
            db.set_job(job["id"], status=dbm.RANKED)
        if blocked:
            console.print(f"{len(blocked)} jobs that were waiting on answers are back in the queue.")


@main.command()
@click.argument("url")
@click.option("--title", default="")
@click.option("--company", default="")
def add(url: str, title: str, company: str) -> None:
    """Add one job by its link (best: the company's own application page)."""
    _, db = _ctx()
    jid = db.add_job(url=url, title=title or "(title not given)", company=company or "(company not given)", source="manual")
    if jid is None:
        console.print("Already added.")
    else:
        db.set_job(jid, status=dbm.RANKED, score=100, score_reason="added by you")
        console.print(f"Added {jid}")


@main.command()
@click.option("--title", "titles", multiple=True, help="Job title to search (default: from your resume)")
@click.option("--location", default="India")
@click.option("--site", "sites", multiple=True, type=click.Choice(["naukri", "linkedin", "indeed", "glassdoor", "google"]))
@click.option("--per-title", default=30)
@click.option("--hours-old", default=72)
def search(titles, location, sites, per_title, hours_old) -> None:
    """Search job boards for your titles."""
    from jobforge.discover import search as run

    _, db = _ctx()
    if not titles:
        stored = db.profile()
        if not stored:
            raise click.ClickException("no profile: run `jobforge init <resume.pdf>` or pass --title")
        titles = stored[0]["target_titles"][:4]
    with console.status(f"Searching {', '.join(titles)} in {location}…"):
        try:
            res = run(db, list(titles), location, tuple(sites) or ("naukri", "linkedin", "indeed"), per_title, hours_old)
        except RuntimeError as error:
            raise click.ClickException(str(error)) from error
    console.print(f"Found {res.found}, new {res.added} ({res.duplicates} already seen on another site).")
    for e in res.errors:
        console.print(f"[yellow]{e}[/]")


@main.command()
@click.option("--limit", default=200)
def rank(limit: int) -> None:
    """Score new jobs against your profile."""
    from jobforge.rank import rank as run

    cfg, db = _ctx()
    llm = _llm(cfg)
    with console.status("Ranking…"):
        res = run(db, llm, cfg, limit)
    console.print(f"Ranked {res.ranked}, skipped by rules {res.gated}, failed {res.failed}. "
                  f"Tokens: {llm.usage.input_tokens} in / {llm.usage.output_tokens} out")


@main.command()
@click.option("--status", default=None, help="new, ranked, skipped, ready, needs_input, blocked, submitted …")
@click.option("--limit", default=40)
def jobs(status: str | None, limit: int) -> None:
    """List jobs."""
    _, db = _ctx()
    t = Table("id", "score", "status", "title", "company", "location", "source")
    for j in db.jobs(status, limit):
        t.add_row(j["id"][:8], str(j["score"] if j["score"] is not None else ""), j["status"], (j["title"] or "")[:40],
                  (j["company"] or "")[:24], (j["location"] or "")[:20], j["source"] or "")
    console.print(t)
    console.print(" ".join(f"{k}={v}" for k, v in sorted(db.counts().items())))


@main.command()
@click.argument("job_ids", nargs=-1)
@click.option("--mode", type=click.Choice(["dry_run", "review", "auto"]), default="review", show_default=True,
              help="dry_run fills and stops; review asks you before sending; auto sends")
@click.option("--top", default=5, help="With no job ids: apply to this many of the best-ranked jobs")
@click.option("--engine", type=click.Choice(["fill", "agent"]), default="fill", show_default=True,
              help="fill: code fills, AI answers once a page; agent: AI drives every step")
@click.option("--accounts/--no-accounts", default=None,
              help="Let JobForge create site accounts (Workday) with your email. Default: on for review/auto, off for dry_run")
def apply(job_ids, mode: str, top: int, engine: str, accounts: bool | None) -> None:
    """Fill (and with your yes, send) applications."""
    from jobforge.apply.runner import BrowserHost, Runner, pick_targets

    cfg, db = _ctx()
    llm = _llm(cfg)
    targets = pick_targets(db, cfg, list(job_ids), top)
    if not targets:
        raise click.ClickException("nothing to apply to (rank jobs first, or pass job ids)")

    async def decide(out, proof: Path, job) -> bool:
        console.rule("Ready to send")
        console.print(out.summary)
        for a in out.answers:
            mark = " [yellow](guessed)[/]" if a.get("inferred") else ""
            src = f" [dim]{a['source']}[/]" if a.get("source") else ""
            console.print(f"  • {a['question']}: [bold]{a['answer']}[/]{mark}{src}")
        console.print(f"Screenshot: {proof / 'filled.png'}  (the browser window shows the form too)")
        return await asyncio.to_thread(click.confirm, "Send this application?", default=False)

    def emit(kind: str, data: dict) -> None:
        if kind == "job_start":
            job = data["job"]
            console.rule(f"{job.get('title')} @ {job.get('company')}")
        elif kind == "log":
            console.print(data["text"], style="dim")
        elif kind == "job_done":
            color = {"submitted": "green", "ready": "cyan", "needs_input": "yellow"}.get(data["status"], "red")
            console.print(f"[{color}]{data['status']}[/] {data['reason']} — {data['steps']} steps, "
                          f"{data['seconds']:.0f}s. Proof: {data['proof']}")
            if data["missing"]:
                console.print("Questions for you (run `jobforge answers`): " + "; ".join(data["missing"]))

    async def run() -> None:
        host = BrowserHost(cfg)
        try:
            await host.get()
            if host.view:
                console.print("Live view on: JobForge's tab has a glowing border; press Pause in its bar to take "
                              "over.", style="dim")
            await Runner(cfg, db, llm, host, emit, decide, engine).run(targets, mode, accounts)
        finally:
            await host.close()

    asyncio.run(run())
    console.print(f"Model usage this run: {llm.usage.calls} calls, {llm.usage.input_tokens} in / "
                  f"{llm.usage.output_tokens} out tokens")


@main.command()
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8765, show_default=True)
@click.option("--token", envvar="JOBFORGE_TOKEN", help="Access token the app sends (default: a random one, printed)")
@click.option("--parent-pid", type=int, default=None, help="Exit when this process ends (the desktop app)")
def serve(host: str, port: int, token: str | None, parent_pid: int | None) -> None:
    """Run the desktop app's local backend."""
    import secrets

    from jobforge.server import serve as run

    if host not in ("127.0.0.1", "localhost", "::1"):
        raise click.ClickException("the backend serves your data: it listens on this computer only")
    if not token:
        token = secrets.token_urlsafe(24)
        console.print(f"Token: {token}")
    run(host, port, token, parent_pid)


@main.command()
@click.argument("site", type=click.Choice(["naukri"]))
def login(site: str) -> None:
    """Sign in to a job site once, by hand, in JobForge's Chrome (the session is kept for applying)."""
    from jobforge.apply import naukri
    from jobforge.apply.agent import open_browser

    cfg, _ = _ctx()

    async def run() -> None:
        async with open_browser(cfg) as ctx:
            if await naukri.logged_in(ctx):
                console.print("Already logged in to Naukri.", style="green")
                return
            page = await ctx.new_page()
            await page.goto(naukri.LOGIN_URL, wait_until="domcontentloaded")
            console.print("Log in to Naukri in the Chrome window (password or OTP), then come back here.")
            await asyncio.to_thread(click.pause, "Press any key once you are logged in...")
            if await naukri.logged_in(ctx):
                console.print("Logged in to Naukri: JobForge can apply there now.", style="green")
            else:
                console.print("No Naukri session found: log in fully, then run this again.", style="red")

    asyncio.run(run())


@main.command()
@click.option("--show-password", is_flag=True, help="Print the password JobForge uses for site accounts")
def accounts(show_password: bool) -> None:
    """Site accounts JobForge made or signed in to (Workday), and their password."""
    from jobforge.secret import account_password

    cfg, db = _ctx()
    t = Table("site", "email", "status", "updated")
    for a in db.accounts():
        t.add_row(a["host"], a["email"], a["status"], a["updated_at"][:16])
    console.print(t)
    if show_password:
        password, new = account_password(db, cfg.home)
        console.print(f"Account password{' (new)' if new else ''}: [bold]{password}[/]  — the same on every site.")
    else:
        console.print("The password is stored encrypted; `jobforge accounts --show-password` prints it.")


@main.command()
@click.option("--limit", default=30)
def history(limit: int) -> None:
    """Applications tried, newest first."""
    _, db = _ctx()
    t = Table("when", "outcome", "mode", "reason", "title", "company", "steps")
    for a in db.applications(limit):
        t.add_row(a["at"][:16], a["outcome"], a["mode"], (a["reason"] or "")[:30], (a["title"] or "")[:30],
                  (a["company"] or "")[:20], str(a["steps"]))
    console.print(t)


@main.command(hidden=True)
def selfcheck() -> None:
    """Opens the browser JobForge would use, headless, and loads a page: proves an installed copy works."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome" if chrome_path() else None, headless=True)
        page = browser.new_page()
        page.set_content("<title>ok</title>")
        console.print(f"browser ok: {page.title()} ({'Google Chrome' if chrome_path() else 'Chromium'} {browser.version})")
        browser.close()

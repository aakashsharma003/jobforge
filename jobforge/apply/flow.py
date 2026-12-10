"""Applying page by page: read the fields, answer them, fill them, check them, move on. The model is asked once a page
(only for what code could not answer), and drives the browser itself only as a fallback with a small step budget."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import Any

from playwright.async_api import BrowserContext

from jobforge.apply import live, platforms
from jobforge.apply.agent import Confirm, Outcome, Session, agent_session, finalize, open_session
from jobforge.apply.answers import Answer, resolve
from jobforge.apply.fields import Field, PageState, read_page
from jobforge.apply.fill import fill
from jobforge.apply.page import ACCOUNT_TEXT, SUBMIT_TEXT
from jobforge.apply.platforms import AccountContext, Platform
from jobforge.config import Config
from jobforge.db import DB
from jobforge.llm import LLM
from jobforge.mail import Mailbox
from jobforge.secret import account_password

MAX_PAGES = 16
FALLBACK_STEPS = 15
POSITIONAL = re.compile(r"\(\d+ of \d+\)$")
HANDBACKS = 2  # times the agent may hand a page back to code after reaching a known site's account step
START = re.compile(r"^(apply|apply now|apply for this (job|position|role)|apply manually|start (your )?application|"
                   r"i'?m interested|apply to this job|apply online)$", re.IGNORECASE)
NEXT = re.compile(r"^(next|continue|save (and|&) continue|proceed|next step|save and next|review( application)?)\b", re.IGNORECASE)
# A sign-in or create-account step, recognised before it shows a password field (Workday shows a chooser first).
ACCOUNT_WALL = re.compile(r"create account\s*/\s*sign in|sign in with email|create (an )?account to apply|"
                          r"already have an account|sign in to apply|log ?in to apply", re.IGNORECASE)
COOKIES = re.compile(r"^(accept( all)?( cookies)?|allow( all)?( cookies)?|i accept|got it|agree|ok)$", re.IGNORECASE)
CLOSED = re.compile(r"page you are looking for (doesn.t|does not) exist|this job posting is no longer|no longer (accepting|available|open|exists?)|(job|post|posting|position|requisition) (\w+ )?(does not|doesn.t|no longer) exists?|job not found|(job|position|requisition) (is )?(no longer|not) available|position (has been|is) (filled|closed)|job (is )?(closed|expired)|"
                    r"posting (has )?(closed|expired)|page (not found|doesn'?t exist)|\b404\b", re.IGNORECASE)


A11Y_NOTE = re.compile(r"\s*[(\[]?\s*(opens|open) in (a )?new (window|tab)\s*[)\]]?\s*$|\s*[-–:]\s*(external link)$",
                       re.IGNORECASE)


def _button(state: PageState, rx: re.Pattern[str]) -> dict[str, str] | None:
    """The first button whose text (without "(opens in new window)" and the like) matches `rx`."""
    shown = [{**b, "text": A11Y_NOTE.sub("", b["text"]).strip()} for b in state.buttons]
    hits = [b for b in shown if rx.search(b["text"]) and not ACCOUNT_TEXT.search(b["text"])
            and not re.search(r"linkedin|indeed|google|autofill|with resume|seek", b["text"], re.IGNORECASE)]
    if rx is START:  # Workday: "Apply Manually" over "Autofill with Resume"
        hits.sort(key=lambda b: 0 if "manual" in b["text"].lower() else 1)
    return hits[0] if hits else None


async def _read_when_ready(browser, log: Callable[[str], None]) -> PageState:
    """The page once it has rendered: script-built sites (Workday, SmartRecruiters) are blank at first. Waits up
    to ~20 s for fields or buttons to appear, and clears a cookie banner on the way."""
    live.note("Reading the page")
    state = await read_page(browser)
    for _ in range(10):
        banner = next((b for b in state.buttons if COOKIES.search(b["text"])), None)
        if banner:
            log(f"  · cookie banner: {banner['text']!r}")
            try:
                await browser.click(banner["ref"])
            except Exception:  # noqa: BLE001  A banner that will not close is not worth stopping for.
                pass
            await asyncio.sleep(0.8)
            state = await read_page(browser)
            continue
        if state.fields or len(state.buttons) > 2 or CLOSED.search(state.text):
            return await _until_stable(browser, state)
        try:
            await browser.page.wait_for_load_state("networkidle", timeout=4000)
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(1.5)
        state = await read_page(browser)
    return state


async def _until_stable(browser, state: PageState) -> PageState:
    """Forms render in parts (Workday showed 1 field, then 15): read again until the count stops changing."""
    for _ in range(5):
        await asyncio.sleep(1.2)
        again = await read_page(browser)
        if len(again.fields) == len(state.fields):
            return again
        state = again
    return state


def _problems(state: PageState) -> list[Field]:
    return [f for f in state.fields if not f.disabled and ((f.required and f.empty) or f.invalid)]


async def apply_job(ctx: BrowserContext, job: Any, db: DB, llm: LLM, cfg: Config, mode: str,
                    confirm: Confirm | None = None, log: Callable[[str], None] = print, accounts: bool | None = None,
                    wait_for_user: Callable[[str], Awaitable[None]] | None = None) -> Outcome:
    """`accounts`: may a site account (Workday) be created in your name. Default: yes when sending (review, auto),
    no in a dry run, which must leave nothing behind."""
    s = await open_session(ctx, job, db, cfg)
    if isinstance(s, Outcome):
        return s
    allow_accounts = (mode != "dry_run") if accounts is None else accounts
    try:
        out = await fill_pages(s, db, llm, log, cfg, allow_accounts, wait_for_user)
    except Exception as error:  # noqa: BLE001  A page that breaks the engine goes to the agent, not to a crash.
        s.transcript.append(f"[engine error] {type(error).__name__}: {error}")
        out = await _fallback(s, db, llm, log, f"The form filler failed here ({type(error).__name__}).", [], 0)
        if out.status == "handback":
            out = await fill_pages(s, db, llm, log, cfg, allow_accounts, wait_for_user)
    return await finalize(s, out, db, llm, cfg, mode, confirm)


async def fill_pages(s: Session, db: DB, llm: LLM, log: Callable[[str], None], cfg: Config | None = None,
                     allow_accounts: bool = False,
                     wait_for_user: Callable[[str], Awaitable[None]] | None = None) -> Outcome:
    record: list[dict[str, Any]] = []  # every answer given, for your review
    out = Outcome("failed")
    for _ in range(HANDBACKS + 1):
        out = await _fill_pages(s, db, llm, log, cfg, allow_accounts, wait_for_user, record)
        if out.status != "handback":
            return out
        log("  · the agent reached a site JobForge knows: code takes over again")
        s.transcript.append(f"[handback] {s.browser.page.url}")
    out.status = "blocked"
    return out


async def _fill_pages(s: Session, db: DB, llm: LLM, log: Callable[[str], None], cfg: Config | None,
                      allow_accounts: bool, wait_for_user: Callable[[str], Awaitable[None]] | None,
                      record: list[dict[str, Any]]) -> Outcome:
    browser = s.browser
    missing: list[str] = []
    ai_calls_before = llm.usage.calls
    last_sig = ""
    starts = 0
    waits = 0
    known: Platform | None = None  # a platform recognised by its account step, kept on its company's own domain
    for page_no in range(1, MAX_PAGES + 1):
        state = await _read_when_ready(browser, log)
        log(f"  page {page_no}: {state.heading[:60] or state.url[:60]} — {len(state.fields)} fields")
        s.transcript.append(f"[page {page_no}] {state.url} fields={len(state.fields)} buttons="
                            f"{[b['text'] for b in state.buttons][:15]}")
        if CLOSED.search(state.heading) and not _button(state, START):
            # Checked before filling anything: a "this job no longer exists" page often carries a job-alert form.
            return Outcome("blocked", "closed", f"the posting is closed: {state.heading[:80]}", steps=page_no,
                           answers=record)
        if state.captcha:
            if await _person_solves_captcha(browser, log):
                continue  # read the page again, now without the puzzle
            return Outcome("blocked", "captcha", "a captcha needs a person", steps=page_no, answers=record)
        plat = platforms.for_url(browser.page.url)
        if plat is platforms.GENERIC and known is not None:
            plat = known
        wall = await _account_platform(browser.page, plat, bool(ACCOUNT_WALL.search(state.text)))
        if wall is not None:  # each account platform's own markers, on any host
            known = wall
            if cfg is None:
                return Outcome("blocked", "login", f"this {wall.name} site needs an account", steps=page_no,
                               answers=record)
            email = s.profile.get("email") or ""
            if not email:
                return Outcome("blocked", "login", f"no email in your profile for the {wall.name} account",
                               steps=page_no)
            password, _ = account_password(db, cfg.home)
            box = Mailbox.from_store(db, cfg.home)
            app_tab = browser.page
            why = await wall.account_step(app_tab, AccountContext(db, email, password, allow_accounts, log,
                                                                  wait_for_user, box))
            browser.page = app_tab  # the verification link opened (and closed) a tab of its own: back to the form
            if why:
                return Outcome("blocked", "login", why.removeprefix("login: "), steps=page_no, answers=record)
            await browser.settle()
            last_sig = ""
            continue
        if state.password or (ACCOUNT_WALL.search(state.text) and not [f for f in state.fields if f.kind != "file"]):
            return Outcome("blocked", "login", "this site needs an account to apply (sign-in or create-account page)",
                           steps=page_no, answers=record)
        await plat.before_fill(browser.page, log)
        mine = await plat.on_sections_page(browser.page)  # Workday's My Experience: jobs, education, skills
        if mine and state.signature() != last_sig:  # filled from your info, once per new page
            entries = await plat.fill_sections(browser.page, s.profile, log)
            record += entries
            s.transcript += [f"[experience] {e['question']} <- {e['answer']} {e['result']}" for e in entries]
            # Your school is never left to the AI agent (it once picked "Averett University"): any failure there stops.
            unlisted = [e for e in entries if e["question"] == "Education: school" and e["result"] != "ok"]
            if unlisted:  # no match and no "Other": you decide (an alias in my_info.yaml), never a near name
                return Outcome("needs_input", "missing_info", "a value is not in the site's list", steps=page_no,
                               answers=record, missing=[
                                   f"{e['question']}: {e['answer']} on this site, and it has no Other/Not Listed/"
                                   "Not Found option. Add a name it should use as also_known_as in my_info.yaml"
                                   for e in unlisted])
            state = await read_page(browser)
        # Those entries' boxes are filled from your info above, never from the answer bank.
        fillable = [f for f in state.fields if not f.disabled and not (mine and plat.owns_field(f.id or ""))]
        if not fillable:
            review_submit = next((b for b in state.buttons if SUBMIT_TEXT.search(b["text"])), None)
            if review_submit and page_no > 1:  # a review page: nothing to fill, only the send control
                if state.captcha_box and not await _captcha_passed(browser, log):
                    return Outcome("blocked", "captcha", "the captcha wants a puzzle solved", steps=page_no,
                                   answers=record)
                s.transcript.append(f"[ready] review page, submit control {review_submit['text']!r}")
                return Outcome("ready", "none", f"filled {len(record)} fields on {page_no} page(s)",
                               submit_target=review_submit["ref"], answers=record, steps=page_no)
            if CLOSED.search(state.text):
                return Outcome("blocked", "closed", "the posting is closed", steps=page_no)
            if plat.still_loading(bool(_button(state, NEXT))) and waits < 4:
                waits += 1
                await asyncio.sleep(4)
                continue
            start = _button(state, START)
            if start and starts < 3:
                starts += 1
                log(f"  · click {start['text']!r}")
                await browser.click(start["ref"])
                await browser.settle()
                await asyncio.sleep(1.5)
                continue
            return await _fallback(s, db, llm, log, "There is no form on this page yet; find the application form.",
                                   record, page_no)

        if state.signature() == last_sig and state.errors:
            note = "The page did not move on. Errors: " + " | ".join(state.errors[:8])
            return await _fallback(s, db, llm, log, note, record, page_no)
        last_sig = state.signature()

        # Answer and fill, then check and fix once.
        tried: set[str] = set()  # labels answered on this page
        for attempt in range(2):
            targets = fillable if attempt == 0 else [f for f in _problems(state)
                                                     if not (mine and plat.owns_field(f.id or ""))]
            if not targets:
                break
            note = "" if attempt == 0 else "Errors on the page: " + " | ".join(state.errors[:8])
            # The second pass: an answer the page refused goes to the model; a field not tried yet goes the usual way.
            refused = {f.label for f in targets if f.label in tried}
            live.note(f"Working out answers for {len(targets)} field(s): your info first, the AI only for the rest")
            res = await asyncio.to_thread(resolve, targets, s.profile, s.resume_text, s.job, db, llm, note,
                                          refused if attempt else False)
            missing += [q for q in res.missing if q not in missing]
            start = len(record)
            await _fill_all(s, state, res.answers, record, log, db)
            tried |= {r["question"] for r in record[start:]}
            await asyncio.sleep(0.8)
            state = await read_page(browser, discover_options=False)
            _check_back(state, record[start:], log)
        if missing:
            empty = [f.label for f in _problems(state) if f.label not in missing]
            summary = "questions only you can answer" + (
                "; also still empty: " + "; ".join(e[:60] for e in empty[:8]) if empty else "")
            return Outcome("needs_input", "missing_info", summary, steps=page_no, answers=record, missing=missing)
        left = _problems(state)
        if left:
            note = ("These required fields are still empty or invalid: "
                    + "; ".join(f"{f.ref} {f.label!r}" for f in left[:10])
                    + (". Errors: " + " | ".join(state.errors[:6]) if state.errors else ""))
            return await _fallback(s, db, llm, log, note, record, page_no)

        submit = next((b for b in state.buttons if SUBMIT_TEXT.search(b["text"])), None)
        if submit and state.captcha_box and not await _captcha_passed(browser, log):
            return Outcome("blocked", "captcha", "the captcha wants a puzzle solved", steps=page_no, answers=record)
        if submit:
            s.transcript.append(f"[ready] submit control {submit['text']!r}; model calls: {llm.usage.calls - ai_calls_before}")
            return Outcome("ready", "none", f"filled {len(record)} fields on {page_no} page(s)", submit_target=submit["ref"],
                           answers=record, steps=page_no)
        nxt = _button(state, NEXT)
        if not nxt:
            return await _fallback(s, db, llm, log, "The fields are filled; find how to go on or the submit control.",
                                   record, page_no)
        log(f"  · click {nxt['text']!r}")
        await browser.click(nxt["ref"])
        await browser.settle()
        await asyncio.sleep(1.2)
    return Outcome("blocked", "too_many_pages", f"more than {MAX_PAGES} pages", answers=record, steps=MAX_PAGES)


CAPTCHA_BOXES = (('iframe[src*="recaptcha/api2/anchor"], iframe[src*="recaptcha/enterprise/anchor"]', "#recaptcha-anchor"),
                 ('iframe[src*="hcaptcha.com"][src*="frame=checkbox"]', "#checkbox"))


async def _tick_captcha(browser, log: Callable[[str], None]) -> bool:
    """Ticks an "I'm not a robot" box once, as a person would. True when it is ticked without a puzzle."""
    page = browser.page
    for frame_sel, box_sel in CAPTCHA_BOXES:
        frames = page.locator(frame_sel)
        if not await frames.count():
            continue
        box = page.frame_locator(frame_sel).first.locator(box_sel)
        try:
            if await box.get_attribute("aria-checked", timeout=5000) != "true":
                log("  · ticking the captcha checkbox")
                await box.click(timeout=8000)
            for _ in range(8):
                await asyncio.sleep(1)
                if await box.get_attribute("aria-checked", timeout=3000) == "true":
                    return True
        except Exception:  # noqa: BLE001  Unreadable or unclickable: a person has to do it.
            return False
        return False  # a puzzle opened instead
    return True  # a Cloudflare box ticks itself, or none was found


CAPTCHA_WAIT_S = 300  # how long JobForge waits for you to solve a captcha puzzle


async def _captcha_passed(browser, log: Callable[[str], None]) -> bool:
    """The checkbox ticked by JobForge, or, when a puzzle opens instead, solved by you."""
    return await _tick_captcha(browser, log) or await _person_solves_captcha(browser, log)


async def _person_solves_captcha(browser, log: Callable[[str], None]) -> bool:
    """Hands the tab to you for a captcha puzzle and waits for Continue. Only with the live view on (someone can
    see the browser); never longer than CAPTCHA_WAIT_S. True once the captcha really shows as passed."""
    view = live.active()
    if view is None:
        return False
    log("  · captcha puzzle: your turn in the browser (solve it, then press Continue in the bar)")
    try:
        await asyncio.wait_for(view.your_turn("Solve the captcha in this tab, then press Continue", button="Continue"),
                               CAPTCHA_WAIT_S)
    except TimeoutError:
        await view.take_back()
        log(f"  · no answer within {CAPTCHA_WAIT_S // 60} minutes")
        return False
    await asyncio.sleep(1)
    solved = await _captcha_state(browser.page)
    log("  · captcha passed" if solved else "  · the captcha still is not passed")
    return solved


async def _captcha_state(page) -> bool:
    """No puzzle on screen, and every captcha checkbox on the page ticked."""
    try:
        puzzle = await page.evaluate("""() => [...document.querySelectorAll('iframe')].some(f => {
            const r = f.getBoundingClientRect(), s = getComputedStyle(f);
            return r.height > 60 && s.visibility !== 'hidden' && s.display !== 'none' &&
              /recaptcha\\/(api2|enterprise)\\/bframe|hcaptcha\\.com.*challenge|arkoselabs|funcaptcha/.test(f.src || ''); })""")
        if puzzle:
            return False
        for frame_sel, box_sel in CAPTCHA_BOXES:
            if await page.locator(frame_sel).count():
                box = page.frame_locator(frame_sel).first.locator(box_sel)
                if await box.get_attribute("aria-checked", timeout=3000) != "true":
                    return False
        return True
    except Exception:  # noqa: BLE001  Unreadable: not passed.
        return False


async def _known_account_step(page) -> bool:
    try:
        return await _account_platform(page, platforms.for_url(page.url), True) is not None
    except Exception:  # noqa: BLE001  A closed or crashed page is no account step.
        return False


async def _account_platform(page, current: Platform, wall_text: bool) -> Platform | None:
    """The platform whose account step this page is. The current site's platform, or one with an account wall
    in sight, may take a few seconds to show it; the others are checked at once."""
    for p in platforms.with_accounts():
        if await p.on_account_step(page, wait=12 if (p is current or wall_text) else 0):
            return p
    return None


async def _fill_all(s: Session, state: PageState, answers: dict[str, Answer], record: list[dict[str, Any]],
                    log: Callable[[str], None], db: DB | None = None) -> None:
    by_ref = {f.ref: f for f in state.fields}
    # Files first: some sites parse the resume and overwrite fields filled before the upload.
    # Country next: choosing it redraws the form (Workday adds local-name and state boxes), so it goes before them.
    def rank(kv) -> int:
        f = by_ref.get(kv[0])
        if f and f.kind == "file":
            return 0
        return 1 if f and re.match(r"^\W*country\b", f.label, re.IGNORECASE) else 2

    order = sorted(answers.items(), key=rank)
    fresh: dict[str, Any] | None = None
    for ref, ans in order:
        f = by_ref.get(ref)
        if not f:
            continue
        if fresh is not None:  # the page was read again, which renumbers every ref: find this question anew
            g = fresh.get(f.label)
            if g is None or g.kind != f.kind:
                continue  # gone with the redraw; the check after this pass reports it if it's still needed
            f = g
        value = s.resume if ans.value == "<resume>" else ans.value
        how = None
        try:
            how = await fill(s.browser, f, value, s.resume)
            ok = "ok"
        except Exception as error:  # noqa: BLE001  Checked again below; the fix round or the agent handles it.
            ok = f"failed: {str(error).splitlines()[0][:120]}"
            if "not on the page any more" in ok:  # the form was redrawn: the same question, read again
                try:
                    if fresh is None:
                        await asyncio.sleep(1)
                        fresh = {g.label: g for g in (await read_page(s.browser, discover_options=False)).fields}
                    if (g := fresh.get(f.label)) is not None:
                        how = await fill(s.browser, g, value, s.resume)
                        ok = "ok"
                except Exception as again:  # noqa: BLE001
                    ok = f"failed: {str(again).splitlines()[0][:120]}"
        shown = "resume uploaded" if ans.value == "<resume>" else ans.value
        if ok == "ok" and how:
            shown = f"{shown} ({how})"
        if ok == "ok" and ans.source == "ai" and ans.value != "<resume>":
            # The question bank: the same answer next time without the AI, and listed for you to check.
            from jobforge import me

            if db is not None and not POSITIONAL.search(f.label):  # "Name (2 of 3)" means nothing on another form
                db.remember(f.label, ans.value, "ai")
            me.log_new_question(s.resume, f.label, ans.value, s.job["company"] or "", f.option_labels)
        record.append({"question": f.label, "answer": shown, "source": ans.source, "inferred": ans.inferred, "result": ok})
        s.transcript.append(f"[fill] {f.label[:60]!r} <- {shown[:80]!r} ({ans.source}{', guessed' if ans.inferred else ''}) {ok}")
        short = shown if len(shown) <= 60 else shown[:59] + "…"
        log(f"  · {f.label[:45]:45} ← {short} [{ans.source}]" + ("" if ok == "ok" else f" ✗ {ok}"))


def _check_back(state: PageState, entries: list[dict[str, Any]], log: Callable[[str], None]) -> None:
    """A fill the browser called fine can leave the field empty (custom lists): read it back, and say so."""
    now = {f.label: f for f in state.fields}
    for e in entries:
        f = now.get(e["question"])
        if e["result"] == "ok" and f is not None and f.kind != "file" and f.empty:
            e["result"] = "empty after filling"
            log(f"  ✗ {e['question'][:45]} is still empty after filling")
        elif f is not None and f.invalid and e["result"] == "ok":
            e["result"] = "refused by the page"


async def _fallback(s: Session, db: DB, llm: LLM, log: Callable[[str], None], note: str,
                    record: list[dict[str, Any]], pages: int) -> Outcome:
    log(f"  → handing this page to the agent: {note[:100]}")
    s.transcript.append(f"[fallback] {note}")
    out = await agent_session(s, db, llm, FALLBACK_STEPS, note=f"The form is partly filled already. {note}", log=log)
    if out.status == "blocked" and out.reason in ("login", "") and await _known_account_step(s.browser.page):
        # The agent walked from a careers page to a site whose account step code handles (Workday): hand it back.
        record += out.answers
        return Outcome("handback", answers=record)
    out.answers = record + out.answers
    out.steps += pages
    return out

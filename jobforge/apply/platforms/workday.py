# ruff: noqa: B023  (fill_experience's step helpers run inside the loop iteration that defines them)
"""Workday: the account step and the few widgets the generic fill engine does not know.

From the workflow in workday-agent (src/agent/navigator.js, tasks/auth.js) and AIHawk's Workday notes. Workday is
one web app for every company, and its `data-automation-id` attributes are the same everywhere, so code can drive it.

Each company's Workday site is a separate account. JobForge signs in with your resume's email and the one account
password it generated (encrypted), or creates the account the first time. It never retries a failed password:
Workday locks accounts after a few attempts.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from urllib.parse import urlsplit

from playwright.async_api import Page

from jobforge import mail
from jobforge.db import DB
from jobforge.mail import Mailbox

HOSTS = ("myworkdayjobs.com", "myworkdaysite.com")
VERIFY_WAIT_S = 600
VERIFY_POLL_S = 20
MAIL_WAIT_S = 300


def is_workday(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in HOSTS)


def site_key(url: str) -> str:
    """One account per company site: the host plus the career site's path (wd3.myworkdaysite.com hosts many)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host.endswith("myworkdaysite.com"):
        m = re.search(r"/recruiting/([^/]+)", parts.path)
        return f"{host}/{m.group(1)}" if m else host
    return host


def aid(name: str) -> str:
    return f'[data-automation-id="{name}"]'


async def _visible(page: Page, selector: str, timeout: float = 0) -> bool:
    try:
        if timeout:
            await page.locator(selector).first.wait_for(state="visible", timeout=timeout)
        return await page.locator(selector).first.is_visible()
    except Exception:  # noqa: BLE001
        return False


async def _shown(page: Page, selector: str):
    """The visible element of those matching: sign-in and create-account forms share automation ids."""
    loc = page.locator(selector)
    for i in range(await loc.count()):
        if await loc.nth(i).is_visible():
            return loc.nth(i)
    return loc.first


async def _type(page: Page, selector: str, value: str) -> None:
    box = await _shown(page, selector)
    await box.click(timeout=5000)
    await box.fill("", timeout=5000)
    await box.type(value, delay=25)


async def _press(page: Page, name: str) -> None:
    """Workday covers its buttons with a click_filter layer; a forced click goes through it."""
    await (await _shown(page, aid(name))).click(timeout=8000, force=True)


async def _errors(page: Page) -> str:
    try:
        texts = await page.locator(f'{aid("errorMessage")}, [role=alert]').all_inner_texts()
    except Exception:  # noqa: BLE001
        return ""
    return " | ".join(t.strip() for t in texts if t.strip())[:400]


async def on_account_step(page: Page, wait: float = 0) -> bool:
    """Whether the page is Workday's Create Account/Sign In step. With `wait`, gives its buttons that many seconds
    to render first: the step's heading shows before them."""
    deadline = time.monotonic() + wait
    while True:
        if await _account_markers(page):
            return True
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(1)


async def on_login_page(page: Page) -> bool:
    """A plain Workday sign-in page (".../login?redirect=..."): not the application form, whatever else it shows."""
    return "/login" in urlsplit(page.url).path or await _visible(page, aid("signInSubmitButton"))


async def _account_markers(page: Page) -> bool:
    return any([
        await _visible(page, aid("SignInWithEmailButton")),
        await _visible(page, aid("signInSubmitButton")),
        await _visible(page, aid("createAccountSubmitButton")),
        await _visible(page, aid("createAccountLink")),
    ])


async def _sign_in(page: Page, email: str, password: str) -> None:
    if not await _visible(page, aid("signInSubmitButton")) and not await _visible(page, aid("SignInWithEmailButton")):
        # The page opened on Create Account: its "Already have an account? Sign In" link, else the header's.
        for target in (aid("signInLink"), aid("utilityButtonSignIn"),
                       'button:text-is("Sign In"), a:text-is("Sign In"), [role="button"]:text-is("Sign In")'):
            loc = page.locator(target)
            if await loc.count() and await loc.first.is_visible():
                await loc.first.click(timeout=5000)
                for _ in range(10):
                    await asyncio.sleep(0.5)
                    if await _visible(page, aid("signInSubmitButton")) or await _visible(page, aid("SignInWithEmailButton")):
                        break
                break
    if await _visible(page, aid("SignInWithEmailButton")):
        await _press(page, "SignInWithEmailButton")
        await asyncio.sleep(1.5)
    await _type(page, aid("email"), email)
    await _type(page, aid("password"), password)
    await _press(page, "signInSubmitButton")
    await asyncio.sleep(4)


async def _create(page: Page, email: str, password: str) -> None:
    if await _visible(page, aid("SignInWithEmailButton")):
        await _press(page, "SignInWithEmailButton")
        await asyncio.sleep(1.5)
    if not await _visible(page, aid("createAccountSubmitButton")):
        await _press(page, "createAccountLink")
        await asyncio.sleep(1.5)
    await _type(page, aid("email"), email)
    await _type(page, aid("password"), password)
    await _type(page, aid("verifyPassword"), password)
    box = await _shown(page, aid("createAccountCheckbox"))
    if await box.count() and not await box.is_checked():
        await box.click(timeout=4000, force=True)
    await _press(page, "createAccountSubmitButton")
    await asyncio.sleep(4)


VERIFY_TEXT = re.compile(r"verif(y|ication)|confirm your (email|account)|check your (email|inbox)|activate", re.IGNORECASE)
EXISTS_TEXT = re.compile(r"already (exists|in use|registered)|account with this email", re.IGNORECASE)
BAD_LOGIN = re.compile(r"(wrong|invalid|incorrect).{0,30}(password|email|credentials)|locked", re.IGNORECASE)


async def account_step(page: Page, db: DB, email: str, password: str, allow_create: bool,
                       tell: Callable[[str], None], wait_for_user: Callable[[str], Awaitable[None]] | None = None,
                       mailbox: Mailbox | None = None) -> str:
    """Gets past the Create Account/Sign In step. Returns "" when through, else why not (one word + words)."""
    key = site_key(page.url)
    started = datetime.now(UTC)
    known = db.account(key)
    if known:
        tell(f"  · Workday: signing in to {key}")
        await _sign_in(page, email, password)
        if not await on_account_step(page):
            db.set_account(key, email, "verified")
            return ""
        err = await _errors(page)
        if VERIFY_TEXT.search(err + await page.inner_text("body")):
            return await _wait_verified(page, db, key, email, password, tell, wait_for_user, mailbox, started)
        return f"login: sign-in failed on {key} ({err or 'no message'}); not retried, to avoid locking the account"
    if not allow_create:
        return f"login: {key} needs a Workday account; run with --accounts to let JobForge create it"
    tell(f"  · Workday: creating an account on {key} for {email}")
    await _create(page, email, password)
    body = await page.inner_text("body")
    err = await _errors(page)
    if EXISTS_TEXT.search(err + body):
        tell("  · Workday: an account already exists for this email; signing in once with the JobForge password")
        db.set_account(key, email, "created")
        await _sign_in(page, email, password)
        if not await on_account_step(page):
            db.set_account(key, email, "verified")
            return ""
        return (f"login: an account for {email} already exists on {key} with a different password. Sign in there "
                "yourself, or reset its password to the JobForge one (`jobforge accounts --show-password`).")
    if err and not VERIFY_TEXT.search(err):
        db.set_account(key, email, "failed")
        return f"login: account creation failed on {key}: {err}"
    db.set_account(key, email, "created")
    await asyncio.sleep(3)  # the page may still be moving after the click
    body = await page.inner_text("body")
    if not await on_account_step(page, wait=3) and not VERIFY_TEXT.search(body) and not await on_login_page(page):
        db.set_account(key, email, "verified")
        return ""
    if await on_login_page(page) and not VERIFY_TEXT.search(body):
        tell("  · Workday: after Create Account the site shows a sign-in page: checking for a verification email")
    return await _wait_verified(page, db, key, email, password, tell, wait_for_user, mailbox, started)


async def _verify_by_mail(page: Page, db: DB, key: str, email: str, password: str, tell: Callable[[str], None],
                          mailbox: Mailbox, since: datetime) -> str | None:
    """Finds Workday's verification mail, opens its link in the same browser, signs in. None: do it by hand."""
    tell(f"  · Workday: waiting for the verification email for {key} (up to {MAIL_WAIT_S // 60} min)")
    found = await asyncio.to_thread(mail.wait_for_verification, mailbox, key, since, MAIL_WAIT_S)
    if not found:
        tell("  · Workday: no verification email arrived")
        return None
    if not found.link:
        tell(f"  · Workday: the email has a code ({found.code}), not a link; JobForge can't enter codes yet")
        return None
    tell(f"  · Workday: opening the verification link from \"{found.subject[:60]}\"")
    tab = await page.context.new_page()
    try:
        await tab.goto(found.link, wait_until="domcontentloaded", timeout=45000)
        await asyncio.sleep(6)
    except Exception:  # noqa: BLE001  The link may redirect or keep loading; the sign-in below is the check.
        pass
    finally:
        await tab.close()
    db.set_account(key, email, "created")
    await page.bring_to_front()
    for _ in range(2):
        await page.reload(wait_until="domcontentloaded")
        await asyncio.sleep(4)
        if not await on_account_step(page, wait=10):
            db.set_account(key, email, "verified")
            return ""
        if await _visible(page, aid("signInSubmitButton")) or await _visible(page, aid("SignInWithEmailButton")):
            await _sign_in(page, email, password)
            if not await on_account_step(page):
                db.set_account(key, email, "verified")
                return ""
            err = await _errors(page)
            if BAD_LOGIN.search(err):
                return f"login: sign-in refused on {key} after verification: {err}"
            if not VERIFY_TEXT.search(err + await page.inner_text("body")):
                break
    tell("  · Workday: the link was opened but the site still asks to verify")
    return None


async def _wait_verified(page: Page, db: DB, key: str, email: str, password: str, tell: Callable[[str], None],
                         wait_for_user: Callable[[str], Awaitable[None]] | None, mailbox: Mailbox | None = None,
                         since: datetime | None = None) -> str:
    """Verification: by mail when JobForge can read it; else you click the link and JobForge keeps signing in."""
    if mailbox:
        why = await _verify_by_mail(page, db, key, email, password, tell, mailbox, since or datetime.now(UTC))
        if why is not None:
            return why
    message = (f"Workday sent a verification email to {email} for {key}. Open it and click the link "
               f"(JobForge retries sign-in every {VERIFY_POLL_S}s for {VERIFY_WAIT_S // 60} minutes).")
    tell(f"  ⏸ {message}")
    if wait_for_user:
        await wait_for_user(message)
    deadline = time.monotonic() + VERIFY_WAIT_S
    tries = 0
    while time.monotonic() < deadline and tries < 25:
        await asyncio.sleep(VERIFY_POLL_S)
        tries += 1
        try:
            await page.reload(wait_until="domcontentloaded")
            await asyncio.sleep(3)
            if not await on_account_step(page):
                db.set_account(key, email, "verified")
                return ""
            if await _visible(page, aid("signInSubmitButton")) or await _visible(page, aid("SignInWithEmailButton")):
                await _sign_in(page, email, password)
                if not await on_account_step(page):
                    db.set_account(key, email, "verified")
                    return ""
                if BAD_LOGIN.search(await _errors(page)):
                    return f"login: sign-in refused on {key} after verification: {await _errors(page)}"
        except Exception:  # noqa: BLE001  A reload during navigation; the next try reads the page again.
            continue
    return f"login: the email for {key} was not verified within {VERIFY_WAIT_S // 60} minutes"


async def fill_extras(page: Page, tell: Callable[[str], None]) -> None:
    """Widgets on Workday pages the generic engine does not handle: today's date on the disclosures signature."""
    try:
        icons = page.locator(aid("dateIcon"))
        for i in range(await icons.count()):
            icon = icons.nth(i)
            if not await icon.is_visible():
                continue
            field = page.locator(f'{aid("dateSectionMonth-input")}').nth(i)
            if await field.count() and (await field.input_value()).strip():
                continue
            await icon.click(timeout=4000, force=True)
            await asyncio.sleep(0.6)
            today = page.locator(aid("datePickerSelectedToday"))
            if await today.count():
                await today.first.click(timeout=4000, force=True)
                tell("  · Workday: signature date set to today")
                await asyncio.sleep(0.5)
    except Exception:  # noqa: BLE001  The generic check that follows reports a date still missing.
        pass


# ---- My Experience: work history, education, skills (from my_info.yaml / the profile) ------------------------------
# Read from Postman's live page (2026-12-06): panels are "<section>-<n>--<field>" ids, Add buttons are
# [data-automation-id="add-button"] inside [aria-labelledby="<Section>-section"], dates are Month/Year spinbuttons.
PANEL_FIELD = re.compile(r"^(workExperience|education|certification|language|website)s?-\d+--|^skills--")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
PRESENT = re.compile(r"^\s*(present|current|now|till date|ongoing)?\s*$", re.IGNORECASE)


def month_year(text: str) -> tuple[str, str] | None:
    """"June 2025", "06/2025", "01 June 2025", "2025-06" -> ("06", "2025"); a bare year -> ("", "2025")."""
    t = (text or "").strip().lower()
    year = re.search(r"\b(19|20)\d{2}\b", t)
    if not year:
        return None
    m = next((n for name, n in MONTHS.items() if re.search(rf"\b{name}", t)), None)
    if m is None:
        nums = [int(x) for x in re.findall(r"\b\d{1,2}\b", t.replace(year.group(0), " "))]
        m = next((x for x in reversed(nums) if 1 <= x <= 12), None)
    return (f"{m:02d}" if m else "", year.group(0))


async def on_experience_page(page: Page) -> bool:
    try:
        heads = " ".join(await page.locator("h2, h3").all_inner_texts())
    except Exception:  # noqa: BLE001
        return False
    on = "My Experience" in heads or await page.locator(aid("myExperiencePage")).count() > 0
    return on and await page.locator(aid("add-button")).count() > 0  # the Review page shows the heading too


def _by_id(page: Page, element_id: str):
    return page.locator(f'[id="{element_id}"]')


async def _panels(page: Page, section: str, first_field: str) -> list[str]:
    """The id prefixes of the section's entries ("workExperience-98"), in page order."""
    out: list[str] = []
    for one in first_field.split("|"):  # "school|schoolName|degree": tenants name the first field differently
        ids = await page.locator(f'[id^="{section}-"][id$="--{one}"]').evaluate_all("els => els.map(e => e.id)")
        out += [i[: -len(f"--{one}")] for i in ids if i[: -len(f"--{one}")] not in out]
    return out


EDU_FIELDS = "school|schoolName|degree"


def _degree_level(value: str, options: list[str]) -> str | None:
    """The one option naming the degree's level: "Bachelor's Diploma/Degree" for "Bachelor of Engineering"."""
    from jobforge.apply.answers import _norm

    level = re.sub(r"s$", "", (_norm(value).split() or [""])[0])
    if level not in ("bachelor", "master", "doctor", "associate", "diploma"):
        return None
    hits = [o for o in dict.fromkeys(options) if level in [re.sub(r"s$", "", w) for w in _norm(o).split()]]
    if len(hits) == 1:
        return hits[0]
    if hits:
        return None
    # Short codes (Toppan: "B.S.", "M.S."): your own degree's code first, else the science one for an engineering
    # degree (B.E./B.Tech is a Bachelor of Science in Engineering where only US codes exist).
    engineering = re.search(r"engineering|technology|tech\b", value, re.IGNORECASE)
    codes = {"bachelor": ["be", "btech", "bs", "bsc"] if engineering else ["ba", "bs"],
             "master": ["me", "mtech", "ms", "msc"] if engineering else ["ma", "ms"],
             "doctor": ["phd"], "associate": ["aa", "as"]}.get(level, [])
    compact = {re.sub(r"[^a-z]", "", o.lower()): o for o in options}
    return next((compact[c] for c in codes if c in compact), None)


async def _has_section(page: Page, heading: str) -> bool:
    """Whether the page has this section at all (Global Payments' My Experience has neither jobs nor education)."""
    heads = [h.strip().lower() for h in await page.locator("h2, h3, h4").all_inner_texts()]
    return heading.lower() in heads


async def _is_text_box(page: Page, element_id: str) -> bool:
    """A plain text box (typed into), not a search prompt (picked from a list)."""
    box = _by_id(page, element_id)
    return bool(await box.count()) and await box.first.evaluate(
        """e => e.tagName === 'TEXTAREA' || (e.tagName === 'INPUT' && e.getAttribute('data-automation-id') !== 'searchBox'
             && !e.closest('[data-automation-id="multiselectInputContainer"], [data-automation-id^="formField-"] [data-uxi-widget-type="selectinput"]')
             && !e.getAttribute('aria-haspopup'))""")


async def _add_panel(page: Page, section_label: str, section: str, first_field: str) -> str | None:
    before = await _panels(page, section, first_field)
    btn = page.locator(f'[aria-labelledby="{section_label}"] {aid("add-button")}')
    if not await btn.count():
        # Other tenants label sections differently ("Work-Experience-(Optional)-section", none at all): take the
        # Add button whose section heading names it.
        words = section_label.replace("-section", "").replace("-", " ").lower()
        found = await page.evaluate("""(words) => {
            const want = words.split(' ');
            for (const b of document.querySelectorAll('[data-automation-id="add-button"], button')) {
                if (!/^\\s*add( another)?\\s*$/i.test(b.innerText || '')) continue;
                let el = b.parentElement;
                for (let up = 0; el && up < 8; up++, el = el.parentElement) {
                    const lab = el.getAttribute('aria-labelledby');
                    const head = (lab && document.getElementById(lab)?.innerText)
                        || el.querySelector('h2,h3,h4,legend')?.innerText || '';
                    if (head.trim()) {
                        const t = head.toLowerCase();
                        if (want.every(w => t.includes(w))) { b.setAttribute('data-jf-add', words); return true; }
                        break;
                    }
                }
            }
            return false;
        }""", words)
        if not found:
            return None
        btn = page.locator(f'[data-jf-add="{words}"]')
    await _click_box(btn.first)
    for _ in range(10):
        await asyncio.sleep(0.5)
        now_ = await _panels(page, section, first_field)
        new = [p for p in now_ if p not in before]
        if new:
            return new[-1]
    return None


async def _set_text(page: Page, element_id: str, value: str) -> bool:
    box = _by_id(page, element_id)
    if not value or not await box.count():
        return False
    await box.first.fill(value, timeout=5000)
    await box.first.blur()
    return True


async def _set_date(page: Page, prefix: str, which: str, value: str) -> str:
    """Types month and year into Workday's spinbuttons; returns what the page then shows ("06/2025")."""
    my = month_year(value)
    if not my:
        return ""
    mm, yyyy = my
    month = _by_id(page, f"{prefix}--{which}-dateSectionMonth-input")
    year = _by_id(page, f"{prefix}--{which}-dateSectionYear-input")
    # The "MM/YYYY" display sits on top of the inputs and takes clicks: focus them instead, as Tab would.
    if mm and await month.count():
        await month.first.focus()
        await page.keyboard.type(mm, delay=80)
    if await year.count():
        await year.first.focus()
        await page.keyboard.type(yyyy, delay=80)
    await page.keyboard.press("Tab")
    await asyncio.sleep(0.3)
    shown = _by_id(page, f"hiddenDateValueId-{prefix}--{which}")
    return (await shown.inner_text()).replace("current value is", "").strip() if await shown.count() else ""


def _closest_containing(value: str, options: list[str], most_words: bool = False) -> str | None:
    """Of several results, the shortest that holds the whole value ("Computer Science" in "Computer Science and
    Engineering"), else the shortest holding all its words ("Computer and Information Science")."""
    from jobforge.apply.answers import _norm

    v = _norm(value)
    words = set(v.split())
    whole = [o for o in options if v and v in _norm(o)]
    if whole:
        return min(whole, key=len)
    every = [o for o in options if words and words <= set(_norm(o).split())]
    if every:
        return min(every, key=len)
    if not most_words:
        return None
    # The option sharing most of its words with the value ("Computer Science" for "Computer Science and
    # Engineering"), at least two real words.
    filler = {"and", "of", "the", "in", "for", "with"}
    best, best_score = None, 0.0
    for o in options:
        ow = set(_norm(o).split()) - filler
        shared = ow & (words - filler)
        # The option the value starts with wins a tie ("Computer Science" for "Computer Science and Engineering").
        score = len(shared) / len(ow) + (0.5 if _norm(value).startswith(_norm(o)) else 0)
        if len(shared) >= 2 and score > best_score:
            best, best_score = o, score
    return best


async def _prompt_pick(page: Page, element_id: str, value: str, most_words: bool = False) -> str:
    """A Workday search prompt (school, field of study, skills): search, take the matching result, else "Other"
    and type the real value (the user's rule). Returns what was done."""
    from jobforge.apply.answers import match_option
    from jobforge.apply.fill import other_fallback

    box = _by_id(page, element_id)
    if not value or not await box.count():
        return ""
    short = re.split(r"\s+(?:and|&)\s+", value)[0]  # "Computer Science and Engineering" -> also "Computer Science"
    first = value.split()[0] if value.split() else value  # some sites only search one word: "Computer"
    terms = [value, re.sub(r"[^\w\s]", " ", value).strip()] + ([short, first] if most_words else [])
    for term in dict.fromkeys(terms):
        await _click_box(box.first)
        await box.first.fill(term, timeout=4000)
        await page.keyboard.press("Enter")
        labels, nodes = await _wait_options(page, 5, term)
        real = [x for x in labels if x and not re.match(r"no items", x, re.IGNORECASE)]
        choice = match_option(value, real) or _closest_containing(value, real, most_words)
        if choice:
            await _click_box(nodes[labels.index(choice)])
            await asyncio.sleep(0.6)
            return f"chose {choice!r}"
    return await other_fallback(page.main_frame, value, search=box.first)


async def _tick_box(page: Page, element_id: str, want: bool) -> None:
    box = _by_id(page, element_id)
    if not await box.count() or await box.first.is_checked() == want:
        return
    label = page.locator(f'label[for="{element_id}"]')
    if await label.count() and await label.first.is_visible():
        await _click_box(label.first)
    else:
        await box.first.click(timeout=4000, force=True)
    await asyncio.sleep(0.5)


async def _click_box(loc) -> None:
    """Clicks a control after scrolling it to mid-screen: Workday's sticky Back/Save bar covers whatever the browser
    scrolls just into view at the bottom. If something still covers it, focus it instead (typing works the same)."""
    try:
        await loc.evaluate("e => e.scrollIntoView({block: 'center'})")
        await loc.click(timeout=3000)
    except Exception:  # noqa: BLE001
        await loc.focus()


async def _close_popups(page: Page) -> None:
    """Closes any open list or search result popup (it would cover the next control, or be read as its options)."""
    from jobforge.apply.fill import _visible_labels

    for attempt in range(5):
        labels, _ = await _visible_labels(page.main_frame)
        if not labels:
            return
        await page.keyboard.press("Escape")
        await asyncio.sleep(0.3)
        if attempt:  # a click on empty page margin closes what Escape left open
            await page.mouse.click(8, 300)
        await asyncio.sleep(0.4)


async def _wait_options(page: Page, seconds: float = 4, term: str = "") -> tuple[list[str], list]:
    """The open list's options, once they have rendered (they arrive a moment after the click). With `term` (a
    search), only results for it count: the previous search's results can still be on screen for a moment."""
    from jobforge.apply.fill import _visible_labels

    word = (re.findall(r"\w+", term.lower()) or [""])[0]
    labels, nodes = [], []
    empty_since = None
    for n in range(int(max(seconds, 4) / 0.4)):
        await asyncio.sleep(0.4)
        labels, nodes = await _visible_labels(page.main_frame)
        real = [x for x in labels if x and not re.match(r"no items|loading", x, re.IGNORECASE)]
        if term and any(re.match(r"no items", x, re.IGNORECASE) for x in labels) and not real:
            # Workday shows "No Items." while the search is still running: only a lasting one is the answer.
            empty_since = n if empty_since is None else empty_since
            if (n - empty_since) * 0.4 >= 2.5:
                break
            continue
        empty_since = None
        if real and (not word or any(word in x.lower() for x in real)):
            break
    return labels, nodes


async def _picked(page: Page, prefix: str, field: str) -> str:
    """What a search prompt already holds (a saved draft), or ""."""
    pills = page.locator(f'[data-fkit-id="{prefix}--{field}"] {aid("selectedItem")}')
    return " | ".join(t.strip() for t in await pills.all_inner_texts()) if await pills.count() else ""


async def _unpick(page: Page, prefix: str, field: str) -> bool:
    """Removes a search prompt's choice: the pill's "x", else Delete on the pill."""
    where = f'[data-fkit-id="{prefix}--{field}"]'
    for attempt in range(3):
        if not await _picked(page, prefix, field):
            return True
        charm = page.locator(f'{where} {aid("selectedItem")} {aid("DELETE_charm")}')
        pill = page.locator(f'{where} {aid("selectedItem")}')
        if attempt == 0 and await charm.count():
            await _click_box(charm.first)  # the pill's "x"
        elif await pill.count():
            await pill.first.focus()  # "press delete to clear value", as its label says
            await page.keyboard.press("Delete")
        await asyncio.sleep(0.8)
    return not await _picked(page, prefix, field)


def _norm_in(a: str, b: str) -> bool:
    from jobforge.apply.answers import _norm

    return bool(_norm(a)) and _norm(a) in _norm(b)


def _same(a: str, b: str) -> bool:
    from jobforge.apply.answers import _norm

    return bool(_norm(a)) and _norm(a) == _norm(b)


async def fill_experience(page: Page, profile: dict, tell: Callable[[str], None]) -> list[dict]:
    """Adds the jobs, education and skills Workday's My Experience page is missing. Entries already there (a saved
    draft) are left alone. Returns a record per entry, for the review summary."""
    from jobforge.apply.answers import match_option
    from jobforge.apply.fill import other_fallback

    record: list[dict] = []

    def note(question: str, answer: str, result: str = "ok") -> None:
        record.append({"question": question, "answer": answer, "source": "profile", "inferred": False, "result": result})
        tell(f"  · {question[:45]:45} ← {answer[:60]}" + ("" if result == "ok" else f" ✗ {result}"))

    # Work experience
    existing = []
    for prefix in await _panels(page, "workExperience", "jobTitle"):
        t = await _by_id(page, f"{prefix}--jobTitle").input_value()
        c = await _by_id(page, f"{prefix}--companyName").input_value() if await _by_id(page, f"{prefix}--companyName").count() else ""
        existing.append((prefix, t, c))
    for job in profile.get("experience") or []:
        title, company = job.get("title", ""), job.get("company", "")
        if not title or not company:
            continue
        if any(_same(t, title) and _same(c, company) for _, t, c in existing):
            continue
        empty = next((p for p, t, c in existing if not t and not c), None)
        try:
            prefix = empty or await _add_panel(page, "Work-Experience-section", "workExperience", "jobTitle")
            if not prefix:
                if not await _has_section(page, "Work Experience"):
                    note("Work experience", "", "ok")  # this site doesn't ask for it
                    break
                note(f"Work experience: {title}", company, "no Add button")
                continue
            existing = [(p, t, c) for p, t, c in existing if p != prefix] + [(prefix, title, company)]
            await _set_text(page, f"{prefix}--jobTitle", title)
            await _set_text(page, f"{prefix}--companyName", company)
            await _set_text(page, f"{prefix}--location", job.get("location", ""))
            current = bool(PRESENT.match(job.get("end", "")))
            await _tick_box(page, f"{prefix}--currentlyWorkHere", current)
            start = await _set_date(page, prefix, "startDate", job.get("start", ""))
            end = "Present" if current else await _set_date(page, prefix, "endDate", job.get("end", ""))
            bad = (not start or "MM" in start) and job.get("start")
            note(f"Work experience: {title}", f"{company}, {start or '?'} – {end or '?'}", "start date not taken" if bad else "ok")
        except Exception as error:  # noqa: BLE001  The page check after this reports what is still missing.
            note(f"Work experience: {title}", company, f"failed: {str(error).splitlines()[0][:100]}")

    # Education: entry i of your info goes in panel i (added when missing); only boxes still empty are filled, so a
    # saved draft gets completed, not duplicated. Each box on its own: one that fails doesn't stop the others.
    have = await _panels(page, "education", EDU_FIELDS)
    for i, school in enumerate(profile.get("education") or []):
        name = school.get("school", "")
        prefix = have[i] if i < len(have) else await _add_panel(page, "Education-section", "education", EDU_FIELDS)
        if not prefix:
            if not await _has_section(page, "Education"):
                break  # this site doesn't ask for it
            note(f"Education: {name}", "", "no Add button")
            continue

        async def step(label: str, work) -> None:
            try:
                await _close_popups(page)
                done = await work()
                if done:
                    note(f"Education: {label}", done)
            except Exception as error:  # noqa: BLE001  The page check after this reports what is still missing.
                note(f"Education: {label}", "", f"failed: {str(error).splitlines()[0][:100]}")

        async def do_school() -> str:
            names = [name, *school.get("also_known_as", [])]
            if await _is_text_box(page, f"{prefix}--schoolName"):  # typed, not picked: the real name always fits
                box = _by_id(page, f"{prefix}--schoolName").first
                if _same(await box.input_value(), name):
                    return ""
                await _set_text(page, f"{prefix}--schoolName", name)
                return name
            if have_now := await _picked(page, prefix, "school"):
                if any(_same(have_now, n) or _norm_in(n, have_now) for n in names):
                    return ""
                # A school that isn't yours (left by an earlier failed attempt): never sent.
                if not await _unpick(page, prefix, "school"):
                    raise LookupError(f"the form holds {have_now!r}, which is not your school, and it can't be removed")
                note("Education: school", f"removed {have_now!r} (not your school)")
            for alias in names:
                try:
                    how = await _prompt_pick(page, f"{prefix}--school", alias)
                    return f"{name} ({how if alias == name else f'as {alias!r}: {how}'})"
                except ValueError:
                    continue
            box = _by_id(page, f"{prefix}--school")
            if await box.count() and await box.first.get_attribute("aria-required") != "true":
                await box.first.fill("")
                return f"{name}: not in this site's list (and no 'Other'); the box is optional, left empty"
            raise LookupError(f"{name!r} not in the list")

        async def do_degree() -> str:
            deg = _by_id(page, f"{prefix}--degree")
            if not school.get("degree") or not await deg.count() or \
                    not re.match(r"select", (await deg.inner_text()).strip(), re.IGNORECASE):
                return ""
            await _click_box(deg.first)
            labels, nodes = await _wait_options(page)
            real = [x for x in labels if not x.lower().startswith("select")]
            choice = match_option(school["degree"], real) or _degree_level(school["degree"], real)
            if choice:
                await _click_box(nodes[labels.index(choice)])
                return f"{school['degree']} → {choice}"
            return f"{school['degree']} ({await other_fallback(page.main_frame, school['degree'])})"

        async def do_field() -> str:
            if not school.get("field"):
                return ""
            if await _is_text_box(page, f"{prefix}--fieldOfStudy"):
                box = _by_id(page, f"{prefix}--fieldOfStudy").first
                if (await box.input_value()).strip():
                    return ""
                await _set_text(page, f"{prefix}--fieldOfStudy", school["field"])
                return school["field"]
            if have_now := await _picked(page, prefix, "fieldOfStudy"):
                if _closest_containing(school["field"], [have_now]) or _same(have_now, school["field"]):
                    return ""
                await _unpick(page, prefix, "fieldOfStudy")
                note("Education: field of study", f"removed {have_now!r} (not your field)")
            return f"{school['field']} ({await _prompt_pick(page, f'{prefix}--fieldOfStudy', school['field'], True)})"

        async def do_grade() -> str:
            box = _by_id(page, f"{prefix}--gradeAverage")
            if not school.get("grade") or not await box.count() or (await box.input_value()).strip():
                return ""
            grade = re.sub(r"^(cgpa|gpa|grade)\s*[:\-]?\s*", "", school["grade"], flags=re.IGNORECASE)
            await _set_text(page, f"{prefix}--gradeAverage", grade)
            return grade

        async def do_years() -> str:
            shown = []
            for which, key in (("firstYearAttended", "start"), ("lastYearAttended", "end")):
                year = _by_id(page, f"{prefix}--{which}-dateSectionYear-input")
                if school.get(key) and await year.count() and not (await year.input_value()).strip():
                    shown.append(await _set_date(page, prefix, which, school[key]) or "?")
            return " – ".join(shown)

        await step("school", do_school)
        await step("degree", do_degree)
        await step("field of study", do_field)
        await step("grade", do_grade)
        await step("years", do_years)
    for r in record:
        if r["question"] == "Education: school" and "not in the list" in r["result"]:
            r["answer"] = r["result"].removeprefix("failed: ")
            r["result"] = "not in the list"

    await _close_popups(page)
    # Skills: only exact matches from Workday's list (a near match would claim a skill you didn't list)
    skills_box = page.locator('[id="skills--skills"], [data-automation-id="formField-skills"] input').first
    if profile.get("skills") and await skills_box.count():

        present = " | ".join(await page.locator(f'[data-automation-id="formField-skills"] {aid("selectedItem")}').all_inner_texts()).lower()
        added, skipped = [], []
        for skill in profile["skills"][:15]:
            if skill.lower() in present:
                continue
            try:
                await _close_popups(page)
                await _click_box(skills_box)
                await skills_box.fill(skill, timeout=4000)
                await page.keyboard.press("Enter")
                labels, nodes = await _wait_options(page, 5, skill)
                hit = next((i for i, x in enumerate(labels) if _same(x, skill)), None)
                if hit is None:  # "Structured Query Language (SQL)" is SQL
                    hit = next((i for i, x in enumerate(labels)
                                if (m := re.search(r"\(([^)]+)\)\s*$", x)) and _same(m.group(1), skill)), None)
                if hit is None:  # "MongoDB (Platform)", "Hibernate ORM": the same skill with a qualifier
                    bare = [re.sub(r"\s*\([^)]*\)\s*$|\s+(orm|framework|platform|database)$", "", x, flags=re.IGNORECASE)
                            for x in labels]
                    hit = next((i for i, x in enumerate(bare) if _same(x, skill)), None)
                if hit is None:
                    skipped.append(skill)
                    await page.keyboard.press("Escape")
                    continue
                await _click_box(nodes[hit])
                added.append(skill)
                await asyncio.sleep(0.5)
            except Exception as error:  # noqa: BLE001
                skipped.append(f"{skill} [{type(error).__name__}: {str(error).splitlines()[0][:60]}]")
        await skills_box.fill("")
        await page.keyboard.press("Escape")
        if added or skipped:
            note("Skills", ", ".join(added) + (f" (not in Workday's list: {', '.join(skipped)})" if skipped else ""))

    # The same resume uploaded twice (a draft plus this run): keep one.
    dups = page.locator(f'{aid("delete-file")}')
    labels = [await dups.nth(i).get_attribute("aria-label") or "" for i in range(await dups.count())]
    for i in range(len(labels) - 1, -1, -1):
        if labels[i] and labels.count(labels[i]) > 1 and labels[:i].count(labels[i]) >= 1:
            before = await dups.count()
            await _close_popups(page)
            await _click_box(dups.nth(i))
            gone = False
            for _ in range(12):  # Workday removes it after a round trip to the server
                await asyncio.sleep(0.5)
                if await dups.count() < before:
                    gone = True
                    break
            note("Resume", f"removed a duplicate {labels[i].removeprefix('Delete ')}", "ok" if gone else "duplicate still there")
            labels[i] = ""
    return record


# ---- the adapter the flow uses ------------------------------------------------------------------------------------
from jobforge.apply.platforms.base import AccountContext, Platform


class WorkdayPlatform(Platform):
    name = "workday"
    hosts = HOSTS
    has_accounts = True  # its markers are checked on any host: some companies serve Workday on their own domain

    async def on_account_step(self, page: Page, wait: float = 0) -> bool:
        return await on_account_step(page, wait)

    async def account_step(self, page: Page, ctx: AccountContext) -> str:
        return await account_step(page, ctx.db, ctx.email, ctx.password, ctx.allow_create, ctx.tell,
                                  ctx.wait_for_user, ctx.mailbox)

    async def before_fill(self, page: Page, tell: Callable[[str], None]) -> None:
        await fill_extras(page, tell)

    async def on_sections_page(self, page: Page) -> bool:
        return await on_experience_page(page)

    async def fill_sections(self, page: Page, profile: dict, tell: Callable[[str], None]) -> list[dict]:
        return await fill_experience(page, profile, tell)

    def owns_field(self, field_id: str) -> bool:
        return bool(PANEL_FIELD.match(field_id or ""))

    def still_loading(self, has_next_button: bool) -> bool:
        return has_next_button  # Workday shows the step's buttons before its fields (a saved draft loads slowly)

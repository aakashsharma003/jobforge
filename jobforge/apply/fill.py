"""Putting an answer into a field: one handler per kind of field, all code, no model."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from pathlib import Path

from jobforge.apply.answers import PREFERRED_SOURCE, _norm, match_option
from jobforge.apply.fields import OPTION_SELECTOR, Field
from jobforge.apply.page import Browser


async def _center(loc) -> None:
    """Scrolls a control to mid-screen: sticky headers/footers (Workday's Back/Save bar) cover the screen's edges."""
    try:
        await loc.evaluate("e => e.scrollIntoView({block: 'center', inline: 'nearest'})")
    except Exception:  # noqa: BLE001
        pass


async def _pick_visible_option(browser: Browser, frame, value: str) -> bool:
    opts = frame.locator(OPTION_SELECTOR)
    labels, nodes = [], []
    for j in range(min(await opts.count(), 100)):
        o = opts.nth(j)
        if await o.is_visible():
            labels.append(re.sub(r"\s+", " ", (await o.inner_text()).strip()))
            nodes.append(o)
    choice = match_option(value, labels)
    if choice is None:
        return False
    await _center(nodes[labels.index(choice)])
    await nodes[labels.index(choice)].click(timeout=4000)
    await asyncio.sleep(0.4)
    return True


async def _scroll_find(browser: Browser, frame, value: str) -> bool:
    """A long list renders only the rows in view: scrolls the open list from the top, a page at a time, to find it."""
    scroll = """(step) => { const l = [...document.querySelectorAll('[role="listbox"]')].filter(e => e.offsetParent)
        .find(e => e.scrollHeight > e.clientHeight + 5)
        || [...document.querySelectorAll('[role="listbox"] *')].find(e => e.offsetParent && e.scrollHeight > e.clientHeight + 5);
      if (!l) return false;
      if (step === 0) { l.scrollTop = 0; return true; }
      const before = l.scrollTop; l.scrollTop += l.clientHeight * 0.8; return l.scrollTop > before; }"""
    if not await frame.evaluate(scroll, 0):
        return False
    for _ in range(60):
        await asyncio.sleep(0.25)
        if await _pick_visible_option(browser, frame, value):
            return True
        if not await frame.evaluate(scroll, 1):
            return False
    return False


OTHER = re.compile(r"^\s*(others?\b.{0,30}|not (listed|found|in list)|.{0,20}\bnot (listed|found)\b.{0,20}|"
                   r"(my )?\w+ (is )?not (in|on) (the )?list.{0,20}|none|none of the above|not applicable)\s*$",
                   re.IGNORECASE)
# What to search for in a search box when the value isn't there (the user's list, 2026-12-06).
OTHER_SEARCHES = ("Other", "Others", "Not Listed", "Not Found", "None")
MARK_INPUTS = """() => document.querySelectorAll('input,textarea').forEach(e => e.setAttribute('data-jf-seen', '1'))"""
NEW_INPUTS = """() => [...document.querySelectorAll('input:not([data-jf-seen]),textarea:not([data-jf-seen])')]
  .filter(e => e.offsetParent && !e.value && !['hidden','checkbox','radio','file','button','submit'].includes(e.type))
  .map((e, i) => { e.setAttribute('data-jf-new', String(i)); return i; })"""


async def _visible_labels(frame) -> tuple[list[str], list]:
    opts = frame.locator(OPTION_SELECTOR)
    labels, nodes = [], []
    for j in range(min(await opts.count(), 100)):
        o = opts.nth(j)
        try:  # the list can change while it is read: a row that went away is skipped, not waited for
            # Workday's chosen-item pills (role=option too) are not options of the open list.
            if await o.is_visible() and not await o.evaluate(
                    "e => !!e.closest('[data-automation-id=\"selectedItem\"],[data-automation-id=\"selectedItemList\"],"
                    "[data-automation-id=\"multiselectInputContainer\"]')"):
                labels.append(re.sub(r"\s+", " ", (await o.inner_text(timeout=1000)).strip()))
                nodes.append(o)
        except Exception:  # noqa: BLE001
            continue
    return labels, nodes


async def other_fallback(frame, value: str, search=None) -> str:
    """The value is not in the list: choose "Other" (searching for it if the list is a search box), then type the
    real value into the text box that appears. Returns a note for the record; raises when there is no "Other"."""
    page = frame.page
    await frame.evaluate(MARK_INPUTS)
    labels, nodes = await _visible_labels(frame)
    hit = next((i for i, x in enumerate(labels) if OTHER.match(x)), None)
    if hit is None and search is not None:
        for term in OTHER_SEARCHES:
            try:
                await search.fill(term, timeout=3000)
            except Exception:  # noqa: BLE001
                await page.keyboard.type(term, delay=30)
            await page.keyboard.press("Enter")
            await asyncio.sleep(1.5)
            labels, nodes = await _visible_labels(frame)
            hit = next((i for i, x in enumerate(labels) if OTHER.match(x)), None)
            if hit is not None:
                break
    if hit is None:
        await page.keyboard.press("Escape")
        raise ValueError(f"{value!r} is not in the list, and the list has no 'Other'")
    chosen = labels[hit]
    await nodes[hit].evaluate("e => e.scrollIntoView({block: 'center'})")
    await nodes[hit].click(timeout=4000)
    await asyncio.sleep(1.2)
    new = await frame.evaluate(NEW_INPUTS)
    if len(new) == 1:
        box = frame.locator('[data-jf-new="0"]')
        await box.fill(value, timeout=4000)
        await box.blur()
        return f"chose {chosen!r}, typed the name"
    return f"chose {chosen!r}" + ("" if not new else f" ({len(new)} new boxes, none filled)")


async def _tick(t) -> None:
    """A radio or checkbox: its label takes the click, as a person gives it; styled inputs are often invisible."""
    input_id = await t.locator.get_attribute("id")
    label = t.frame.locator(f'label[for="{input_id}"]') if input_id else None
    try:
        if label is not None and await label.count() and await label.first.is_visible():
            await _center(label.first)
            await label.first.click(timeout=4000)
        else:
            await _center(t.locator)
            try:
                await t.locator.check(timeout=4000)
            except Exception:  # noqa: BLE001  A custom control: the click is what the page listens to.
                await t.locator.click(timeout=4000, force=True)
    except Exception:  # noqa: BLE001  Covered by a sticky bar or overlay: click it where it is, without hit-testing.
        await t.locator.evaluate("e => e.click()")
    await asyncio.sleep(0.3)
    if await t.locator.get_attribute("type") in ("radio", "checkbox") and not await t.locator.is_checked():
        await t.locator.evaluate("e => e.click()")
        await asyncio.sleep(0.3)


async def _sub_list_pick(frame, value: str) -> bool:
    opts = frame.locator(OPTION_SELECTOR)
    rows = [opts.nth(j) for j in range(min(await opts.count(), 60))]
    rows = [r for r in rows if await r.is_visible()]
    if not rows:
        return False
    labels = [re.sub(r"\s+", " ", (await r.inner_text()).strip()) for r in rows]
    choice = match_option(value, labels) or next((x for x in labels if PREFERRED_SOURCE.search(x)), None)
    await rows[labels.index(choice) if choice else 0].click(timeout=4000)
    return True


async def fill(browser: Browser, f: Field, value: str, resume: str) -> str | None:
    """Raises when the field could not take the value. Returns a note when it took it another way ("Other")."""
    if f.kind == "file":
        name = Path(resume).name  # C:\\…\\resume.pdf on Windows too
        if name in await browser.page.inner_text("body"):  # a saved draft already holds it: no second copy
            return "already uploaded"
        await browser.upload(f.ref, resume)
        return None
    if f.kind in ("radio", "checkboxes"):
        wanted = [v.strip() for v in value.split(";")] if f.kind == "checkboxes" else [value]
        for want in wanted:
            opt = next((o for o in f.options if o["label"] == want), None)
            if not opt:
                raise ValueError(f"no option {want!r}")
            t = await browser.resolve(opt["ref"])
            await _tick(t)
        return
    t = await browser.resolve(f.ref)
    if f.kind == "checkbox":
        want = value == "checked"
        if await t.locator.is_checked() != want:
            await _tick(t)
        return
    if f.kind == "select":
        await t.locator.select_option(label=value, timeout=5000)
        return
    if f.kind == "listbox":
        await _center(t.locator)
        try:
            await t.locator.click(timeout=5000)
        except Exception:  # noqa: BLE001
            await t.locator.evaluate("e => e.click()")
        await asyncio.sleep(0.8)
        if not await _pick_visible_option(browser, t.frame, value):
            # A long list shows only some rows: typing jumps to the answer (Workday lists, search pickers).
            plain = "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c))
            await t.frame.page.keyboard.type(plain[:12], delay=60)  # "Mahārāshtra" is typed as "Maharashtra"
            await asyncio.sleep(1.2)
            if not await _pick_visible_option(browser, t.frame, value) and not await _scroll_find(browser, t.frame, value):
                return await other_fallback(t.frame, value)
        # A row that opens a sub-list (Workday: "Job Board" > "LinkedIn"): take the matching row there, else the first.
        for _ in range(2):
            await asyncio.sleep(0.8)
            if not await _sub_list_pick(t.frame, value):
                break
        return
    if f.kind == "combobox":
        chosen = await t.locator.evaluate("""e => [...(e.closest('[data-automation-id^="formField"]') || e.parentElement)
            .querySelectorAll('[data-automation-id="selectedItem"]')].map(x => x.innerText.trim())""")
        if any(_norm(value) and _norm(value) in _norm(c) for c in chosen):
            return "already chosen"  # Workday pre-selects "India (+91)" as a chip
        await _center(t.locator)
        try:
            await t.locator.click(timeout=5000)
        except Exception:  # noqa: BLE001  Covered (a chip, a sticky bar): typing still goes to a focused box.
            await t.locator.focus()
        try:
            await t.locator.fill(value, timeout=4000)
        except Exception:  # noqa: BLE001
            await t.frame.page.keyboard.type(value, delay=20)
        await asyncio.sleep(1.2)  # suggestions load
        if not await _pick_visible_option(browser, t.frame, value):
            labels, _ = await _visible_labels(t.frame)
            if not labels:  # a free-text box with suggestions it doesn't insist on: the typed value stays
                await t.locator.blur()
                return None
            return await other_fallback(t.frame, value, search=t.locator)  # never an unrelated suggestion
        await asyncio.sleep(0.4)
        return
    if f.kind == "date" and not re.match(r"\d{4}-\d{2}-\d{2}$", value):
        raise ValueError("a date field needs YYYY-MM-DD")
    await _center(t.locator)
    info = await browser.describe(t)
    if info["editable"]:
        await t.locator.click(timeout=4000)
        await t.frame.page.keyboard.type(value, delay=5)
    else:
        await t.locator.fill(value, timeout=6000)
        await t.locator.blur()  # many forms validate on blur

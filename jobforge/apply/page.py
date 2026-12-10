"""The browser as the agent sees it: a compact list of a page's fields and controls, and the actions on them.

Each interactive element gets a ref such as `f0-12` (frame 0, element 12), written into the page as a `data-jf`
attribute, so an action finds exactly the element the model read. A CSS selector works too, as the site guides use them.

Safety is enforced here, not only asked of the model: nothing the model calls can click a final submit control,
press Enter where it would send a form, or run script that clicks or submits. Only the code sends an application.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from playwright.async_api import Frame, Locator, Page

SNAPSHOT_JS = r"""
(prefix) => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const visible = el => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0';
  };
  const byId = id => document.getElementById(id);
  const labelOf = el => {
    let t = el.getAttribute('aria-label') || '';
    const lb = el.getAttribute('aria-labelledby');
    if (!t && lb) t = lb.split(/\s+/).map(id => byId(id)?.innerText || '').join(' ');
    if (!t && el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) t = l.innerText; }
    if (!t) {  // a label wrapping the field: its own text, without the field's (a select's options)
      const l = el.closest('label');
      if (l) { const c = l.cloneNode(true); c.querySelectorAll('select,textarea,input').forEach(x => x.remove()); t = c.textContent; }
    }
    if (!t && ['BUTTON', 'A'].includes(el.tagName)) t = el.innerText || el.value;
    if (!t && el.tagName === 'INPUT' && ['submit', 'button'].includes(el.type)) t = el.value;
    if (!t) t = el.getAttribute('placeholder') || el.getAttribute('title') || '';
    if (!t) {  // text just before the field, as many custom forms lay it out
      let p = el.parentElement;
      for (let i = 0; i < 3 && p && !t; i++, p = p.parentElement) {
        const own = clean(p.innerText).replace(clean(el.innerText || ''), '');
        if (own && own.length < 200) t = own;
      }
    }
    if (!t) t = el.getAttribute('name') || '';
    return clean(t).slice(0, 160);
  };
  const groupOf = el => {
    const fs = el.closest('fieldset'); const lg = fs && fs.querySelector('legend');
    if (lg) return clean(lg.innerText).slice(0, 200);
    const rg = el.closest('[role=radiogroup],[role=group]');
    if (rg) return labelOf(rg);
    return '';
  };
  document.querySelectorAll('[data-jf]').forEach(e => e.removeAttribute('data-jf'));
  const SEL = 'input:not([type=hidden]), select, textarea, button, a[href], [role=button], [role=combobox], ' +
              '[role=option], [role=checkbox], [role=radio], [role=switch], [role=textbox], [contenteditable=true]';
  const KEEP_LINK = /apply|next|continue|submit|sign ?in|log ?in|register|create account|upload|resume|cv|start|accept|agree/i;
  const lines = []; let n = 0;
  for (const el of document.querySelectorAll(SEL)) {
    const type = (el.getAttribute('type') || '').toLowerCase();
    const isFile = el.tagName === 'INPUT' && type === 'file';
    if (!isFile && !visible(el)) continue;
    const role = el.getAttribute('role') || '';
    const label = labelOf(el);
    if (el.tagName === 'A' && !KEEP_LINK.test(label)) continue;
    const ref = prefix + (n++);
    el.setAttribute('data-jf', ref);
    let kind = el.tagName.toLowerCase();
    if (kind === 'input') kind = type || 'text';
    if (role) kind = role;
    const req = el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(label);
    let line = `[${ref}] ${kind} "${label}"`;
    if (req) line += ' required';
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') line += ' disabled';
    if (['radio', 'checkbox', 'switch'].includes(kind)) {
      const g = groupOf(el); if (g) line += ` group="${g}"`;
      const on = el.checked ?? (el.getAttribute('aria-checked') === 'true');
      line += on ? ' checked' : ' unchecked';
    } else if (el.tagName === 'SELECT') {
      const opts = [...el.options].map(o => clean(o.text)).filter(Boolean);
      line += ` selected="${clean(el.selectedOptions[0]?.text || '')}" options=[${opts.slice(0, 40).join(' | ')}${opts.length > 40 ? ' | …' : ''}]`;
    } else if (isFile) {
      line += el.files && el.files.length ? ` file="${el.files[0].name}"` : ' (empty)';
      if (!visible(el)) line += ' hidden';
    } else if (['INPUT', 'TEXTAREA'].includes(el.tagName) || role === 'combobox' || role === 'textbox' || el.isContentEditable) {
      const v = type === 'password' ? (el.value ? '••••' : '') : clean(el.value ?? el.innerText).slice(0, 120);
      line += ` value="${v}"`;
      if (role === 'combobox' || el.getAttribute('aria-autocomplete')) line += ` expanded=${el.getAttribute('aria-expanded') || 'false'}`;
    }
    if (el.getAttribute('aria-invalid') === 'true') line += ' INVALID';
    lines.push(line);
    if (n >= 300) { lines.push('… more elements not listed'); break; }
  }
  const errors = [...document.querySelectorAll('[role=alert], [aria-live=assertive], .error, .errors, .field-error, [class*="error-message"], [id$="-error"]')]
    .filter(visible).map(e => clean(e.innerText)).filter(Boolean).slice(0, 15);
  const heading = clean((document.querySelector('h1') || {}).innerText || '').slice(0, 150);
  return { lines, errors, heading, text: clean(document.body ? document.body.innerText : '').slice(0, 1500) };
}
"""

REF = re.compile(r"^f(\d+)-(\d+)$")
# Controls that send an application. The model never clicks these; the code does, once you say yes.
SUBMIT_TEXT = re.compile(
    r"\bsubmit\b|send (my |your )?application|complete (my |your )?application|finish (my |your )?application|"
    r"confirm and (send|apply)|review and submit",
    re.IGNORECASE,
)
# Script the model may run only to read the page.
# Controls that create an account or sign in somewhere: a real action in the candidate's name.
ACCOUNT_TEXT = re.compile(
    r"create (an )?account|sign ?up|register|verify (my )?(email|account)|"
    r"(sign|log) ?in with|continue with (google|linkedin|apple|facebook|indeed|microsoft)|apply with (linkedin|indeed|google)",
    re.IGNORECASE,
)
UNSAFE_JS = re.compile(r"\.(click|submit|requestSubmit|dispatchEvent)\s*\(|location\s*(\.href)?\s*=|\bfetch\s*\(|XMLHttpRequest|\.send\s*\(", re.IGNORECASE)


# The visible control that opens a hidden file box: in the box's own field, never a "Paste resume" alternative.
FIND_TRIGGER = """el => {
  document.querySelectorAll('[data-jf-trigger]').forEach(e => e.removeAttribute('data-jf-trigger'));
  const seen = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
                      return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const rx = /attach|upload|choose|browse|select (a )?file|add (a )?(file|resume|cv)|drop|^\\s*(resume|cv)\\s*$/i;
  let p = el.parentElement;
  for (let i = 0; i < 4 && p && p !== document.body; i++, p = p.parentElement) {
    const hit = [...p.querySelectorAll('button, a, [role=button], label, span[tabindex]')]
      .find(c => seen(c) && rx.test(c.innerText || c.getAttribute('aria-label') || '') && !/paste|linkedin|google|dropbox|drive|indeed/i.test(c.innerText || ''));
    if (hit) { hit.setAttribute('data-jf-trigger', '1'); return true; }
  }
  return false;
}"""


async def _holds_file(t) -> bool:
    try:
        return bool(await t.locator.evaluate("e => !!(e.files && e.files.length)", timeout=2000))
    except Exception:  # noqa: BLE001  Replaced by the site after the upload: the page text decides.
        return False


class ActionError(Exception):
    """An action that did not happen; its message goes back to the model."""


@dataclass
class Target:
    frame: Frame
    locator: Locator
    ref: str


class Browser:
    """One page of a persistent browser context, followed into the new tabs that an "Apply" link may open."""

    def __init__(self, page: Page, no_accounts: bool = True):
        self.page = page
        self.no_accounts = no_accounts
        page.context.on("page", self._new_tab)

    def _new_tab(self, page: Page) -> None:
        self.page = page

    def frames(self) -> list[Frame]:
        return [f for f in self.page.frames if not f.is_detached()]

    async def snapshot(self) -> str:
        parts = [f"URL: {self.page.url}", f"Title: {await self.page.title()}"]
        all_errors: list[str] = []
        for i, frame in enumerate(self.frames()):
            try:
                data: dict[str, Any] = await frame.evaluate(SNAPSHOT_JS, f"f{i}-")
            except Exception:  # noqa: BLE001  A frame that went away or forbids script is skipped.
                continue
            if not data["lines"] and i > 0:
                continue
            if i == 0 and data["heading"]:
                parts.append(f"Heading: {data['heading']}")
            if i > 0:
                parts.append(f"--- frame f{i} ({frame.url[:120]})")
            parts.extend(data["lines"])
            all_errors.extend(data["errors"])
            if i == 0:
                parts.append(f"Page text (start): {data['text']}")
        if all_errors:
            parts.append("Errors shown on the page: " + " || ".join(dict.fromkeys(all_errors)))
        return "\n".join(parts)

    async def resolve(self, target: str) -> Target:
        target = (target or "").strip()
        m = REF.match(target)
        if m:
            frames = self.frames()
            idx = int(m.group(1))
            if idx >= len(frames):
                raise ActionError(f"{target} is from an old snapshot: call browser_snapshot again")
            loc = frames[idx].locator(f'[data-jf="{target}"]')
            if await loc.count() == 0:
                raise ActionError(f"{target} is not on the page any more: call browser_snapshot again")
            return Target(frames[idx], loc.first, target)
        for frame in self.frames():  # a CSS selector, as the site guides give them
            try:
                loc = frame.locator(target)
                if await loc.count():
                    return Target(frame, loc.first, target)
            except Exception:  # noqa: BLE001
                continue
        raise ActionError(f"nothing on the page matches {target!r}")

    async def describe(self, t: Target) -> dict[str, str]:
        return await t.locator.evaluate(
            """el => ({tag: el.tagName, type: (el.getAttribute('type')||'').toLowerCase(), role: el.getAttribute('role')||'',
                       text: (el.innerText || el.value || el.getAttribute('aria-label') || '').replace(/\\s+/g,' ').trim().slice(0,120),
                       editable: el.isContentEditable})"""
        )

    async def is_submit(self, t: Target) -> bool:
        info = await self.describe(t)
        return bool(SUBMIT_TEXT.search(info["text"])) or (
            info["type"] == "submit" and not re.search(r"next|continue|save|search|upload|add|apply$", info["text"], re.IGNORECASE)
        )

    # ---- actions the model may take ---------------------------------------------------------------------------
    async def click(self, target: str) -> str:
        t = await self.resolve(target)
        if await self.is_submit(t):
            raise ActionError(
                "that control sends the application, and only the app may press it. If every required field is "
                "filled, call finish_form with status ready and this control as submit_target."
            )
        if self.no_accounts and ACCOUNT_TEXT.search((await self.describe(t))["text"]):
            raise ActionError("making an account or signing in through another service is not allowed here: "
                              "finish_form with status blocked and blocked_by login")
        before = self.page.url
        await t.locator.click(timeout=8000)
        await self.settle()
        after = self.page.url
        return f"clicked {target}" + (f"; the page moved to {after}" if after != before else "")

    async def type(self, target: str, text: str) -> str:
        t = await self.resolve(target)
        if self.no_accounts and (await t.locator.get_attribute("type") or "").lower() == "password":
            # Accounts are made by code only (one stored password, your permission): never by the model.
            raise ActionError("this is an account (password) step, which the app handles, not you: finish_form with "
                              "status blocked and blocked_by login")
        info = await self.describe(t)
        if info["editable"]:
            await t.locator.click(timeout=5000)
            await t.frame.page.keyboard.type(text, delay=5)
        else:
            await t.locator.fill(text, timeout=8000)
        await asyncio.sleep(0.6)
        result = f"typed into {target}"
        if info["role"] == "combobox" or await t.locator.get_attribute("aria-autocomplete"):
            options = await self.visible_options()
            result += ". It is a list field: pick one of these with browser_click: " + (options or "(no options appeared)")
        return result

    async def visible_options(self) -> str:
        found = []
        for i, frame in enumerate(self.frames()):
            try:
                await frame.evaluate(SNAPSHOT_JS, f"f{i}-")  # refs for the options that just appeared
                opts = frame.locator('[role=option][data-jf], li[data-jf][id*="option"]')
                for j in range(min(await opts.count(), 25)):
                    o = opts.nth(j)
                    found.append(f"[{await o.get_attribute('data-jf')}] {(await o.inner_text()).strip()[:80]}")
            except Exception:  # noqa: BLE001
                continue
        return "; ".join(found)

    async def select_option(self, target: str, option: str) -> str:
        t = await self.resolve(target)
        info = await self.describe(t)
        if info["tag"] != "SELECT":
            raise ActionError(f"{target} is not a native <select>; click it to open its list, then click the option")
        for how in ({"label": option}, {"value": option}):
            try:
                await t.locator.select_option(**how, timeout=4000)
                return f"selected {option!r} in {target}"
            except Exception:  # noqa: BLE001
                continue
        labels = await t.locator.evaluate("el => [...el.options].map(o => o.text.trim())")
        match = next((x for x in labels if x and (option.lower() in x.lower() or x.lower() in option.lower())), None)
        if match:
            await t.locator.select_option(label=match, timeout=4000)
            return f"selected {match!r} in {target}"
        raise ActionError(f"{target} has no option {option!r}. Options: {' | '.join(labels[:40])}")

    async def check(self, target: str, checked: bool) -> str:
        t = await self.resolve(target)
        try:
            await t.locator.set_checked(checked, timeout=5000)
        except Exception:  # noqa: BLE001  A styled checkbox: the click is what the page listens to.
            await t.locator.click(timeout=5000, force=True)
        return f"{'checked' if checked else 'unchecked'} {target}"

    async def upload(self, target: str, path: str) -> str:
        t = await self.resolve(target)
        info = await self.describe(t)
        if info["tag"] == "INPUT" and info["type"] == "file":
            # A hidden file box behind the site's own "Attach resume" control: use that control, as a person would
            # (some uploaders take the file only through it), and fall back to the box itself.
            if not await t.locator.is_visible() and await t.locator.evaluate(FIND_TRIGGER):
                trigger = t.frame.locator('[data-jf-trigger="1"]').first
                try:
                    async with self.page.expect_file_chooser(timeout=5000) as chooser:
                        await trigger.click(timeout=5000)
                    await (await chooser.value).set_files(path)
                except Exception:  # noqa: BLE001  The click showed the box instead of a chooser.
                    await t.locator.set_input_files(path, timeout=8000)
            else:
                await t.locator.set_input_files(path, timeout=8000)
        else:  # a button that opens the file chooser
            async with self.page.expect_file_chooser(timeout=8000) as chooser:
                await t.locator.click(timeout=5000)
            await (await chooser.value).set_files(path)
        name = Path(path).name
        for _ in range(20):  # the site uploads in the background; done when it shows the file (Workday: up to ~10 s)
            await asyncio.sleep(1)
            body = await self.page.inner_text("body")
            if name in body or "successfully uploaded" in body.lower():
                return f"uploaded {name} to {target}"
            if info["type"] == "file" and await _holds_file(t):
                return f"uploaded {name} to {target}"
        if info["type"] == "file" and not await _holds_file(t):
            raise ActionError(f"the file did not stay in {target}: the page shows no file and the box is empty")
        return f"uploaded {name} to {target} (the page did not show the file name)"

    async def press_key(self, key: str) -> str:
        if key.lower() in ("enter", "return"):
            focused = await self.page.evaluate(
                "() => { const e = document.activeElement; return e ? (e.tagName + '|' + (e.getAttribute('role')||'') + '|' +"
                " (e.getAttribute('aria-autocomplete')||'')) : '' }"
            )
            tag, role, auto = (focused.split("|") + ["", "", ""])[:3]
            if tag != "TEXTAREA" and role not in ("combobox", "listbox", "option") and not auto:
                raise ActionError("Enter here could send the form, so it is not pressed. Click the option or button instead.")
        await self.page.keyboard.press(key)
        await asyncio.sleep(0.4)
        return f"pressed {key}"

    async def scroll(self, direction: str) -> str:
        await self.page.mouse.wheel(0, 700 if direction != "up" else -700)
        await asyncio.sleep(0.3)
        return f"scrolled {direction}"

    async def read_text(self) -> str:
        texts = []
        for frame in self.frames():
            try:
                texts.append(await frame.evaluate("() => document.body ? document.body.innerText : ''"))
            except Exception:  # noqa: BLE001
                continue
        return re.sub(r"\n\s*\n+", "\n", "\n".join(texts))[:8000]

    async def evaluate(self, expression: str) -> str:
        if UNSAFE_JS.search(expression):
            raise ActionError("script may only read the page, never click, submit, navigate or send requests")
        value = await self.page.evaluate(expression)
        return str(value)[:4000]

    async def settle(self) -> None:
        try:
            await self.page.wait_for_load_state("domcontentloaded", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(0.8)

    # ---- the send, by the code -------------------------------------------------------------------------------
    async def press_submit(self, target: str) -> None:
        t = await self.resolve(target)
        await t.locator.click(timeout=10000)

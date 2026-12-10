"""A form page as data: every field with its label, kind, options and state, and the page's buttons.

Read by code, so most fields can be answered and filled without asking a model anything. Each element carries the
same `data-jf` ref the browser actions use.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Any

from jobforge.apply.page import Browser

FIELDS_JS = r"""
(prefix) => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const visible = el => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const byId = id => document.getElementById(id);
  const ownText = node => { const c = node.cloneNode(true);
    c.querySelectorAll('select,textarea,input,button,[role=listbox],[role=option],ul,svg,script,style,noscript,object,template').forEach(x => x.remove());
    return clean(c.textContent); };
  const labelOf = el => {
    let t = el.getAttribute('aria-label') || '';
    const lb = el.getAttribute('aria-labelledby');
    if (lb) { const x = lb.split(/\s+/).map(id => byId(id) ? clean(byId(id).innerText) : '').filter(Boolean).join(' ');
              if (x && (!t || x.length > t.length)) t = x; }
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) t = ownText(l) || t; }
    if (!t) { const l = el.closest('label'); if (l) t = ownText(l); }
    if (!t) {  // the nearest container whose own text is short: how most custom forms lay out a question
      let p = el.parentElement;
      for (let i = 0; i < 4 && p && !t; i++, p = p.parentElement) { const own = ownText(p); if (own && own.length < 250) t = own; }
    }
    // A control named only by its placeholder ("Select One Required" on Workday questions): the question is the
    // fieldset's legend or the nearby text.
    if (t.trim() && /^\s*(select one|select|choose( one)?|--)?\s*(required)?\s*$/i.test(t)) {
      const fs = el.closest('fieldset'); const lg = fs && fs.querySelector('legend');
      let q = lg ? clean(lg.innerText) : '';
      let p = el.parentElement;
      for (let i = 0; i < 5 && p && !q; i++, p = p.parentElement) { const own = ownText(p); if (own && own.length < 250) q = own; }
      if (q) t = q;
    }
    if (!t) t = el.getAttribute('placeholder') || el.getAttribute('title') || el.getAttribute('name') || '';
    return clean(t).slice(0, 250);
  };
  const questionOf = el => {  // the question a radio or checkbox belongs to
    const fs = el.closest('fieldset'); const lg = fs && fs.querySelector('legend');
    if (lg) return clean(lg.innerText);
    const g = el.closest('[role=radiogroup],[role=group]');
    if (g) { const l = g.getAttribute('aria-label') || (g.getAttribute('aria-labelledby') || '').split(/\s+/)
               .map(id => byId(id) ? clean(byId(id).innerText) : '').join(' ');
             if (clean(l)) return clean(l); }
    let p = el.parentElement;  // a container holding several of them, with text of its own
    for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
      if (p.querySelectorAll('input[type=radio],input[type=checkbox],[role=radio]').length > 1) {
        const own = ownText(p); if (own) return own.slice(0, 250);
      }
    }
    return '';
  };
  // "Select…", "-- No answer --" (JazzHR, value "resumator_no_selection"), "Please choose": not an answer.
  const placeholder = o => o.value === '' || /no[_-]?selection|^(select|choose)$/i.test(o.value)
    || /^\s*(--|—|select\b|choose\b|please (select|choose)|no (answer|selection)|none selected|-+\s*$)/i.test(clean(o.text));
  const fileShown = el => {
    if (visible(el)) return true;
    let p = el.parentElement;
    for (let i = 0; i < 3 && p && p !== document.body; i++, p = p.parentElement) if (visible(p)) return true;
    const lab = el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
    return !!(lab && visible(lab));
  };
  const required = (el, label) => el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(label)
    || /\brequired\s*$/i.test(el.getAttribute('aria-label') || '')
    || /\*/.test(label.slice(-3));
  document.querySelectorAll('[data-jf]').forEach(e => e.removeAttribute('data-jf'));
  let n = 0; const ref = el => { const r = prefix + (n++); el.setAttribute('data-jf', r); return r; };
  const fields = [], groups = {}, buttons = [];
  for (const el of document.querySelectorAll('input, select, textarea, [role=combobox], [role=radio], [role=checkbox], button, a[href], [role=button]')) {
    const type = (el.getAttribute('type') || '').toLowerCase();
    const isFile = el.tagName === 'INPUT' && type === 'file';
    if (el.tagName === 'INPUT' && ['hidden', 'submit', 'button', 'image', 'reset'].includes(type)) {
      if (['submit', 'button'].includes(type) && visible(el)) buttons.push({ref: ref(el), text: clean(el.value), type});
      continue;
    }
    // A file input is often hidden on purpose behind a styled button ("Attach resume"); it counts when a nearby
    // container or its own label shows.
    if (isFile ? !fileShown(el) : !visible(el)) continue;
    const role = el.getAttribute('role') || '';
    const popup = el.getAttribute('aria-haspopup');
    const isListboxButton = (el.tagName === 'BUTTON' || role === 'button') && (popup === 'listbox' || popup === 'true' && /select/i.test(el.innerText));
    if ((el.tagName === 'BUTTON' || el.tagName === 'A' || role === 'button') && !isListboxButton) {
      const text = clean(el.innerText || el.getAttribute('aria-label') || el.value).slice(0, 80);
      if (text) buttons.push({ref: ref(el), text, type: type || el.tagName.toLowerCase()});
      continue;
    }
    // Honeypots: fields made for bots to fill (Workday's beecatcher "This input is for robots only").
    const trap = (el.getAttribute('data-automation-id') || '') + ' ' + (el.name || '') + ' ' + labelOf(el);
    if (/beecatcher|honeypot|robots? only|leave (this )?(field )?(empty|blank)|do not (fill|enter)/i.test(trap)) continue;
    if (el.getAttribute('aria-hidden') === 'true' || el.getAttribute('tabindex') === '-1' && !['checkbox','radio','file'].includes(type) && el.tagName === 'INPUT') continue;
    const r = ref(el);
    const base = {ref: r, label: '', kind: '', required: false, options: [], value: '', autocomplete: (el.getAttribute('autocomplete') || '').toLowerCase(),
                  name: el.getAttribute('name') || '', id: el.id || '', disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
                  invalid: el.getAttribute('aria-invalid') === 'true'};
    if (type === 'radio' || role === 'radio' || (type === 'checkbox' && el.name && document.querySelectorAll(`input[type=checkbox][name="${CSS.escape(el.name)}"]`).length > 1)) {
      const q = questionOf(el) || el.name || 'choice';
      const key = (type === 'checkbox' ? 'multi:' : 'radio:') + (el.name || q);
      const opt = {ref: r, label: labelOf(el), checked: el.checked ?? el.getAttribute('aria-checked') === 'true'};
      if (!groups[key]) {
        groups[key] = {...base, kind: type === 'checkbox' ? 'checkboxes' : 'radio', label: q, required: required(el, q), options: []};
        fields.push(groups[key]);
      }
      groups[key].options.push(opt);
      if (opt.checked) groups[key].value = groups[key].value ? groups[key].value + '; ' + opt.label : opt.label;
      if (required(el, '')) groups[key].required = true;
      continue;
    }
    const label = labelOf(el);
    base.label = label; base.required = required(el, label);
    if (isFile) { base.kind = 'file'; base.value = el.files && el.files.length ? el.files[0].name : ''; }
    else if (type === 'checkbox' || role === 'checkbox') { base.kind = 'checkbox'; base.value = (el.checked ?? el.getAttribute('aria-checked') === 'true') ? 'checked' : ''; }
    else if (el.tagName === 'SELECT') {
      base.kind = 'select';
      base.options = [...el.options].filter(o => !placeholder(o)).map(o => clean(o.text));
      const sel = el.selectedOptions[0]; base.value = sel && !placeholder(sel) ? clean(sel.text) : '';
    } else if (el.tagName === 'INPUT' && (el.getAttribute('data-uxi-widget-type') === 'selectinput' ||
               el.closest('[data-automation-id="multiselectInputContainer"],[data-uxi-widget-type="selectinput"]'))) {
      // Workday's prompt: a search box over a list (some rows open a sub-list); the choice shows as a pill.
      base.kind = 'listbox';
      const box = el.closest('[data-automation-id="multiselectInputContainer"]') || el.parentElement.parentElement || el.parentElement;
      base.value = [...box.querySelectorAll('[data-automation-id="selectedItem"], [data-automation-id="promptSelectionLabel"]')].map(x => clean(x.innerText)).filter(Boolean).join('; ');
    } else if (isListboxButton) { base.kind = 'listbox'; const v = clean(el.innerText); base.value = /^(select|choose|--)/i.test(v) ? '' : v; }
    else if (role === 'combobox' || el.getAttribute('aria-autocomplete') === 'list') { base.kind = 'combobox'; base.value = clean(el.value || el.innerText); }
    else if (el.tagName === 'TEXTAREA') { base.kind = 'textarea'; base.value = el.value; }
    else if (el.isContentEditable) { base.kind = 'textarea'; base.value = clean(el.innerText); }
    else { base.kind = type || 'text'; base.value = type === 'password' ? (el.value ? '••••' : '') : el.value; }
    fields.push(base);
  }
  const errors = [...document.querySelectorAll('[role=alert], [aria-live=assertive], .error, .errors, .field-error, [class*="error-message"], [id$="-error"], [data-automation-id*="error" i]')]
    .filter(visible).map(e => clean(e.innerText)).filter(Boolean);
  // A captcha puzzle (image grid, Arkose) needs a person; a checkbox ("I'm not a robot") is ticked at the end.
  const frames = [...document.querySelectorAll('iframe')].filter(f => f.getBoundingClientRect().height > 60 && visible(f));
  const captcha = frames.some(f => /recaptcha\/(api2|enterprise)\/bframe|hcaptcha\.com.*(challenge|frame=challenge)|arkoselabs|funcaptcha/.test(f.src || ''));
  const captchaBox = frames.some(f => /recaptcha\/(api2|enterprise)\/anchor|hcaptcha\.com.*frame=checkbox|challenges\.cloudflare/.test(f.src || ''));
  return {fields, buttons, errors: [...new Set(errors)].slice(0, 20), captcha, captchaBox,
          password: [...document.querySelectorAll('input[type=password]')].some(visible),
          heading: clean((document.querySelector('h1,h2') || {}).innerText || '').slice(0, 150),
          text: clean(document.body ? document.body.innerText : '').slice(0, 2000)};
}
"""

OPTION_SELECTOR = '[role=option], [data-automation-id="promptOption"], li[id*="option"]'


@dataclass
class Field:
    ref: str
    kind: str  # text email tel number url date password textarea select listbox combobox radio checkboxes checkbox file
    label: str
    required: bool
    options: list[Any] = field(default_factory=list)  # strings; for radio/checkboxes: {ref, label, checked}
    value: str = ""
    autocomplete: str = ""
    name: str = ""
    id: str = ""
    disabled: bool = False
    invalid: bool = False

    @property
    def option_labels(self) -> list[str]:
        return [o["label"] if isinstance(o, dict) else o for o in self.options]

    @property
    def empty(self) -> bool:
        return not str(self.value or "").strip()

    def describe(self) -> dict[str, Any]:
        """The field as the model reads it."""
        d: dict[str, Any] = {"ref": self.ref, "question": self.label, "kind": self.kind, "required": self.required}
        if self.option_labels:
            d["options"] = self.option_labels[:60]
        return d


@dataclass
class PageState:
    fields: list[Field]
    buttons: list[dict[str, str]]
    errors: list[str]
    captcha: bool
    password: bool
    heading: str
    text: str
    url: str
    captcha_box: bool = False  # an "I'm not a robot" checkbox, ticked once before sending

    def signature(self) -> str:
        return self.url.split("?")[0] + "|" + "|".join(f.label for f in self.fields)[:2000]


# A site's own controls, not questions: a search box, a language picker, a sort menu. Whole labels only: "Core
# Programming Languages - rate your proficiency" is a question.
FURNITURE = re.compile(r"^\W*(search\b.{0,30}|search jobs|keywords?|(select |choose |change )?(your |a )?(site )?language"
                       r"( selector| picker)?|sort( by)?\b.{0,20})\W*$", re.IGNORECASE)
NAME_NOISE = {"resumator", "value", "input", "field", "txt", "text", "applicant", "candidate", "form", "data",
              "question", "answer", "q", "id", "the", "of"}


def _hint(f: Field) -> str:
    """What a box is for, from its code names: "resumator-city-value" -> "city"."""
    for raw in (f.autocomplete, f.name, f.id):
        words = [w for w in re.split(r"[^a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", raw or "").lower())
                 if w and w not in NAME_NOISE and len(w) > 1]
        if words and len(" ".join(words)) <= 30:
            return " ".join(words)
    return ""


def _tell_apart(fields: list[Field]) -> None:
    """Several boxes with one label (an address split in four "Address*" boxes): each gets its own name, so each
    gets its own answer."""
    seen: dict[str, list[Field]] = {}
    for f in fields:
        if f.kind not in ("radio", "checkboxes", "checkbox", "file"):
            seen.setdefault(f.label, []).append(f)
    for label, same in seen.items():
        if len(same) < 2:
            continue
        hints = [_hint(f) for f in same]
        for i, (f, h) in enumerate(zip(same, hints, strict=True)):
            f.label = f"{h}: {label}" if h and hints.count(h) == 1 else f"{label} ({i + 1} of {len(same)})"


async def read_page(browser: Browser, discover_options: bool = True) -> PageState:
    fields: list[Field] = []
    buttons: list[dict[str, str]] = []
    errors: list[str] = []
    captcha = password = captcha_box = False
    heading = text = ""
    for i, frame in enumerate(browser.frames()):
        try:
            data: dict[str, Any] = await frame.evaluate(FIELDS_JS, f"f{i}-")
        except Exception:  # noqa: BLE001
            continue
        fields += [Field(**{k: v for k, v in f.items() if k in Field.__dataclass_fields__}) for f in data["fields"]]
        buttons += data["buttons"]
        errors += data["errors"]
        captcha |= data["captcha"]
        captcha_box |= data.get("captchaBox", False)
        password |= data["password"]
        if i == 0:
            heading, text = data["heading"], data["text"]
        elif not heading and data["heading"]:
            heading = data["heading"]
    # Drop page furniture: a lone search box or a language picker is not part of the application.
    fields = [f for f in fields if not FURNITURE.search(f.label)]
    fields = [f for f in fields if f.label.strip() or f.kind in ("file", "checkbox")]  # a nameless header menu
    _tell_apart(fields)
    state = PageState(fields, buttons, errors, captcha, password, heading, text, browser.page.url, captcha_box)
    if discover_options:
        for f in state.fields:
            if f.kind == "listbox" and not f.options and not f.disabled:
                f.options = await listbox_options(browser, f.ref)
    return state


async def listbox_options(browser: Browser, ref: str) -> list[str]:
    """A custom dropdown's options: open it, read them, close it. Code only, no model."""
    from jobforge.apply.fill import _center, _visible_labels

    try:
        t = await browser.resolve(ref)
        page = t.frame.page
        await page.keyboard.press("Escape")  # another list still open would be read as this one's options
        await asyncio.sleep(0.2)
        before = set((await _visible_labels(t.frame))[0])
        await _center(t.locator)
        await t.locator.click(timeout=4000)
        labels: list[str] = []
        for _ in range(8):  # the options arrive a moment after the click
            await asyncio.sleep(0.4)
            now = [x for x in (await _visible_labels(t.frame))[0] if x not in before]
            if now:
                labels = [x for x in now if not re.match(r"^(select one|select|--)$", x, re.IGNORECASE)]
                break
        await t.frame.page.keyboard.press("Escape")
        await asyncio.sleep(0.2)
        return labels
    except Exception:  # noqa: BLE001
        return []

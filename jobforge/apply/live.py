"""Live view: you see what JobForge is doing in the tab it works in, and your hands stay off that tab meanwhile.

- A glowing border marks the tab JobForge is working in.
- A status bar shows the phase ("Reading the page", "AI agent thinking") and the action in progress
  ("Typing into Email: you@example.com"), with a highlight on the element it is about to touch.
- A shield takes your mouse, keyboard and wheel while JobForge works. The bar's Pause button always works: pause,
  and the tab is yours until you press Resume. Where only you can act (review, a captcha puzzle), the bar says so.

How it stays complete: a guard wraps Playwright's own action methods (Locator, Keyboard, Mouse), so every click and
keystroke from any part of JobForge (fill engine, AI agent, Workday, Naukri) waits while paused, is shown, and
lifts the shield only while it runs. Pages that are not JobForge's (your own tabs) are untouched.

It never breaks an application: every overlay call is bounded in time and its failures are swallowed.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import functools
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext, Keyboard, Locator, Mouse, Page

log = logging.getLogger(__name__)

RENDERER = resources.files("jobforge.apply").joinpath("live_overlay.js").read_text(encoding="utf-8")
RENDER = "s => (window.__jfLive ? window.__jfLive.render(s) : false)"
DESCRIBE = """e => {
  const lab = (e.labels && e.labels[0] && e.labels[0].innerText) || '';
  const t = e.getAttribute('aria-label') || lab || e.getAttribute('placeholder') || e.innerText || e.value
            || e.getAttribute('title') || e.getAttribute('name') || '';
  return {text: String(t).replace(/\\s+/g, ' ').trim().slice(0, 60), secret: (e.type || '') === 'password'};
}"""
CALL_S = 2.0  # most time one overlay call may take
BINDING = "__jfSignal"

LOCATOR_VERBS = {
    "click": "Clicking", "dblclick": "Double-clicking", "tap": "Tapping", "hover": "Pointing at",
    "fill": "Typing into", "type": "Typing into", "press_sequentially": "Typing into", "clear": "Clearing",
    "press": "Pressing a key in", "check": "Ticking", "uncheck": "Unticking", "set_checked": "Setting",
    "select_option": "Choosing in", "set_input_files": "Uploading to", "focus": "Going to",
}
KEYBOARD_VERBS = {"type": "Typing", "press": "Pressing", "insert_text": "Typing"}
MOUSE_VERBS = {"click": "Clicking", "dblclick": "Double-clicking", "wheel": "Scrolling"}

_ACTIVE: LiveView | None = None
_INSIDE: contextvars.ContextVar[bool] = contextvars.ContextVar("jobforge_live_inside", default=False)
_ORIGINALS: dict[tuple[type, str], Callable[..., Awaitable[Any]]] = {}


@dataclass
class _Shown:
    on: bool = True
    phase: str = ""
    action: str = ""
    verb: str = ""
    box: dict[str, float] | None = None
    locked: bool = True
    acting: bool = False
    paused: bool = False
    turn: str = ""
    turnButton: str = ""  # read by the page script, hence the camel case
    hidden: bool = False


class LiveView:
    def __init__(self, ctx: BrowserContext, dwell_ms: int = 250, lock: bool = True):
        self.ctx = ctx
        self.dwell = max(0, dwell_ms) / 1000
        self.lock = lock
        self.pages: dict[Page, _Shown] = {}
        self.phase = ""
        self.turn = ""
        self.turn_button = ""
        self._resume = asyncio.Event()
        self._resume.set()
        self._continue = asyncio.Event()
        self._devices: dict[int, Page] = {}  # id(page.keyboard) / id(page.mouse) -> page
        self._job = False
        self._tasks: set[asyncio.Task] = set()
        self.on_change: Callable[[], None] | None = None  # told when pause or hand-off state changes (the app listens)
        self.on_activity: Callable[[str, str], None] | None = None  # told each phase and action: (verb, text)

    # ---- life cycle ---------------------------------------------------------------------------------------------
    async def start(self) -> LiveView:
        global _ACTIVE
        _install_guard()
        await self.ctx.add_init_script(RENDERER)
        try:
            await self.ctx.expose_binding(BINDING, self._signal)
        except Exception as error:  # noqa: BLE001  Already exposed on this context: the earlier view's handler
            log.debug("live view binding: %s", error)
        self.ctx.on("page", self._new_page)
        _ACTIVE = self
        return self

    def stop(self) -> None:
        global _ACTIVE
        if _ACTIVE is self:
            _ACTIVE = None
        self._resume.set()

    def begin_job(self) -> None:
        """From now until end_job, every tab this context opens is JobForge's."""
        self._job = True
        self.phase, self.turn = "Starting", ""
        self._resume.set()

    async def end_job(self) -> None:
        self._job = False
        for page in list(self.pages):
            await self._render(page, on=False)
        self.pages.clear()
        self._devices.clear()
        self._resume.set()

    def controls(self, page: Page | None) -> bool:
        return page is not None and page in self.pages

    def _new_page(self, page: Page) -> None:
        if self._job:
            self.watch(page)

    def watch(self, page: Page) -> None:
        if page in self.pages:
            return
        self.pages[page] = _Shown(locked=self.lock, phase=self.phase)
        self._devices[id(page.keyboard)] = page
        self._devices[id(page.mouse)] = page
        page.on("domcontentloaded", lambda p: self._spawn(self._render(p)))
        page.on("close", self._forget)
        self._spawn(self._render(page))

    def _forget(self, page: Page) -> None:
        self.pages.pop(page, None)

    def _spawn(self, coro: Awaitable[Any]) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # ---- what the bar says --------------------------------------------------------------------------------------
    def note(self, text: str) -> None:
        """A new phase, from anywhere (sync code too): shown on every tab of the job."""
        text = " ".join(text.replace("·", " ").replace("→", " ").split())[:140]
        if text:
            self._activity("phase", text)
        if not text or not self.pages:
            return
        self.phase = text
        for page in list(self.pages):
            self._spawn(self._render(page, phase=text, action="", box=None, verb=""))

    async def your_turn(self, message: str, button: str = "") -> None:
        """Hands the tab to you (shield off) with a message. With `button`, waits until you press it."""
        self.turn, self.turn_button = message, button
        self._continue.clear()
        self._activity("turn", message)
        self._changed()
        await self._render_all()
        if button:
            await self._continue.wait()
            await self.take_back()

    async def take_back(self) -> None:
        self.turn = self.turn_button = ""
        self._changed()
        await self._render_all()

    @asynccontextmanager
    async def hidden(self, page: Page) -> AsyncIterator[None]:
        """Out of the picture, for proof screenshots."""
        controlled = self.controls(page)
        if controlled:
            await self._render(page, hidden=True)
        try:
            yield
        finally:
            if controlled:
                await self._render(page, hidden=False)

    # ---- pause / resume -----------------------------------------------------------------------------------------
    @property
    def paused(self) -> bool:
        return not self._resume.is_set()

    async def _signal(self, source: dict[str, Any], kind: str) -> None:
        page = source.get("page") if isinstance(source, dict) else None
        if page is not None and not self.controls(page):
            return
        await self.signal(kind)

    async def signal(self, kind: str) -> None:
        if kind == "pause":
            self._resume.clear()
        elif kind == "resume":
            self._resume.set()
        elif kind == "continue":
            self._continue.set()
        self._changed()
        await self._render_all()

    def _activity(self, verb: str, text: str) -> None:
        if self.on_activity:
            with contextlib.suppress(Exception):
                self.on_activity(verb, text)

    def _changed(self) -> None:
        if self.on_change:
            with contextlib.suppress(Exception):  # a listener's trouble never stops the run
                self.on_change()

    async def checkpoint(self) -> float:
        """Waits while you have paused. Returns the seconds spent paused."""
        if self._resume.is_set():
            return 0.0
        started = time.monotonic()
        await self._resume.wait()
        return time.monotonic() - started

    # ---- one action ---------------------------------------------------------------------------------------------
    @asynccontextmanager
    async def acting(self, page: Page, verb: str, locator: Locator | None = None, value: str = "") -> AsyncIterator[None]:
        await self.checkpoint()
        target, secret, box = "", False, None
        if locator is not None:
            try:
                await asyncio.wait_for(locator.scroll_into_view_if_needed(timeout=1000), CALL_S)
                info = await asyncio.wait_for(locator.evaluate(DESCRIBE, timeout=800), CALL_S)
                target, secret = info.get("text", ""), bool(info.get("secret"))
                box = await asyncio.wait_for(locator.bounding_box(timeout=800), CALL_S)
            except Exception:  # noqa: BLE001  Not there yet, or several matches: the action itself will tell.
                pass
        shown = "••••••" if secret and value else value[:40]
        text = verb + (f" {target}" if target else "") + (f": {shown}" if shown else "")
        self._activity(verb, text)
        await self._render(page, action=text, verb=verb, box=box, acting=False)
        if self.dwell:
            await asyncio.sleep(self.dwell)
        await self._render(page, acting=True)
        try:
            yield
        finally:
            await self._render(page, acting=False, box=None, verb="")

    # ---- drawing ------------------------------------------------------------------------------------------------
    async def _render_all(self) -> None:
        await asyncio.gather(*(self._render(p) for p in list(self.pages)), return_exceptions=True)

    async def _render(self, page: Page, **change: Any) -> None:
        st = self.pages.get(page)
        if st is None:
            if change.get("on") is False:  # switching off a page that was already forgotten
                st = _Shown(on=False)
            else:
                return
        for k, v in change.items():
            setattr(st, k, v)
        st.paused, st.turn, st.turnButton = self.paused, self.turn, self.turn_button
        state = asdict(st)
        try:
            drawn = await asyncio.wait_for(page.evaluate(RENDER, state), CALL_S)
            if not drawn:  # loaded before the init script, or a page that wiped it: draw it now
                await asyncio.wait_for(page.evaluate(RENDERER), CALL_S)
                await asyncio.wait_for(page.evaluate(RENDER, state), CALL_S)
        except Exception as error:  # noqa: BLE001  Navigating, closed, or a page that refuses: never fatal.
            log.debug("live view render: %s", error)


# ---- the guard on Playwright's actions ---------------------------------------------------------------------------
def active() -> LiveView | None:
    return _ACTIVE


def note(text: str) -> None:
    """A phase for the bar, from anywhere; nothing when no live view runs."""
    if _ACTIVE is not None:
        _ACTIVE.note(text)


def _value(name: str, args: tuple, kwargs: dict) -> str:
    v = args[0] if args else kwargs.get("value", kwargs.get("text", kwargs.get("key", kwargs.get("files", ""))))
    if name == "set_input_files":
        first = v[0] if isinstance(v, list | tuple) and v else v
        return Path(str(first)).name if first else ""
    if name in ("check", "uncheck", "click", "dblclick", "tap", "hover", "focus", "clear", "wheel"):
        return ""
    if isinstance(v, list | tuple):
        v = ", ".join(map(str, v))
    return str(v) if v not in (None, "") else ""


def _guarded(cls: type, name: str, verb: str, page_of: Callable[[Any], Page | None], locator: bool):
    original = getattr(cls, name)
    _ORIGINALS[(cls, name)] = original

    @functools.wraps(original)
    async def guarded(self, *args, **kwargs):
        live = _ACTIVE
        if live is None or _INSIDE.get():
            return await original(self, *args, **kwargs)
        page = page_of(self)
        if not live.controls(page):
            return await original(self, *args, **kwargs)
        token = _INSIDE.set(True)
        try:
            async with live.acting(page, verb, self if locator else None, _value(name, args, kwargs)):
                return await original(self, *args, **kwargs)
        finally:
            _INSIDE.reset(token)

    guarded.__jobforge_guard__ = True
    setattr(cls, name, guarded)


def _device_page(device: Any) -> Page | None:
    return _ACTIVE._devices.get(id(device)) if _ACTIVE else None


def _install_guard() -> None:
    if getattr(Locator.click, "__jobforge_guard__", False):
        return
    for name, verb in LOCATOR_VERBS.items():
        if hasattr(Locator, name):
            _guarded(Locator, name, verb, lambda loc: loc.page, locator=True)
    for name, verb in KEYBOARD_VERBS.items():
        if hasattr(Keyboard, name):
            _guarded(Keyboard, name, verb, _device_page, locator=False)
    for name, verb in MOUSE_VERBS.items():
        if hasattr(Mouse, name):
            _guarded(Mouse, name, verb, _device_page, locator=False)


def original(cls: type, name: str) -> Callable[..., Awaitable[Any]]:
    """The unguarded Playwright method (tests use it to act as a person would)."""
    return _ORIGINALS.get((cls, name), getattr(cls, name))

"""The live view in a real (headless) Chrome: what it shows, what it blocks, and what it leaves alone."""

from __future__ import annotations

import asyncio

import pytest
from playwright.async_api import Mouse, async_playwright

from jobforge.apply import live
from jobforge.apply.fields import read_page
from jobforge.apply.page import Browser

pytestmark = pytest.mark.browser

PAGE = """<!doctype html><title>Form</title><h1>Apply</h1>
<label for=fn>First name</label><input id=fn>
<label for=pw>Password</label><input id=pw type=password>
<button id=b onclick="window.n=(window.n||0)+1">Next</button>"""

SHOWN = """() => {  // what a person sees: the closed shadow root is not readable, so look at the host and the pixels
  const h = document.querySelector('jobforge-live');
  return h ? getComputedStyle(h).display : 'none';
}"""


def run(test):
    async def go():
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="chrome", headless=True)
            ctx = await browser.new_context(viewport={"width": 1000, "height": 700})
            view = await live.LiveView(ctx, dwell_ms=0).start()
            try:
                await test(ctx, view)
            finally:
                view.stop()
                await browser.close()

    asyncio.run(go())


async def job_page(ctx, view):
    view.begin_job()
    page = await ctx.new_page()
    await page.set_content(PAGE)
    await asyncio.sleep(0.2)
    return page


async def clicks(page) -> int:
    return await page.evaluate("window.n || 0")


def test_overlay_shows_on_jobforges_tab_and_the_form_reader_does_not_see_it():
    async def test(ctx, view):
        page = await job_page(ctx, view)
        view.note("Reading the page")
        await asyncio.sleep(0.3)
        assert await page.evaluate(SHOWN) == "block"
        state = await read_page(Browser(page))
        assert [f.label for f in state.fields] == ["First name", "Password"]
        assert [b["text"] for b in state.buttons] == ["Next"]
        assert "JobForge" not in state.text
        await view.end_job()
        assert await page.evaluate(SHOWN) == "none"

    run(test)


def test_shield_stops_a_person_but_not_jobforge():
    async def test(ctx, view):
        page = await job_page(ctx, view)
        box = await page.locator("#b").bounding_box()
        person_click = live.original(Mouse, "click")
        await person_click(page.mouse, box["x"] + 5, box["y"] + 5)  # a person's click, past the guard
        await page.locator("#fn").focus()
        await live.original(type(page.keyboard), "type")(page.keyboard, "typed by a person")
        assert await clicks(page) == 0
        assert await page.input_value("#fn") == ""
        await page.locator("#b").click()  # JobForge's click goes through
        await page.locator("#fn").press_sequentially("Akash")
        assert await clicks(page) == 1
        assert await page.input_value("#fn") == "Akash"

    run(test)


def test_pause_holds_jobforges_next_action_and_frees_the_tab():
    async def test(ctx, view):
        page = await job_page(ctx, view)
        await view.signal("pause")
        action = asyncio.create_task(page.locator("#b").click())
        await asyncio.sleep(0.8)
        assert not action.done() and await clicks(page) == 0
        box = await page.locator("#b").bounding_box()
        await live.original(Mouse, "click")(page.mouse, box["x"] + 5, box["y"] + 5)  # paused: the person may click
        assert await clicks(page) == 1
        await view.signal("resume")
        await asyncio.wait_for(action, 5)
        assert await clicks(page) == 2

    run(test)


def test_your_own_tabs_are_left_alone():
    async def test(ctx, view):
        mine = await ctx.new_page()  # opened outside a job
        await mine.set_content(PAGE)
        await mine.locator("#b").click()
        assert await clicks(mine) == 1
        assert await mine.evaluate(SHOWN) == "none"
        assert not view.controls(mine)

    run(test)


def test_a_new_tab_opened_during_the_job_is_jobforges_and_hidden_for_screenshots():
    async def test(ctx, view):
        await job_page(ctx, view)
        other = await ctx.new_page()  # like "Apply (opens in new window)"
        await other.set_content(PAGE)
        await asyncio.sleep(0.3)
        assert view.controls(other) and await other.evaluate(SHOWN) == "block"
        async with view.hidden(other):
            assert await other.evaluate(SHOWN) == "none"
        assert await other.evaluate(SHOWN) == "block"

    run(test)


def test_status_text_masks_passwords():
    async def test(ctx, view):
        page = await job_page(ctx, view)
        await page.locator("#pw").fill("secret123")
        # The action line is gone once done; check what was composed on the way in.
        seen = []
        original_render = view._render

        async def spy(p, **change):
            if change.get("action"):
                seen.append(change["action"])
            await original_render(p, **change)

        view._render = spy
        await page.locator("#pw").fill("secret123")
        await page.locator("#fn").fill("Akash")
        assert any("••••••" in s for s in seen) and not any("secret123" in s for s in seen)
        assert any(s == "Typing into First name: Akash" for s in seen)

    run(test)


def test_a_captcha_puzzle_waits_for_you_and_is_checked_after_continue():
    from jobforge.apply import flow

    async def test(ctx, view):
        page = await job_page(ctx, view)
        said = []
        waiting = asyncio.create_task(flow._person_solves_captcha(Browser(page), said.append))
        await asyncio.sleep(0.8)
        assert not waiting.done() and view.turn  # your turn: the tab is yours, the job's clock is stopped
        await view.signal("continue")
        assert await asyncio.wait_for(waiting, 5) is True  # no captcha left on the page: passed
        assert not view.turn and any("captcha passed" in s for s in said)

    run(test)


def test_with_nobody_watching_a_captcha_puzzle_stops_the_job_at_once():
    from jobforge.apply import flow

    async def test(ctx, view):
        page = await job_page(ctx, view)
        view.stop()  # no live view: nobody can see the browser
        assert await asyncio.wait_for(flow._person_solves_captcha(Browser(page), print), 2) is False

    run(test)

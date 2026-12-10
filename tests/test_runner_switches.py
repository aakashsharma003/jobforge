"""A job whose page moves to a platform you switched off stops there, is skipped, and isn't logged as a failure."""

import asyncio
from types import SimpleNamespace

import pytest
from playwright.async_api import async_playwright

from jobforge import db as dbm
from jobforge.apply import flow
from jobforge.apply.runner import Runner
from jobforge.config import Config

PAGE = "<html><body><h1>Apply</h1></body></html>"


class Host:
    def __init__(self, ctx):
        self.ctx, self.view = ctx, None

    async def get(self):
        return self.ctx


@pytest.mark.parametrize("skip, expect", [(["Workday"], "skipped"), ([], "ready")])
def test_a_redirect_to_a_switched_off_platform_stops_the_job(tmp_path, monkeypatch, skip, expect):
    async def fake_apply(ctx, job, *a, **k):  # the company page forwards to Workday
        page = await ctx.new_page()
        await page.goto("https://careers.example.com/job/1")
        await page.goto("https://acme.wd1.myworkdayjobs.com/en-US/careers/job/1")
        await asyncio.sleep(0.3)
        return flow.Outcome("ready", "none", "filled")

    monkeypatch.setattr(flow, "apply_job", fake_apply)

    async def main():
        async with async_playwright() as p:
            browser = await p.chromium.launch(channel="chrome", headless=True)
            ctx = await browser.new_context()
            await ctx.route("**/*", lambda route: route.fulfill(body=PAGE, content_type="text/html"))
            db = dbm.DB(tmp_path / "jobforge.db")
            jid = db.add_job(url="https://careers.example.com/job/1", title="Dev", company="Acme", source="")
            cfg = Config(home=tmp_path, skip_platforms=skip, live_view=False)
            llm = SimpleNamespace(usage=SimpleNamespace(input_tokens=0, output_tokens=0), name="test")
            runner = Runner(cfg, db, llm, Host(ctx), lambda *a: None, None)
            out = await runner._one(db.job(jid), "dry_run", None)
            await browser.close()
            return out, db.job(jid)["status"]

    out, status = asyncio.run(main())
    assert out.status == expect
    if expect == "skipped":
        assert out.reason == "platform_off" and "Workday" in out.summary and status == dbm.SKIPPED
        assert not (tmp_path / "logs" / "failures.log").exists()  # your choice, not a failure

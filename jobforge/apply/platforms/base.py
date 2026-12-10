"""What a job site (ATS) may add to the generic engine. The engine reads, answers and fills any form; a platform holds
only what that site does differently: its account step, widgets the engine does not know, sections it fills from
your info (work history, education), and how it shows that a page is still loading.

Every hook has a do-nothing default, so a new platform overrides only what it needs, and an unknown site gets
`Generic`: the engine alone, with the AI agent as fallback.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import Page

from jobforge.db import DB
from jobforge.mail import Mailbox

Tell = Callable[[str], None]


@dataclass
class AccountContext:
    db: DB
    email: str
    password: str
    allow_create: bool
    tell: Tell
    wait_for_user: Callable[[str], Awaitable[None]] | None = None
    mailbox: Mailbox | None = None


class Platform:
    name = "generic"
    hosts: tuple[str, ...] = ()  # a URL on one of these hosts (or a subdomain) is this platform
    has_accounts = False  # True: on_account_step/account_step are used, on any host (some run on company domains)

    def matches(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return any(host == h or host.endswith("." + h) for h in self.hosts)

    # ---- accounts ---------------------------------------------------------------------------------------------------
    async def on_account_step(self, page: Page, wait: float = 0) -> bool:
        """This page is the site's sign-in / create-account step."""
        return False

    async def account_step(self, page: Page, ctx: AccountContext) -> str:
        """Gets past the account step. Returns "" when through, else why not."""
        return "login: this site needs an account and JobForge cannot make one here yet"

    # ---- each page --------------------------------------------------------------------------------------------------
    async def before_fill(self, page: Page, tell: Tell) -> None:
        """Widgets the engine does not handle, set before the generic fill."""

    async def on_sections_page(self, page: Page) -> bool:
        """This page has repeating sections (jobs, education, skills) that `fill_sections` fills."""
        return False

    async def fill_sections(self, page: Page, profile: dict, tell: Tell) -> list[dict[str, Any]]:
        """Fills those sections from your info. Returns a record per entry, for the review summary."""
        return []

    def owns_field(self, field_id: str) -> bool:
        """A field `fill_sections` fills, which the generic engine must leave alone on that page."""
        return False

    def still_loading(self, has_next_button: bool) -> bool:
        """No fields yet, but the page is still loading them (wait instead of handing over to the agent)."""
        return False


class Generic(Platform):
    pass

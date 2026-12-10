"""Per-site adapters on top of the generic engine. Add a platform: subclass `Platform` in its own module and list
it in PLATFORMS."""

from __future__ import annotations

from jobforge.apply.platforms.base import AccountContext, Generic, Platform
from jobforge.apply.platforms.workday import WorkdayPlatform

PLATFORMS: list[Platform] = [WorkdayPlatform()]
GENERIC = Generic()


def for_url(url: str) -> Platform:
    return next((p for p in PLATFORMS if p.matches(url)), GENERIC)


def with_accounts() -> list[Platform]:
    return [p for p in PLATFORMS if p.has_accounts]


__all__ = ["GENERIC", "PLATFORMS", "AccountContext", "Generic", "Platform", "for_url", "with_accounts"]

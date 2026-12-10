"""The one password JobForge uses for job-site accounts (Workday): generated once, stored encrypted.

The key lives in its own file (`secret.key`, readable by you only); the database holds only the encrypted value.
"""

from __future__ import annotations

import os
import secrets
import string
from pathlib import Path

from cryptography.fernet import Fernet

from jobforge.db import DB

SETTING = "account_password"


def _key(home: Path) -> bytes:
    path = home / "secret.key"
    if path.is_file():
        return path.read_bytes().strip()
    home.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(key)
    return key


def generate_password() -> str:
    """16 characters with upper, lower, digit and symbol: what Workday and most sites ask for."""
    pools = [string.ascii_uppercase, string.ascii_lowercase, string.digits, "!@#$%&*?"]
    chars = [secrets.choice(p) for p in pools] + [secrets.choice("".join(pools)) for _ in range(12)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def account_password(db: DB, home: Path) -> tuple[str, bool]:
    """The account password, and whether it was just created (so it can be shown to you once)."""
    stored = db.setting(SETTING)
    f = Fernet(_key(home))
    if stored:
        return f.decrypt(stored.encode()).decode(), False
    password = generate_password()
    db.set_setting(SETTING, f.encrypt(password.encode()).decode())
    return password, True


def store(db: DB, home: Path, name: str, value: str) -> None:
    """Any other secret (the mail app password): encrypted with the same key."""
    db.set_setting(name, Fernet(_key(home)).encrypt(value.encode()).decode())


def load(db: DB, home: Path, name: str) -> str | None:
    stored = db.setting(name)
    return Fernet(_key(home)).decrypt(stored.encode()).decode() if stored else None

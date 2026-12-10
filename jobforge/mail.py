"""Reads your mailbox (Gmail over IMAP, app password) for account-verification mails: Workday's link or code.

Read-only: messages are fetched with BODY.PEEK, so nothing is marked read, moved or deleted. Only mails that arrived
after the account was created are looked at, and only ones that mention the company's Workday host.
"""

from __future__ import annotations

import email
import imaplib
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import Message
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path

from jobforge import secret
from jobforge.db import DB

HOST = "imap.gmail.com"
ADDRESS = "mail_address"
PASSWORD = "mail_app_password"
FOLDERS = ("INBOX", '"[Gmail]/Spam"')
LINK = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
VERIFY_WORDS = re.compile(r"activat|verif|confirm|validat", re.IGNORECASE)
CODE = re.compile(r"(?:code|otp|passcode)\D{0,40}?\b([0-9]{4,8})\b", re.IGNORECASE)


@dataclass
class Found:
    link: str = ""
    code: str = ""
    subject: str = ""


class Mailbox:
    def __init__(self, address: str, app_password: str):
        self.address = address
        self.app_password = app_password.replace(" ", "")

    @classmethod
    def from_store(cls, db: DB, home: Path) -> Mailbox | None:
        address = db.setting(ADDRESS)
        password = secret.load(db, home, PASSWORD)
        return cls(address, password) if address and password else None

    def save(self, db: DB, home: Path) -> None:
        db.set_setting(ADDRESS, self.address)
        secret.store(db, home, PASSWORD, self.app_password)

    def _connect(self) -> imaplib.IMAP4_SSL:
        conn = imaplib.IMAP4_SSL(HOST, timeout=30)
        conn.login(self.address, self.app_password)
        return conn

    def check(self) -> int:
        """Signs in and returns how many mails the inbox holds; raises imaplib.IMAP4.error on a bad password."""
        conn = self._connect()
        try:
            ok, data = conn.select("INBOX", readonly=True)
            return int(data[0]) if ok == "OK" else 0
        finally:
            conn.logout()

    def find_verification(self, site_host: str, since: datetime) -> Found | None:
        """The newest mail after `since` that mentions `site_host` and carries a verification link or code."""
        conn = self._connect()
        try:
            for folder in FOLDERS:
                found = self._search(conn, folder, site_host, since)
                if found:
                    return found
        finally:
            conn.logout()
        return None

    def _search(self, conn: imaplib.IMAP4_SSL, folder: str, site_host: str, since: datetime) -> Found | None:
        if conn.select(folder, readonly=True)[0] != "OK":
            return None
        day = (since - timedelta(days=1)).strftime("%d-%b-%Y")
        ok, data = conn.search(None, "SINCE", day)
        if ok != "OK" or not data or not data[0]:
            return None
        tenant = site_host.split("/")[0].split(".")[0].lower()  # "postman" from postman.wd108.myworkdayjobs.com
        for num in reversed(data[0].split()[-40:]):
            ok, parts = conn.fetch(num, "(BODY.PEEK[])")
            if ok != "OK" or not parts or not isinstance(parts[0], tuple):
                continue
            msg = email.message_from_bytes(parts[0][1])
            try:
                sent = parsedate_to_datetime(msg.get("Date", ""))
            except (TypeError, ValueError):
                continue
            if sent.tzinfo is None:
                sent = sent.replace(tzinfo=UTC)
            if sent < since - timedelta(minutes=2):
                continue
            found = parse(msg, site_host, tenant)
            if found:
                return found
        return None


def _text(msg: Message) -> str:
    out = []
    for part in msg.walk():
        if part.get_content_type() in ("text/plain", "text/html"):
            payload = part.get_payload(decode=True) or b""
            out.append(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
    return unescape("\n".join(out))


def parse(msg: Message, site_host: str, tenant: str) -> Found | None:
    """A Workday verification mail for this company: a link on its host with a verify word, or a code."""
    subject = str(email.header.make_header(email.header.decode_header(msg.get("Subject", ""))))
    body = _text(msg)
    host = site_host.split("/")[0].lower()
    if host not in body.lower() and tenant not in (subject + body).lower():
        return None
    if "workday" not in (subject + body + msg.get("From", "")).lower():
        return None
    for url in LINK.findall(body):
        url = url.rstrip(").,;]")
        if host in url.lower() and VERIFY_WORDS.search(url):
            return Found(link=url, subject=subject)
    if VERIFY_WORDS.search(subject + body):
        m = CODE.search(re.sub(r"<[^>]+>", " ", body))
        if m:
            return Found(code=m.group(1), subject=subject)
    return None


def wait_for_verification(box: Mailbox, site_host: str, since: datetime, timeout_s: int = 300,
                          poll_s: int = 10) -> Found | None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            found = box.find_verification(site_host, since)
            if found:
                return found
        except (imaplib.IMAP4.error, OSError):
            pass
        time.sleep(poll_s)
    return None

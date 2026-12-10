"""The computer JobForge runs on: Windows, macOS or Linux. Finding Chrome, watching the app, installing a browser."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


def chrome_path() -> str | None:
    """Google Chrome, where its installer puts it on each system (Playwright's `channel="chrome"` looks there too)."""
    for name in ("google-chrome", "google-chrome-stable", "chrome"):
        if found := shutil.which(name):
            return found
    candidates: list[Path] = []
    if sys.platform == "darwin":
        candidates = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                      Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    elif sys.platform == "win32":
        for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            if base := os.environ.get(env):
                candidates.append(Path(base) / "Google/Chrome/Application/chrome.exe")
    else:
        candidates = [Path("/opt/google/chrome/chrome")]
    return next((str(p) for p in candidates if p.is_file()), None)


def chromium_installed() -> bool:
    """Playwright's own Chromium (the fallback when Chrome isn't installed)."""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            return Path(p.chromium.executable_path).is_file()
    except Exception:  # noqa: BLE001  Not installed, or Playwright can't start: either way, not usable.
        return False


def browser_ready() -> dict[str, object]:
    chrome = chrome_path()
    return {"chrome": chrome is not None, "chrome_path": chrome or "",
            "chromium": False if chrome else chromium_installed()}


def install_chromium() -> str:
    """Downloads Playwright's Chromium (about 150 MB) for computers without Chrome. Works inside the packaged app."""
    from playwright._impl._driver import compute_driver_executable, get_driver_env

    driver = compute_driver_executable()
    command = [*driver, "install", "chromium"] if isinstance(driver, tuple) else [str(driver), "install", "chromium"]
    done = subprocess.run(command, env=get_driver_env(), capture_output=True, text=True, timeout=900, check=False,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode != 0:
        raise RuntimeError((done.stderr or done.stdout or "install failed").strip()[-400:])
    return "installed"


def process_alive(pid: int) -> bool:
    """Is that process still running? (os.kill(pid, 0) is no test on Windows: there it can end the process.)"""
    try:
        import psutil

        return psutil.pid_exists(pid)
    except ImportError:
        if sys.platform == "win32":
            return True  # can't tell without psutil: never end the backend by mistake
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True

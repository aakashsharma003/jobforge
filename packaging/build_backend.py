"""Builds the backend as one executable for this computer, named as Tauri wants it:
app/src-tauri/binaries/jobforge-backend-<target triple>[.exe]. Run with the project's Python, on each OS:

    python packaging/build_backend.py
"""

import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app" / "src-tauri" / "binaries"


def triple() -> str:
    try:  # the exact triple Rust builds for, when Rust is installed
        out = subprocess.run(["rustc", "-vV"], capture_output=True, text=True, check=True).stdout
        return next(ln.split(": ", 1)[1] for ln in out.splitlines() if ln.startswith("host: "))
    except (OSError, subprocess.CalledProcessError, StopIteration):
        machine = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64"}[platform.machine().lower()]
        return {"Linux": f"{machine}-unknown-linux-gnu", "Darwin": f"{machine}-apple-darwin",
                "Windows": f"{machine}-pc-windows-msvc"}[platform.system()]


def main() -> None:
    work = ROOT / "build" / "pyinstaller"
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--name", "jobforge-backend",
        "--distpath", str(work / "dist"), "--workpath", str(work / "build"), "--specpath", str(work),
        "--collect-all", "playwright", "--collect-data", "jobforge", "--collect-submodules", "jobforge",
        "--collect-all", "jobspy", "--collect-submodules", "uvicorn", "--hidden-import", "multipart",
        "--copy-metadata", "playwright",
        str(ROOT / "packaging" / "jobforge_backend.py"),
    ], check=True)
    exe = ".exe" if platform.system() == "Windows" else ""
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / f"jobforge-backend-{triple()}{exe}"
    shutil.copy2(work / "dist" / f"jobforge-backend{exe}", target)
    print(f"built {target} ({target.stat().st_size // 2**20} MB)")


if __name__ == "__main__":
    main()

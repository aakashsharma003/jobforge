"""Settings: ~/.jobforge/config.yaml plus environment variables. API keys only ever come from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Provider:
    name: str
    kind: str  # "anthropic" (native SDK) or "openai" (OpenAI-compatible chat completions)
    key_env: str
    base_url: str | None
    model: str  # used for form filling (tool calls)
    fast_model: str  # used for ranking and parsing


# Every provider the platform can use. Models are defaults; override them in config.yaml.
PROVIDERS: dict[str, Provider] = {
    "anthropic": Provider("anthropic", "anthropic", "ANTHROPIC_API_KEY", None, "claude-opus-5-5", "claude-opus-5-5"),
    "openai": Provider("openai", "openai", "OPENAI_API_KEY", None, "gpt-4.1-mini", "gpt-4.1-mini"),
    "groq": Provider(
        "groq", "openai", "GROQ_API_KEY", "https://api.groq.com/openai/v1",
        "openai/gpt-oss-120b", "openai/gpt-oss-20b",
    ),
    "gemini": Provider(
        "gemini", "openai", "GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/",
        "gemini-2.5-flash", "gemini-2.5-flash",
    ),
    "openrouter": Provider(
        "openrouter", "openai", "OPENROUTER_API_KEY", "https://openrouter.ai/api/v1",
        "deepseek/deepseek-chat", "google/gemini-2.5-flash",
    ),
    "deepseek": Provider("deepseek", "openai", "DEEPSEEK_API_KEY", "https://api.deepseek.com/v1", "deepseek-chat", "deepseek-chat"),
    "ollama": Provider("ollama", "openai", "", "http://localhost:11434/v1", "qwen2.5:14b", "qwen2.5:7b"),
}

# Picked in this order when config.yaml names no provider: the first whose key is set.
AUTO_ORDER = ("anthropic", "openai", "gemini", "groq", "openrouter", "deepseek")


def home() -> Path:
    return Path(os.environ.get("JOBFORGE_HOME", Path.home() / ".jobforge")).expanduser()


@dataclass
class Config:
    home: Path
    provider: str = ""
    model: str = ""
    fast_model: str = ""
    base_url: str = ""  # overrides the provider's, e.g. a remote Ollama
    effort: str = ""  # Claude only: low | medium | high | xhigh | max
    resume: str = ""  # path to the resume PDF
    daily_cap: int = 25  # most applications sent in one day
    min_score: int = 60  # a job ranked below this is not queued for applying
    skip_companies: list[str] = field(default_factory=list)
    skip_platforms: list[str] = field(default_factory=list)  # platforms you switched off: never applied on
    search_titles: list[str] = field(default_factory=list)  # what "Find jobs" looks for (empty: your resume's targets)
    search_location: str = ""
    failure_log: bool = True  # beta: explain every failed application in ~/.jobforge/logs/failures.log
    headless: bool = False
    live_view: bool = True  # border, status bar and shield in the tab JobForge works in (off when headless)
    live_dwell_ms: int = 250  # how long the highlight shows before each action

    @property
    def db_path(self) -> Path:
        return self.home / "jobforge.db"

    @property
    def proof_dir(self) -> Path:
        return self.home / "proof"

    @property
    def browser_profile(self) -> Path:
        return self.home / "browser-profile"

    def provider_spec(self) -> Provider:
        name = self.provider or next(
            (p for p in AUTO_ORDER if os.environ.get(PROVIDERS[p].key_env)), ""
        )
        if not name:
            raise ConfigError(
                "No AI provider configured. Set one of "
                + ", ".join(PROVIDERS[p].key_env for p in AUTO_ORDER)
                + ", or set `provider: ollama` in config.yaml."
            )
        if name not in PROVIDERS:
            raise ConfigError(f"Unknown provider {name!r}. Known: {', '.join(PROVIDERS)}")
        return PROVIDERS[name]

    def save(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        data = {k: v for k, v in self.__dict__.items() if k != "home"}
        (self.home / "config.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


class ConfigError(Exception):
    pass


KEYS_FILE = "keys.env"


def load_keys(root: Path) -> None:
    """API keys saved with `jobforge key`, for any not already set in the environment."""
    file = root / KEYS_FILE
    if not file.is_file():
        return
    for line in file.read_text(encoding="utf-8").splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and name and not name.startswith("#"):
            os.environ.setdefault(name.strip(), value.strip())


def save_key(root: Path, name: str, value: str) -> None:
    """One API key into keys.env, readable by you only; the other keys in it stay."""
    root.mkdir(parents=True, exist_ok=True)
    file = root / KEYS_FILE
    lines = [ln for ln in (file.read_text(encoding="utf-8").splitlines() if file.is_file() else [])
             if not ln.startswith(name + "=")]
    lines.append(f"{name}={value.strip()}")
    fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")
    if os.name != "nt":  # Windows keeps it private by the user's own profile folder instead
        os.chmod(file, 0o600)


def load(path: Path | None = None) -> Config:
    root = path or home()
    load_keys(root)
    cfg = Config(home=root)
    file = root / "config.yaml"
    if file.is_file():
        data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
        for key, value in data.items():
            if hasattr(cfg, key) and key != "home":
                setattr(cfg, key, value)
    return cfg

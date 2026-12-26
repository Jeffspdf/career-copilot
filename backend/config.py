import os
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock

from dotenv import dotenv_values, set_key

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ENV_KEYS = {
    "api_base_url": "LLM_API_BASE_URL",
    "api_key": "LLM_API_KEY",
    "model": "LLM_MODEL",
    "temperature": "LLM_TEMPERATURE",
    "demo_mode": "DEMO_MODE",
}


def database_path() -> Path:
    return Path(os.getenv("CAREER_COPILOT_DB_PATH") or DATA / "career_copilot.db").resolve()


@dataclass(frozen=True)
class Settings:
    api_base_url: str
    api_key: str = field(repr=False)
    model: str
    temperature: float
    demo_mode: bool

    def public(self):
        key = self.api_key
        return dict(api_base_url=self.api_base_url, model=self.model,
                    temperature=self.temperature, demo_mode=self.demo_mode,
                    has_api_key=bool(key),
                    api_key_masked=("****" + key[-4:] if len(key) > 8 else "****" if key else ""))


class Config:
    def __init__(self, path: Path = ROOT / ".env"):
        self.path = path
        self.lock = RLock()
        self.updated = set()

    def values(self):
        with self.lock:
            saved = dotenv_values(self.path, encoding="utf-8", interpolate=False)
            merged = dict(os.environ)
            for k, v in saved.items():
                if v is not None:
                    merged[k] = v
            return merged

    def read(self) -> Settings:
        env = self.values()
        return Settings(
            env.get("LLM_API_BASE_URL") or "https://api.deepseek.com/v1",
            (env.get("LLM_API_KEY") or "").strip(),
            env.get("LLM_MODEL") or "deepseek-chat",
            float(env.get("LLM_TEMPERATURE") or 0.3),
            (env.get("DEMO_MODE") or "").lower() in {"true", "1", "yes", "on"},
        )

    def update(self, changes: dict) -> Settings:
        with self.lock:
            current = self.read()
            new_base = str(changes.get("api_base_url") or "").strip()
            new_key = str(changes.get("api_key") or "").strip()
            provider_changed = bool(new_base) and new_base.rstrip("/") != current.api_base_url.rstrip("/")
            if provider_changed and not new_key and current.api_key:
                set_key(self.path, ENV_KEYS["api_key"], "", encoding="utf-8")
                self.updated.add(ENV_KEYS["api_key"])
            for name, value in changes.items():
                if value is None or not str(value).strip():
                    continue
                key = ENV_KEYS[name]
                raw = str(value).lower() if isinstance(value, bool) else str(value).strip()
                set_key(self.path, key, raw, encoding="utf-8")
                self.updated.add(key)
            return self.read()

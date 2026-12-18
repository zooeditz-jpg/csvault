
"""Typed configuration loader: config.yaml + .env -> a single Settings object.

Everything configurable lives in config.yaml; secrets come only from .env.
`config.yaml` is parsed once at import-of-settings time and shared as `settings`.
"""
from __future__ import annotations

import os
import pathlib
import threading
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent


class AppCfg(BaseModel):
    name: str = "csvault"
    timezone: str = "America/New_York"
    approval_mode: bool = True
    autopilot: bool = False
    dry_run: bool = False
    database: str = "data/csvault.db"
    output_dir: str = "output"


class LlmCfg(BaseModel):
    provider: str = "zai"
    model: str = "glm-4.7-flash"
    temperature: float = 0.8
    max_tokens: int = 2000
    api_key: str = Field(default="", repr=False)
    base_url: str = ""


class InstagramCfg(BaseModel):
    graph_version: str = "v21.0"
    ig_user_id: str = ""
    base_url: str = "https://graph.facebook.com"
    token: str = Field(default="", repr=False)
    token_refresh_margin_hours: int = 48
    token_refresh_cron: str = "0 4 * * *"


class TelegramCfg(BaseModel):
    enabled: bool = True
    bot_token: str = Field(default="", repr=False)
    chat_id: str = ""
    approval_timeout_minutes: int = 720


class S3Cfg(BaseModel):
    provider: str = "r2"
    bucket: str = "csvault-media"
    region: str = "auto"
    public_base: str = ""
    access_key_id: str = Field(default="", repr=False)
    secret_access_key: str = Field(default="", repr=False)
    endpoint: str = ""


class Config(BaseModel):
    app: AppCfg = AppCfg()
    llm: LlmCfg = LlmCfg()
    instagram: InstagramCfg = InstagramCfg()
    telegram: TelegramCfg = TelegramCfg()
    s3: S3Cfg = S3Cfg()
    placeholders: dict[str, str] = Field(default_factory=dict)

    @property
    def db_path(self) -> pathlib.Path:
        return ROOT / self.app.database


class DotEnv(BaseModel):
    """Secrets: all optional so tests run without any real credentials."""
    IG_LONG_TOKEN: str = ""
    IG_APP_ID: str = ""
    IG_APP_SECRET: str = ""
    IG_USER_ID: str = ""
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = ""
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_ENDPOINT: str = ""
    AFFILIATE_LINK: str = ""


def load_config(path: pathlib.Path | None = None) -> Config:
    path = path or (ROOT / "config.yaml")
    data: dict[str, Any] = yaml.safe_load(path.read_text()) or {}
    load_dotenv(ROOT / ".env", override=False)
    env = DotEnv(**{k: os.environ.get(k, "") for k in DotEnv.model_fields})
    cfg = Config(**data)
    # splice secrets in
    cfg.instagram.ig_user_id = cfg.instagram.ig_user_id or env.IG_USER_ID
    cfg.instagram.token = env.IG_LONG_TOKEN
    cfg.telegram.chat_id = env.TELEGRAM_CHAT_ID
    cfg.telegram.bot_token = env.TELEGRAM_BOT_TOKEN
    cfg.s3.access_key_id = env.S3_ACCESS_KEY_ID
    cfg.s3.secret_access_key = env.S3_SECRET_ACCESS_KEY
    cfg.s3.endpoint = env.S3_ENDPOINT
    cfg.llm.api_key = env.LLM_API_KEY
    cfg.llm.base_url = env.LLM_BASE_URL
    cfg.placeholders.setdefault("affiliate_link", env.AFFILIATE_LINK or "REPLACE_WITH_AFFILIATE_LINK")
    return cfg


class _Lazy:
    """Thread-safe singleton: settings parsed on first use."""
    _lock = threading.Lock()
    _cfg: Config | None = None

    @property
    def settings(self) -> Config:
        if self._cfg is None:
            with self._lock:
                if self._cfg is None:
                    self._cfg = load_config()
        return self._cfg


lazy = _Lazy()
settings: Config = lazy.settings  # module-level access point


def reload_settings() -> Config:
    lazy._cfg = None
    return settings

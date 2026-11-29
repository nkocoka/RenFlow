"""Application configuration for RenFlow."""

from __future__ import annotations

import os
import socket
import sys
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "RenFlow"
APP_VERSION = "0.2.0"
APP_TAGLINE = "Ren'Py团队协作系统"
APP_AUTHOR = "NKOCOKA"

PACKAGE_DIR = Path(__file__).resolve().parent
SOURCE_DIR = PACKAGE_DIR.parent
IS_FROZEN = bool(getattr(sys, "frozen", False))
# In a PyInstaller one-file build the bundled resources live in _MEIPASS,
# while writable data must live next to the executable.
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", SOURCE_DIR)) if IS_FROZEN else SOURCE_DIR
RUNTIME_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else SOURCE_DIR
BASE_DIR = RESOURCE_DIR


def _default_data_dir() -> Path:
    configured = os.getenv("RENFLOW_DATA_DIR")
    if configured:
        return Path(configured).expanduser()
    return RUNTIME_DIR / "data"


try:  # .env is optional; environment variables always win.
    from dotenv import load_dotenv

    load_dotenv(RUNTIME_DIR / ".env")
except ImportError:  # pragma: no cover - optional during minimal installs
    pass


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Runtime settings.

    The defaults are intentionally zero-config: ``python -m uvicorn app.main:app``
    creates a local SQLite database and demo workspace on first boot.
    """

    base_dir: Path = BASE_DIR
    data_dir: Path = field(default_factory=_default_data_dir)
    secure_cookies: bool = field(default_factory=lambda: _env_bool("RENFLOW_SECURE_COOKIES"))
    session_days: int = field(default_factory=lambda: _env_int("RENFLOW_SESSION_DAYS", 14))
    max_upload_mb: int = field(default_factory=lambda: _env_int("RENFLOW_MAX_UPLOAD_MB", 96))
    max_build_mb: int = field(default_factory=lambda: _env_int("RENFLOW_MAX_BUILD_MB", 512))
    environment: str = field(default_factory=lambda: os.getenv("RENFLOW_ENV", "development"))

    @property
    def database_path(self) -> Path:
        return self.data_dir / "renflow.db"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def build_dir(self) -> Path:
        return self.data_dir / "builds"

    @property
    def static_dir(self) -> Path:
        return self.base_dir / "app" / "static"

    @property
    def template_dir(self) -> Path:
        return self.base_dir / "app" / "templates"

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def server_name(self) -> str:
        name = (os.getenv("RENFLOW_SERVER_NAME") or socket.gethostname() or "LOCAL").strip()
        return name[:64] if name else "LOCAL"

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.build_dir.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    return Settings()

"""Reads local/deployment configuration.

Priority: environment variable -> Streamlit secrets -> default.
"""
from __future__ import annotations

import os
import shutil
import sys
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"


@lru_cache(maxsize=1)
def _local_secrets() -> dict:
    """Read existing local configuration without importing the legacy UI runtime."""
    path = BASE_DIR / ".streamlit" / "secrets.toml"
    if not path.is_file():
        return {}
    with path.open("rb") as source:
        return tomllib.load(source)


def get_secret(key: str, default: Any = None) -> Any:
    """Retrieve an environment setting, then local TOML, then the default."""
    if key in os.environ:
        return os.environ[key]
    local = _local_secrets()
    if key in local:
        return local[key]
    # Community Cloud manages st.secrets; its file need not be under BASE_DIR.
    # Reuse the UI's imported module so the API does not require Streamlit.
    streamlit = sys.modules.get("streamlit")
    if streamlit is not None:
        try:
            return streamlit.secrets[key]
        except (FileNotFoundError, KeyError):
            pass
    return default


@lru_cache(maxsize=None)
def load_yaml(name: str) -> dict:
    target = CONFIG_DIR / name
    if not target.exists():
        return {}
    with open(target, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


# Application Environment
APP_ENV = get_secret("APP_ENV", "development")
APP_SECRET_KEY = get_secret("APP_SECRET_KEY", None)

# Database
(Path.home() / ".local/share/nirmaan-quotation-master").mkdir(parents=True, exist_ok=True)
DATABASE_URL = get_secret("DATABASE_URL", f"sqlite:///{Path.home() / '.local/share/nirmaan-quotation-master/nirmaan.db'}")

# Security & Password
MAX_FAILED_LOGINS = int(get_secret("MAX_FAILED_LOGINS", 5))
LOCKOUT_MINUTES = int(get_secret("LOCKOUT_MINUTES", 15))
MIN_PASSWORD_LENGTH = int(get_secret("MIN_PASSWORD_LENGTH", 8))

# AI Provider
GROQ_API_KEY = get_secret("GROQ_API_KEY", None)
GEMINI_API_KEY = get_secret("GEMINI_API_KEY", None)
OPENAI_API_KEY = get_secret("OPENAI_API_KEY", None)
AI_PROVIDER = str(get_secret("AI_PROVIDER", "groq")).strip().lower()
GEMINI_MODEL = get_secret("GEMINI_MODEL", "gemini-3.8-flash")
OPENAI_MODEL = get_secret("OPENAI_MODEL", "gpt-6-luna")
AI_MODEL = get_secret("AI_MODEL", "openai/gpt-oss-20b")
# Groq model that reads pictures of vendor quotations (its text models cannot)
GROQ_VISION_MODEL = get_secret("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")

# Storage
STORAGE_ROOT = Path(get_secret("STORAGE_ROOT", str(Path.home() / ".local/share/nirmaan-quotation-master/storage")))
STORAGE_ROOT.mkdir(parents=True, exist_ok=True)

# LibreOffice for PDF Conversion
def _find_libreoffice() -> str | None:
    configured = get_secret("LIBREOFFICE_PATH")
    if configured and os.path.exists(configured):
        return configured
    for candidate in [
        "/opt/homebrew/bin/soffice",
        "/usr/local/bin/soffice",
        "/usr/bin/soffice",
        "/usr/bin/libreoffice",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ]:
        if os.path.exists(candidate):
            return candidate
    found = shutil.which("soffice") or shutil.which("libreoffice")
    return found

LIBREOFFICE_PATH = _find_libreoffice()

# Email / SMTP
SMTP_HOST = get_secret("SMTP_HOST", "")
SMTP_PORT = int(get_secret("SMTP_PORT", 587))
SMTP_USERNAME = get_secret("SMTP_USERNAME", "")
SMTP_PASSWORD = get_secret("SMTP_PASSWORD", "")
SMTP_FROM = get_secret("SMTP_FROM", "sales@nirmaanwatertech.com")

# Bootstrap Admin
INITIAL_ADMIN_EMAIL = get_secret("INITIAL_ADMIN_EMAIL", get_secret("BOOTSTRAP_ADMIN_EMAIL", None))
INITIAL_ADMIN_PASSWORD = get_secret("INITIAL_ADMIN_PASSWORD", get_secret("BOOTSTRAP_ADMIN_PASSWORD", None))
INITIAL_ADMIN_NAME = get_secret("INITIAL_ADMIN_NAME", "System Administrator")


def company() -> dict:
    return load_yaml("company.yaml")


def cities() -> dict:
    return load_yaml("cities.yaml").get("cities", {})


def roles() -> dict:
    return load_yaml("roles.yaml").get("roles", {})


def commercial_terms() -> list[dict]:
    return load_yaml("commercial_terms.yaml").get("standard_terms", [])


def agreement_terms() -> list[dict]:
    return load_yaml("agreement_terms.yaml").get("agreement_terms", [])


def sop() -> dict:
    return load_yaml("sop.yaml").get("sop", {})

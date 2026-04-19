"""Minimal .env loader/writer. No external dependency."""
import os
import sys
from pathlib import Path


def _env_path() -> Path:
    # Frozen (PyInstaller): .env lives next to the exe so users can edit it.
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / ".env"
    return Path(__file__).resolve().parent.parent / ".env"


ENV_PATH = _env_path()


def load_env() -> dict[str, str]:
    """Parse .env file and populate os.environ. Returns the parsed dict."""
    data: dict[str, str] = {}
    if not ENV_PATH.exists():
        return data
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        data[k] = v
        os.environ.setdefault(k, v)
    return data


def set_env(key: str, value: str) -> None:
    """Upsert a key in .env and update os.environ immediately."""
    existing: dict[str, str] = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.strip().startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            existing[k.strip()] = v.strip().strip('"').strip("'")
    existing[key] = value
    lines = [f"{k}={v}" for k, v in existing.items()]
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ[key] = value


load_env()

"""Persistent chat history shared between Ollama and Gemini clients.

Stores a single rolling transcript in a JSON file next to the exe (frozen) or
project root (dev). Each entry: {"role": "user"|"assistant", "content": str}.
Clients serialize/deserialize into their own provider-specific shapes.
"""
import json
import sys
from pathlib import Path

MAX_TURNS = 20  # 20 user+assistant pairs = 40 messages


def _history_path() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent.parent.parent
    d = base / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d / "chat_history.json"


HISTORY_PATH = _history_path()


def load_history() -> list[dict]:
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data[-MAX_TURNS * 2:]
    except Exception:
        pass
    return []


def save_history(history: list[dict]) -> None:
    try:
        trimmed = history[-MAX_TURNS * 2:]
        HISTORY_PATH.write_text(
            json.dumps(trimmed, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def clear_history() -> None:
    try:
        if HISTORY_PATH.exists():
            HISTORY_PATH.unlink()
    except Exception:
        pass

from .. import config as _config_mod
from ..config import load_config
from .ollama_client import OllamaClient
from .gemini_client import GeminiClient
from .claude_client import ClaudeClient


def make_llm_client():
    # Hot-reload CONFIG from disk so /llm POST picks up latest config.yaml edits
    # without a backend restart.
    fresh = load_config()
    _config_mod.CONFIG.clear()
    _config_mod.CONFIG.update(fresh)

    provider = (fresh.get("llm", {}) or {}).get("provider", "ollama").lower()
    if provider == "gemini":
        return GeminiClient()
    if provider == "claude":
        return ClaudeClient()
    return OllamaClient()

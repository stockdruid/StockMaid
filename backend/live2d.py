"""Scan Live2D model3.json for available motions and expressions."""
import json
from pathlib import Path

from .config import CONFIG, ROOT


def _model_path() -> Path:
    rel = (CONFIG.get("live2d", {}) or {}).get("model_path", "")
    if not rel:
        return Path()
    return ROOT / rel


def scan_model() -> dict:
    """Return {'motions': [group names], 'expressions': [expr names]}.
    Missing/invalid model file yields empty lists.
    """
    p = _model_path()
    if not p.exists():
        return {"motions": [], "expressions": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"motions": [], "expressions": []}
    fr = data.get("FileReferences", {}) or {}
    motions = list((fr.get("Motions") or {}).keys())
    expressions = [e.get("Name") for e in (fr.get("Expressions") or []) if e.get("Name")]
    return {"motions": motions, "expressions": expressions}

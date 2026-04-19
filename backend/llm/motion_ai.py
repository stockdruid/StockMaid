"""Motion/expression director for Live2D.

Takes a user message and returns {motion, expression} picked from the available
sets scanned from the model3.json. Provider (ollama | gemini) is independent
from the chat LLM.
"""
import json
import os
import re

import httpx

from ..config import CONFIG
from ..live2d import scan_model


SYSTEM_TEMPLATE = """너는 Live2D 캐릭터의 모션/표정을 정하는 디렉터다.
사용자 메시지의 분위기에 맞는 motion과 expression을 골라라.

사용 가능한 motion: {motions}
사용 가능한 expression: {expressions}

반드시 아래 JSON 형식 한 줄로만 답해라. 다른 말 하지 말 것.
{{"motion": "<이름 또는 null>", "expression": "<이름 또는 null>"}}

- 값은 반드시 위 목록에 있는 것만. 모르면 null.
- 표정 이름이 의미 불명이면 최대한 이름에서 추측해라.
- 두 값 다 null도 가능.
"""


def _extract_json(text: str) -> dict:
    text = (text or "").strip()
    if not text:
        return {}
    # Strip code fences
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except Exception:
        return {}


def _valid(choice: dict, available: dict) -> dict:
    motion = choice.get("motion")
    expression = choice.get("expression")
    if motion not in available["motions"]:
        motion = None
    if expression not in available["expressions"]:
        expression = None
    return {"motion": motion, "expression": expression}


async def _call_ollama(prompt: str, user_text: str, mcfg: dict) -> str:
    base = mcfg.get("base_url", "http://127.0.0.1:11434").rstrip("/")
    model = mcfg.get("model", "exaone3.5:7.8b")
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(
            f"{base}/api/chat",
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": user_text},
                ],
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.3},
            },
        )
        r.raise_for_status()
        return (r.json().get("message") or {}).get("content", "")


async def _call_gemini(prompt: str, user_text: str, mcfg: dict) -> str:
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        return ""
    model = mcfg.get("gemini_model") or (CONFIG.get("gemini", {}) or {}).get("model", "gemini-2.5-flash")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    body = {
        "systemInstruction": {"parts": [{"text": prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 256,
            "responseMimeType": "application/json",
            **({"thinkingConfig": {"thinkingBudget": 0}} if "2.5-flash" in model else
               {"thinkingConfig": {"thinkingBudget": 128}} if "2.5-pro" in model else {}),
        },
    }
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(url, json=body)
        r.raise_for_status()
        data = r.json()
    cands = data.get("candidates") or []
    if not cands:
        return ""
    parts = (cands[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts)


async def pick_motion(user_text: str) -> dict:
    """Return validated {motion, expression}. Never raises — falls back to nulls."""
    available = scan_model()
    if not available["motions"] and not available["expressions"]:
        return {"motion": None, "expression": None}

    mcfg = (CONFIG.get("motion", {}) or {})
    provider = (mcfg.get("provider") or "ollama").lower()
    prompt = SYSTEM_TEMPLATE.format(
        motions=", ".join(available["motions"]) or "(없음)",
        expressions=", ".join(available["expressions"]) or "(없음)",
    )

    try:
        if provider == "gemini":
            raw = await _call_gemini(prompt, user_text, mcfg)
        else:
            raw = await _call_ollama(prompt, user_text, mcfg)
    except Exception:
        return {"motion": None, "expression": None}

    return _valid(_extract_json(raw), available)

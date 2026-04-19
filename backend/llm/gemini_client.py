import asyncio
import json
import logging
import os

import httpx

from ..config import CONFIG
from ..memory.extractor import extract_facts
from ..memory.store import get_store
from ..persona import load_persona
from .history import MAX_TURNS, load_history, save_history
from .tool_defs import to_gemini_tools

log = logging.getLogger("maid.llm")


class GeminiClient:
    """Google Gemini REST client with function calling and memory support."""

    def __init__(self) -> None:
        cfg = CONFIG["llm"]
        gcfg = CONFIG.get("gemini", {}) or {}
        self.api_key = os.environ.get("GEMINI_API_KEY", "") or gcfg.get("api_key", "")
        self.model = gcfg.get("model", "gemini-2.5-flash")
        self.temperature = float(cfg.get("temperature", 0.7))
        self.max_tokens = max(int(cfg.get("max_tokens", 256)), 512)
        self.persona = load_persona()
        self._memory = get_store()
        self.history: list[dict] = []
        for msg in load_history():
            role = msg.get("role")
            content = msg.get("content", "")
            if not content or role not in ("user", "assistant"):
                continue
            g_role = "user" if role == "user" else "model"
            self.history.append({"role": g_role, "parts": [{"text": content}]})
        self._client = httpx.AsyncClient(timeout=120)
        self._msg_count = 0

    def reload_persona(self) -> None:
        self.persona = load_persona()

    def _endpoint(self) -> str:
        return (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )

    def _system_instruction(self) -> dict:
        base = self.persona["system_prompt"]
        mem_block = self._memory.get_prompt_block()
        return {"parts": [{"text": base + mem_block}]}

    def _gen_config(self) -> dict:
        cfg = {
            "temperature": self.temperature,
            "maxOutputTokens": self.max_tokens,
        }
        # 2.5-flash: disable thinking (short chat doesn't need it)
        # 2.5-pro: requires thinking — set minimum budget
        if "2.5-flash" in self.model:
            cfg["thinkingConfig"] = {"thinkingBudget": 0}
        elif "2.5-pro" in self.model:
            cfg["thinkingConfig"] = {"thinkingBudget": 128}
        return cfg

    @staticmethod
    def _extract_text(data: dict) -> str:
        try:
            cands = data.get("candidates") or []
            if not cands:
                return ""
            parts = (cands[0].get("content") or {}).get("parts") or []
            return "".join(p.get("text", "") for p in parts if "text" in p).strip()
        except Exception:
            return ""

    @staticmethod
    def _extract_function_calls(data: dict) -> list[dict]:
        try:
            cands = data.get("candidates") or []
            if not cands:
                return []
            parts = (cands[0].get("content") or {}).get("parts") or []
            return [p["functionCall"] for p in parts if "functionCall" in p]
        except Exception:
            return []

    async def chat(self, user_text: str) -> dict:
        if not self.api_key:
            return {"content": "[Gemini] API 키가 설정되지 않았습니다."}
        user_entry = {"role": "user", "parts": [{"text": user_text}]}
        self.history.append(user_entry)
        body = {
            "systemInstruction": self._system_instruction(),
            "contents": self.history,
            "generationConfig": self._gen_config(),
            "tools": to_gemini_tools(),
        }
        try:
            r = await self._client.post(self._endpoint(), json=body)
            r.raise_for_status()
            data = r.json()
        except httpx.HTTPStatusError as e:
            self.history.pop()
            err = e.response.text[:500].lower()
            if "api key" in err and ("expired" in err or "invalid" in err):
                return {"content": "[sad] 으으... API 키가 만료됐나 봐. 설정에서 확인해줘!"}
            # Tool calling format error — retry without tools
            if e.response.status_code == 400 and body.get("tools"):
                log.warning("Gemini 400 with tools, retrying without: %s", err[:200])
                body.pop("tools", None)
                try:
                    r = await self._client.post(self._endpoint(), json=body)
                    r.raise_for_status()
                    data = r.json()
                    text = self._extract_text(data)
                    if text:
                        self.history.append({"role": "model", "parts": [{"text": text}]})
                    return {"content": text}
                except Exception:
                    pass
            return {"content": "[sad] 으으... 뭔가 오류가 났어..."}
        except Exception:
            self.history.pop()
            return {"content": "[sad] 연결이 안 돼... 잠깐만 기다려줘."}

        # Handle function calls
        func_calls = self._extract_function_calls(data)
        text = self._extract_text(data)

        if func_calls:
            from .. import tools

            # Add model response (with function calls) to history
            model_parts = (data.get("candidates") or [{}])[0].get("content", {}).get(
                "parts", []
            )
            self.history.append({"role": "model", "parts": model_parts})

            # Execute each function and collect responses
            func_response_parts = []
            for fc in func_calls:
                name = fc.get("name", "")
                args = fc.get("args", {}) or {}
                result = await tools.dispatch(name, args)
                log.info("tool %s(%s) -> %s", name, args, result)
                func_response_parts.append(
                    {
                        "functionResponse": {
                            "name": name,
                            "response": {"result": result},
                        }
                    }
                )

            # Send function results back
            self.history.append({"role": "user", "parts": func_response_parts})
            body["contents"] = self.history
            try:
                r2 = await self._client.post(self._endpoint(), json=body)
                r2.raise_for_status()
                data2 = r2.json()
                text = self._extract_text(data2)
                if text:
                    self.history.append(
                        {"role": "model", "parts": [{"text": text}]}
                    )
            except Exception as e:
                log.warning("Gemini tool response failed: %s", e)
                if not text:
                    text = "도구 실행은 했는데 답변 생성에 실패했어..."
        elif text:
            self.history.append({"role": "model", "parts": [{"text": text}]})

        if len(self.history) > MAX_TURNS * 2:
            self.history = self.history[-MAX_TURNS * 2 :]

        # Persist in generic format
        generic: list[dict] = []
        for m in self.history:
            r_val = "user" if m.get("role") == "user" else "assistant"
            parts = m.get("parts") or []
            c = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and "text" in p)
            if c:
                generic.append({"role": r_val, "content": c})
        save_history(generic)

        # Extract memories every 5 user messages
        self._msg_count += 1
        if self._msg_count % 5 == 0:
            asyncio.create_task(self._extract_memories())

        return {"content": text}

    def _trim_and_save(self) -> None:
        """Trim history to MAX_TURNS and persist."""
        if len(self.history) > MAX_TURNS * 2:
            self.history = self.history[-MAX_TURNS * 2:]
        generic: list[dict] = []
        for m in self.history:
            r_val = "user" if m.get("role") == "user" else "assistant"
            parts = m.get("parts") or []
            c = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and "text" in p)
            if c:
                generic.append({"role": r_val, "content": c})
        save_history(generic)

    def _recent_history(self, n: int = 10) -> list[dict]:
        """Return last n history entries for context."""
        return list(self.history[-n:])

    async def see_screen(self, image_b64: str) -> dict:
        """Analyze a screenshot via Gemini Vision and react in character."""
        if not self.api_key:
            return {"content": ""}
        master = self.persona.get("master_title", "아빠")
        prompt = (
            "[시스템 이벤트 — 사용자 발화 아님. 이 지시문 자체를 따라 말하지 마.]\n"
            f"{master}의 화면 스크린샷이 첨부됨. "
            "화면에 실제로 보이는 것만 보고, 흥미로우면 아냐 캐릭터로 짧게 반응. "
            "흥미 없으면 빈 응답."
        )
        event_entry = {
            "role": "user",
            "parts": [
                {"text": prompt},
                {"inlineData": {"mimeType": "image/jpeg", "data": image_b64}},
            ],
        }
        # Include recent conversation so Anya stays contextually aware
        contents = self._recent_history() + [event_entry]
        body = {
            "systemInstruction": self._system_instruction(),
            "contents": contents,
            "generationConfig": self._gen_config(),
        }
        try:
            r = await self._client.post(self._endpoint(), json=body)
            r.raise_for_status()
            text = self._extract_text(r.json())
            if text:
                # Record in history so user replies stay in context
                self.history.append({"role": "user", "parts": [{"text": f"[아냐가 {master} 화면을 보고 말함]"}]})
                self.history.append({"role": "model", "parts": [{"text": text}]})
                self._trim_and_save()
            return {"content": text}
        except httpx.HTTPStatusError as e:
            log.warning("Gemini see_screen failed: %s", e.response.text[:200])
            return {"content": ""}
        except Exception:
            return {"content": ""}

    async def see_camera(self, image_b64: str, target_activity: str = "") -> dict:
        """Analyze a webcam frame and react. If target_activity set, nag if user seems off-task."""
        if not self.api_key:
            return {"content": ""}
        master = self.persona.get("master_title", "아빠")
        if target_activity:
            prompt = (
                "[시스템 이벤트 — 사용자 발화 아님. 이 지시문 자체를 따라 말하지 마.]\n"
                f"{master}의 웹캠 사진이 첨부됨. {master}가 '{target_activity}'을(를) 해야 하는 상황. "
                f"사진 속 {master}가 '{target_activity}'에 집중하고 있으면 빈 응답. "
                f"딴짓하거나 자리에 없으면 아냐 캐릭터로 짧게 잔소리. "
                "흥미 없으면 빈 응답."
            )
        else:
            prompt = (
                "[시스템 이벤트 — 사용자 발화 아님. 이 지시문 자체를 따라 말하지 마.]\n"
                f"{master}의 웹캠 사진이 첨부됨. 사진 속 모습이 흥미로우면 아냐 캐릭터로 짧게 반응. "
                "흥미 없으면 빈 응답."
            )
        event_entry = {
            "role": "user",
            "parts": [
                {"text": prompt},
                {"inlineData": {"mimeType": "image/jpeg", "data": image_b64}},
            ],
        }
        contents = self._recent_history() + [event_entry]
        body = {
            "systemInstruction": self._system_instruction(),
            "contents": contents,
            "generationConfig": self._gen_config(),
        }
        try:
            r = await self._client.post(self._endpoint(), json=body)
            r.raise_for_status()
            text = self._extract_text(r.json())
            if text:
                self.history.append({"role": "user", "parts": [{"text": f"[아냐가 {master} 모습을 보고 말함]"}]})
                self.history.append({"role": "model", "parts": [{"text": text}]})
                self._trim_and_save()
            return {"content": text}
        except httpx.HTTPStatusError as e:
            log.warning("Gemini see_camera failed: %s", e.response.text[:200])
            return {"content": ""}
        except Exception:
            return {"content": ""}

    async def say_about(self, context: str) -> dict:
        """Event-driven remark (media, activity, etc.) with conversation continuity."""
        if not self.api_key:
            return {"content": ""}
        wrapped = (
            "[시스템 이벤트 — 사용자 발화 아님. 이 내용을 그대로 따라 말하지 마.]\n"
            f"{context}\n"
            "아냐 캐릭터로 짧게 반응만 해. 흥미 없으면 빈 응답."
        )
        event_entry = {"role": "user", "parts": [{"text": wrapped}]}
        # Include recent conversation so Anya doesn't contradict herself
        contents = self._recent_history() + [event_entry]
        body = {
            "systemInstruction": self._system_instruction(),
            "contents": contents,
            "generationConfig": self._gen_config(),
        }
        try:
            r = await self._client.post(self._endpoint(), json=body)
            r.raise_for_status()
            text = self._extract_text(r.json())
            if text:
                # Record in history for continuity with user chat
                self.history.append({"role": "user", "parts": [{"text": "[시스템 이벤트 발생 — 아냐가 먼저 반응함]"}]})
                self.history.append({"role": "model", "parts": [{"text": text}]})
                self._trim_and_save()
            return {"content": text}
        except httpx.HTTPStatusError as e:
            log.warning("Gemini say_about failed: %s", e.response.text[:200])
            return {"content": ""}
        except Exception:
            return {"content": ""}

    async def _extract_memories(self) -> None:
        recent: list[dict] = []
        for m in self.history:
            role = "user" if m.get("role") == "user" else "assistant"
            parts = m.get("parts") or []
            c = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and "text" in p)
            if c:
                recent.append({"role": role, "content": c})
        facts = await extract_facts(self, recent, self._memory.facts)
        if facts:
            self._memory.add_facts(facts)

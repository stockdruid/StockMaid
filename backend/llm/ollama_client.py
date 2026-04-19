import asyncio
import logging

import httpx

from ..config import CONFIG
from ..memory.extractor import extract_facts
from ..memory.store import get_store
from ..persona import load_persona
from .history import MAX_TURNS, load_history, save_history
from .tool_defs import TOOL_SCHEMA

log = logging.getLogger("maid.llm")


class OllamaClient:
    def __init__(self) -> None:
        cfg = CONFIG["llm"]
        self.base_url = cfg["base_url"].rstrip("/")
        self.model = cfg["model"]
        self.temperature = cfg["temperature"]
        self.persona = load_persona()
        self._memory = get_store()
        self.history: list[dict] = [
            {"role": "system", "content": self._build_system_prompt()}
        ]
        for msg in load_history():
            if msg.get("role") in ("user", "assistant") and msg.get("content"):
                self.history.append({"role": msg["role"], "content": msg["content"]})
        self._client = httpx.AsyncClient(timeout=120)
        self._msg_count = 0

    def _build_system_prompt(self) -> str:
        base = self.persona["system_prompt"]
        mem_block = self._memory.get_prompt_block()
        return base + mem_block

    def reload_persona(self) -> None:
        self.persona = load_persona()
        prompt = self._build_system_prompt()
        if self.history and self.history[0].get("role") == "system":
            self.history[0]["content"] = prompt
        else:
            self.history.insert(0, {"role": "system", "content": prompt})

    def _refresh_memory_in_prompt(self) -> None:
        prompt = self._build_system_prompt()
        if self.history and self.history[0].get("role") == "system":
            self.history[0]["content"] = prompt

    async def chat(self, user_text: str) -> dict:
        self._refresh_memory_in_prompt()
        self.history.append({"role": "user", "content": user_text})
        body = {
            "model": self.model,
            "messages": self.history,
            "stream": False,
            "options": {"temperature": self.temperature},
        }
        use_tools = getattr(self, "_tools_ok", True)
        if use_tools:
            body["tools"] = TOOL_SCHEMA
        try:
            r = await self._client.post(f"{self.base_url}/api/chat", json=body)
            if r.status_code != 200 and use_tools and "does not support tools" in r.text:
                self._tools_ok = False
                body.pop("tools", None)
                r = await self._client.post(f"{self.base_url}/api/chat", json=body)
            r.raise_for_status()
            data = r.json()
        except Exception:
            self.history.pop()
            return {"content": "[sad] 으으... 연결이 안 돼. 잠깐만 기다려줘."}
        msg = data.get("message", {})
        self.history.append(msg)
        if len(self.history) > 1 + MAX_TURNS * 2:
            self.history = self.history[:1] + self.history[-MAX_TURNS * 2 :]
        save_history(
            [
                {"role": m.get("role", ""), "content": m.get("content", "")}
                for m in self.history[1:]
                if m.get("role") in ("user", "assistant")
            ]
        )
        # Extract memories every 5 user messages
        self._msg_count += 1
        if self._msg_count % 5 == 0:
            asyncio.create_task(self._extract_memories())
        return msg

    def _trim_and_save(self) -> None:
        """Trim history and persist."""
        if len(self.history) > 1 + MAX_TURNS * 2:
            self.history = self.history[:1] + self.history[-MAX_TURNS * 2:]
        save_history(
            [
                {"role": m.get("role", ""), "content": m.get("content", "")}
                for m in self.history[1:]
                if m.get("role") in ("user", "assistant")
            ]
        )

    async def say_about(self, context: str) -> dict:
        # Include recent history for conversation continuity
        recent = [m for m in self.history[-10:] if m.get("role") != "system"]
        wrapped = (
            "[시스템 이벤트 — 사용자 발화 아님. 이 내용을 그대로 따라 말하지 마.]\n"
            f"{context}\n"
            "아냐 캐릭터로 짧게 반응만 해. 흥미 없으면 빈 응답."
        )
        messages = [
            {"role": "system", "content": self.persona["system_prompt"]},
            *recent,
            {"role": "user", "content": wrapped},
        ]
        try:
            r = await self._client.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "stream": False,
                    "options": {"temperature": self.temperature},
                },
            )
            r.raise_for_status()
            msg = r.json().get("message", {})
            text = msg.get("content", "")
            if text:
                # Record in history for continuity with user chat
                self.history.append({"role": "user", "content": "[시스템 이벤트 발생 — 아냐가 먼저 반응함]"})
                self.history.append({"role": "assistant", "content": text})
                self._trim_and_save()
            return msg
        except Exception:
            return {"content": ""}

    async def _extract_memories(self) -> None:
        recent = [
            {"role": m.get("role", ""), "content": m.get("content", "")}
            for m in self.history[1:]
            if m.get("role") in ("user", "assistant") and m.get("content")
        ]
        facts = await extract_facts(self, recent, self._memory.facts)
        if facts:
            self._memory.add_facts(facts)
            self._refresh_memory_in_prompt()

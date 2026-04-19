"""Anthropic Claude REST client with tool use and memory support."""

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
from .tool_defs import to_claude_tools

log = logging.getLogger("maid.llm")


class ClaudeClient:
    """Anthropic Messages API client."""

    def __init__(self) -> None:
        cfg = CONFIG["llm"]
        ccfg = CONFIG.get("claude", {}) or {}
        self.api_key = os.environ.get("ANTHROPIC_API_KEY", "") or ccfg.get("api_key", "")
        self.model = ccfg.get("model", "claude-sonnet-4-20250514")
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
            self.history.append({"role": role, "content": content})
        self._client = httpx.AsyncClient(timeout=120)
        self._msg_count = 0

    def reload_persona(self) -> None:
        self.persona = load_persona()

    def _system_prompt(self) -> str:
        base = self.persona["system_prompt"]
        mem_block = self._memory.get_prompt_block()
        return base + mem_block

    @staticmethod
    def _extract_text(data: dict) -> str:
        try:
            blocks = data.get("content") or []
            return "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
        except Exception:
            return ""

    @staticmethod
    def _extract_tool_uses(data: dict) -> list[dict]:
        try:
            blocks = data.get("content") or []
            return [b for b in blocks if b.get("type") == "tool_use"]
        except Exception:
            return []

    async def _call_api(self, messages: list[dict], use_tools: bool = True) -> dict:
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        body = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": self._system_prompt(),
            "messages": messages,
            "temperature": self.temperature,
        }
        if use_tools:
            body["tools"] = to_claude_tools()
        r = await self._client.post(
            "https://api.anthropic.com/v1/messages",
            headers=headers,
            json=body,
        )
        r.raise_for_status()
        return r.json()

    async def chat(self, user_text: str) -> dict:
        if not self.api_key:
            return {"content": "[Anthropic] API 키가 설정되지 않았습니다."}

        self.history.append({"role": "user", "content": user_text})

        try:
            data = await self._call_api(self.history)
        except httpx.HTTPStatusError as e:
            self.history.pop()
            err = e.response.text[:500].lower()
            if "api key" in err or "authentication" in err:
                return {"content": "[sad] 으으... API 키가 만료됐나 봐. 설정에서 확인해줘!"}
            if e.response.status_code == 400:
                log.warning("Claude 400 with tools, retrying without: %s", err[:200])
                try:
                    self.history.append({"role": "user", "content": user_text})
                    data = await self._call_api(self.history, use_tools=False)
                except Exception:
                    self.history.pop()
                    return {"content": "[sad] 으으... 뭔가 오류가 났어..."}
            else:
                return {"content": "[sad] 으으... 뭔가 오류가 났어..."}
        except Exception:
            self.history.pop()
            return {"content": "[sad] 연결이 안 돼... 잠깐만 기다려줘."}

        tool_uses = self._extract_tool_uses(data)
        text = self._extract_text(data)

        if tool_uses:
            from .. import tools

            # Add assistant response with tool_use blocks to history
            self.history.append({"role": "assistant", "content": data["content"]})

            # Execute tools and build tool_result blocks
            tool_results = []
            for tu in tool_uses:
                name = tu.get("name", "")
                args = tu.get("input", {}) or {}
                result = await tools.dispatch(name, args)
                log.info("tool %s(%s) -> %s", name, args, result)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tu["id"],
                    "content": result,
                })

            # Send tool results back
            self.history.append({"role": "user", "content": tool_results})
            try:
                data2 = await self._call_api(self.history, use_tools=False)
                text = self._extract_text(data2)
                if text:
                    self.history.append({"role": "assistant", "content": text})
            except Exception as e:
                log.warning("Claude tool response failed: %s", e)
                if not text:
                    text = "도구 실행은 했는데 답변 생성에 실패했어..."
        elif text:
            self.history.append({"role": "assistant", "content": text})

        # Trim history
        if len(self.history) > MAX_TURNS * 2:
            self.history = self.history[-MAX_TURNS * 2:]

        # Persist in generic format
        generic: list[dict] = []
        for m in self.history:
            content = m.get("content", "")
            if isinstance(content, list):
                content = "".join(
                    b.get("text", "") for b in content
                    if isinstance(b, dict) and b.get("type") == "text"
                )
            if content and m.get("role") in ("user", "assistant"):
                generic.append({"role": m["role"], "content": content})
        save_history(generic)

        # Extract memories every 5 user messages
        self._msg_count += 1
        if self._msg_count % 5 == 0:
            asyncio.create_task(self._extract_memories())

        return {"content": text}

    def _trim_and_save(self) -> None:
        """Trim history and persist."""
        if len(self.history) > MAX_TURNS * 2:
            self.history = self.history[-MAX_TURNS * 2:]
        generic: list[dict] = []
        for m in self.history:
            content = m.get("content", "")
            if isinstance(content, list):
                content = "".join(
                    b.get("text", "") for b in content
                    if isinstance(b, dict) and b.get("type") == "text"
                )
            if content and m.get("role") in ("user", "assistant"):
                generic.append({"role": m["role"], "content": content})
        save_history(generic)

    async def say_about(self, context: str) -> dict:
        if not self.api_key:
            return {"content": ""}
        # Include recent history for conversation continuity
        recent = list(self.history[-10:])
        wrapped = (
            "[시스템 이벤트 — 사용자 발화 아님. 이 내용을 그대로 따라 말하지 마.]\n"
            f"{context}\n"
            "아냐 캐릭터로 짧게 반응만 해. 흥미 없으면 빈 응답."
        )
        messages = recent + [{"role": "user", "content": wrapped}]
        # Ensure messages alternate user/assistant (Claude API requirement)
        if messages and messages[0].get("role") == "assistant":
            messages = messages[1:]
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        body = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": self._system_prompt(),
            "messages": messages,
            "temperature": self.temperature,
        }
        try:
            r = await self._client.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=body,
            )
            r.raise_for_status()
            text = self._extract_text(r.json())
            if text:
                # Record in history for continuity with user chat
                self.history.append({"role": "user", "content": "[시스템 이벤트 발생 — 아냐가 먼저 반응함]"})
                self.history.append({"role": "assistant", "content": text})
                self._trim_and_save()
            return {"content": text}
        except httpx.HTTPStatusError as e:
            log.warning("Claude say_about failed: %s", e.response.text[:200])
            return {"content": ""}
        except Exception:
            return {"content": ""}

    async def _extract_memories(self) -> None:
        recent: list[dict] = []
        for m in self.history:
            content = m.get("content", "")
            if isinstance(content, list):
                content = "".join(
                    b.get("text", "") for b in content
                    if isinstance(b, dict) and b.get("type") == "text"
                )
            if content and m.get("role") in ("user", "assistant"):
                recent.append({"role": m["role"], "content": content})
        facts = await extract_facts(self, recent, self._memory.facts)
        if facts:
            self._memory.add_facts(facts)

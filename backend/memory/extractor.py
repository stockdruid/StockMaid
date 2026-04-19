"""Extract memorable facts from conversation using LLM."""

import json
import logging
import re

log = logging.getLogger("maid.memory")

EXTRACT_PROMPT = """\
다음 대화에서 사용자에 대해 새로 알게 된 사실을 추출해.
이름, 취향, 습관, 감정상태, 관계, 직업, 반려동물, 좋아하는 것/싫어하는 것 등.

이미 알고 있는 사실:
{known_facts}

최근 대화:
{conversation}

새로운 사실만 JSON 배열로 반환해. 이미 알고 있는 건 제외.
형식: [{{"fact": "사실 내용", "category": "preference|habit|info|relationship"}}]
새로운 사실이 없으면 빈 배열 [] 반환.
반드시 유효한 JSON만 출력해. 다른 텍스트 없이."""


async def extract_facts(
    llm_client, recent_messages: list[dict], known_facts: list[dict]
) -> list[dict]:
    if len(recent_messages) < 4:
        return []

    conv_lines = []
    for m in recent_messages[-10:]:
        role = "사용자" if m.get("role") in ("user",) else "아냐"
        content = m.get("content", "")
        if content:
            conv_lines.append(f"{role}: {content}")

    if not conv_lines:
        return []

    known = (
        "\n".join(f"- {f['fact']}" for f in known_facts) if known_facts else "(없음)"
    )
    prompt = EXTRACT_PROMPT.format(
        known_facts=known, conversation="\n".join(conv_lines)
    )

    try:
        msg = await llm_client.say_about(prompt)
        text = (msg.get("content") or "").strip()
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if match:
            facts = json.loads(match.group())
            if isinstance(facts, list):
                valid = [f for f in facts if isinstance(f, dict) and f.get("fact")]
                log.info("Extracted %d facts from conversation", len(valid))
                return valid
    except Exception as e:
        log.warning("Memory extraction failed: %s", e)
    return []

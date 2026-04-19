"""JSON-based persistent memory for user facts and preferences."""

import json
import logging
import sys
from datetime import datetime
from pathlib import Path

log = logging.getLogger("maid.memory")


def _memory_dir() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent.parent.parent
    d = base / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


class MemoryStore:
    def __init__(self) -> None:
        self._path = _memory_dir() / "user_memory.json"
        self.facts: list[dict] = []
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            self.facts = data.get("facts", [])
            log.info("Loaded %d memory facts", len(self.facts))
        except Exception:
            self.facts = []

    def save(self) -> None:
        data = {"facts": self.facts, "updated_at": datetime.now().isoformat()}
        self._path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def add_facts(self, new_facts: list[dict]) -> int:
        existing = {f["fact"].strip().lower() for f in self.facts}
        added = 0
        for f in new_facts:
            text = f.get("fact", "").strip()
            if not text or text.lower() in existing:
                continue
            self.facts.append(
                {
                    "fact": text,
                    "category": f.get("category", "info"),
                    "added_at": datetime.now().isoformat(),
                }
            )
            existing.add(text.lower())
            added += 1
        if added > 0:
            self.save()
            log.info("Added %d new facts (total %d)", added, len(self.facts))
        return added

    def remove_fact(self, index: int) -> bool:
        if 0 <= index < len(self.facts):
            removed = self.facts.pop(index)
            self.save()
            log.info("Removed fact: %s", removed.get("fact"))
            return True
        return False

    def get_prompt_block(self) -> str:
        if not self.facts:
            return ""
        lines = [f"- {f['fact']}" for f in self.facts]
        return (
            "\n\n[사용자에 대해 기억하고 있는 것]\n"
            + "\n".join(lines)
            + "\n이 정보를 자연스럽게 대화에 활용해. 억지로 언급하지 말고, 맥락에 맞을 때만."
        )

    def get_all(self) -> list[dict]:
        return list(self.facts)

    def clear(self) -> None:
        self.facts = []
        self.save()


_store: MemoryStore | None = None


def get_store() -> MemoryStore:
    global _store
    if _store is None:
        _store = MemoryStore()
    return _store

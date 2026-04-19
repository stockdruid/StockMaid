import random
from pathlib import Path

import pygame

from ..config import CONFIG

_initialized = False


def _init() -> None:
    global _initialized
    if not _initialized:
        pygame.mixer.init()
        _initialized = True


def _scan() -> list[Path]:
    cfg = CONFIG["tools"]["music"]
    folder = Path(cfg["folder"])
    if not folder.exists():
        return []
    exts = set(cfg["extensions"])
    return [p for p in folder.rglob("*") if p.suffix.lower() in exts]


def play(query: str) -> str:
    _init()
    tracks = _scan()
    if not tracks:
        return "음악 폴더가 비어있어요, 마스터."
    if query:
        q = query.lower()
        hits = [t for t in tracks if q in t.stem.lower()]
        track = hits[0] if hits else random.choice(tracks)
    else:
        track = random.choice(tracks)
    pygame.mixer.music.load(str(track))
    pygame.mixer.music.play()
    return f"재생할게요: {track.stem}"


def stop() -> str:
    _init()
    pygame.mixer.music.stop()
    return "음악을 멈췄어요."

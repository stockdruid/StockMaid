import asyncio
import base64
import os
import tempfile

import pyttsx3

from ..config import CONFIG


class SapiClient:
    def __init__(self) -> None:
        cfg = CONFIG["tts"]
        self.voice_filter = (cfg.get("voice") or "").lower()  # substring match, e.g. "heami"
        self.rate = cfg.get("rate_wpm", 190)
        self.volume = cfg.get("volume", 1.0)

    def _synth_sync(self, text: str) -> bytes:
        engine = pyttsx3.init()
        engine.setProperty("rate", self.rate)
        engine.setProperty("volume", self.volume)
        if self.voice_filter:
            for v in engine.getProperty("voices"):
                if self.voice_filter in (v.name or "").lower() or self.voice_filter in (v.id or "").lower():
                    engine.setProperty("voice", v.id)
                    break
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            engine.save_to_file(text, path)
            engine.runAndWait()
            with open(path, "rb") as f:
                return f.read()
        finally:
            try: os.remove(path)
            except Exception: pass

    async def synth(self, text: str) -> bytes:
        return await asyncio.get_event_loop().run_in_executor(None, self._synth_sync, text)

    async def synth_b64(self, text: str) -> str:
        return base64.b64encode(await self.synth(text)).decode("ascii")

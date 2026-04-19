import asyncio
import base64
import io

from gtts import gTTS

from ..config import CONFIG


class GTTSClient:
    def __init__(self) -> None:
        cfg = CONFIG["tts"]
        self.lang = cfg.get("lang", "ko")
        self.tld = cfg.get("tld", "com")
        self.slow = cfg.get("slow", False)

    def _synth_sync(self, text: str) -> bytes:
        buf = io.BytesIO()
        tts = gTTS(text=text, lang=self.lang, tld=self.tld, slow=self.slow)
        tts.write_to_fp(buf)
        return buf.getvalue()

    async def synth(self, text: str) -> bytes:
        return await asyncio.get_event_loop().run_in_executor(None, self._synth_sync, text)

    async def synth_b64(self, text: str) -> str:
        return base64.b64encode(await self.synth(text)).decode("ascii")

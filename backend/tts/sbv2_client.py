import base64
import httpx

from ..config import CONFIG


class SBV2Client:
    def __init__(self) -> None:
        cfg = CONFIG["tts"]
        self.base_url = cfg["base_url"].rstrip("/")
        self.model_name = cfg["model_name"]
        self.speaker_id = cfg["speaker_id"]
        self.language = cfg["language"]
        self.speed = cfg["speed"]
        self._client = httpx.AsyncClient(timeout=60)

    async def synth(self, text: str) -> bytes:
        params = {
            "text": text,
            "model_name": self.model_name,
            "speaker_id": self.speaker_id,
            "language": self.language,
            "length": 1.0 / self.speed,
        }
        r = await self._client.get(f"{self.base_url}/voice", params=params)
        r.raise_for_status()
        return r.content

    async def synth_b64(self, text: str) -> str:
        return base64.b64encode(await self.synth(text)).decode("ascii")

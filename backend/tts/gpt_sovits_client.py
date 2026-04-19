import asyncio
import base64

import httpx

from ..config import CONFIG


class GPTSoVITSClient:
    def __init__(self) -> None:
        cfg = CONFIG["tts"]
        self.base_url = cfg.get("base_url", "http://127.0.0.1:9880").rstrip("/")
        self.ref_audio_path = cfg["ref_audio_path"]
        self.prompt_text = cfg["prompt_text"]
        self.prompt_lang = cfg.get("prompt_lang", "ko")
        self.text_lang = cfg.get("text_lang", "ko")
        self.top_k = cfg.get("top_k", 5)
        self.top_p = cfg.get("top_p", 1.0)
        self.temperature = cfg.get("temperature", 1.0)
        self.speed_factor = cfg.get("speed_factor", 1.0)
        self.text_split_method = cfg.get("text_split_method", "cut5")
        self.batch_size = cfg.get("batch_size", 1)
        self.media_type = cfg.get("media_type", "wav")

    async def synth(self, text: str) -> bytes:
        payload = {
            "text": text,
            "text_lang": self.text_lang,
            "ref_audio_path": self.ref_audio_path,
            "prompt_text": "",
            "prompt_lang": self.prompt_lang,
            "top_k": self.top_k,
            "top_p": self.top_p,
            "temperature": self.temperature,
            "text_split_method": self.text_split_method,
            "batch_size": self.batch_size,
            "speed_factor": self.speed_factor,
            "streaming_mode": False,
            "media_type": self.media_type,
            "ref_free": True,
        }
        async with httpx.AsyncClient(timeout=120.0) as client:
            r = await client.post(f"{self.base_url}/tts", json=payload)
            if r.status_code != 200:
                raise RuntimeError(f"gpt-sovits {r.status_code}: {r.text}")
            return r.content

    async def synth_b64(self, text: str) -> str:
        return base64.b64encode(await self.synth(text)).decode("ascii")

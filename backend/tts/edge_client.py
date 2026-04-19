import base64
import edge_tts

from ..config import CONFIG


class EdgeTTSClient:
    def __init__(self) -> None:
        cfg = CONFIG["tts"]
        self.voice = cfg.get("voice", "en-US-AnaNeural")
        self.rate = cfg.get("rate", "+0%")
        self.pitch = cfg.get("pitch_str", "+0Hz")

    async def synth(self, text: str) -> bytes:
        comm = edge_tts.Communicate(
            text=text,
            voice=self.voice,
            rate=self.rate,
            pitch=self.pitch,
        )
        audio = bytearray()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])
        return bytes(audio)

    async def synth_b64(self, text: str) -> str:
        return base64.b64encode(await self.synth(text)).decode("ascii")

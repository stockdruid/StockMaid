"""Screen watcher. Captures periodic screenshots and emits 'screen.captured' on the bus."""
import asyncio
import base64
import io
import logging

import mss
from PIL import Image

from ..bus import bus

log = logging.getLogger("maid.screen")

_TARGET_HEIGHT = 720
_JPEG_QUALITY = 60


def list_monitors() -> list[dict]:
    """Return available monitors: [{index, width, height, left, top}, ...]."""
    with mss.mss() as sct:
        result = []
        for i, m in enumerate(sct.monitors):
            if i == 0:
                continue  # index 0 is "all monitors combined"
            result.append({
                "index": i,
                "width": m["width"],
                "height": m["height"],
                "left": m["left"],
                "top": m["top"],
            })
        return result


def _capture_and_encode(monitor_index: int = 1) -> str | None:
    """Grab specified monitor, resize to 720p, return base64-encoded JPEG."""
    try:
        with mss.mss() as sct:
            if monitor_index < 1 or monitor_index >= len(sct.monitors):
                monitor_index = 1
            monitor = sct.monitors[monitor_index]
            raw = sct.grab(monitor)
            img = Image.frombytes("RGB", (raw.width, raw.height), raw.rgb)

        ratio = _TARGET_HEIGHT / img.height
        new_w = int(img.width * ratio)
        img = img.resize((new_w, _TARGET_HEIGHT), Image.LANCZOS)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=_JPEG_QUALITY)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception as e:
        log.warning("screen capture failed: %s", e)
        return None


class ScreenWatcher:
    def __init__(
        self,
        interval_sec: float = 30.0,
        cooldown_sec: float = 60.0,
        monitor_index: int = 1,
    ) -> None:
        self.interval_sec = interval_sec
        self.cooldown_sec = cooldown_sec
        self.monitor_index = monitor_index
        self.enabled = True
        self._last_emit_t: float = 0.0

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        await asyncio.sleep(20)  # wait for startup
        while True:
            try:
                if self.enabled:
                    now = loop.time()
                    if (now - self._last_emit_t) >= self.cooldown_sec:
                        b64 = await loop.run_in_executor(
                            None, _capture_and_encode, self.monitor_index
                        )
                        if b64:
                            self._last_emit_t = loop.time()
                            await bus.emit("screen.captured", {"image_b64": b64})
            except Exception as e:
                log.warning("screen watcher error: %s", e)
            await asyncio.sleep(self.interval_sec)

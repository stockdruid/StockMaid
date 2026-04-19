"""Camera watcher. Captures periodic webcam frames and emits 'camera.captured' on the bus."""
import asyncio
import base64
import io
import logging

from PIL import Image

from ..bus import bus

log = logging.getLogger("maid.camera")

_TARGET_HEIGHT = 480
_JPEG_QUALITY = 60


def list_cameras(max_probe: int = 4) -> list[dict]:
    """Probe device indices 0..max_probe-1 and return which open successfully."""
    try:
        import cv2
    except ImportError:
        return []
    result = []
    for i in range(max_probe):
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        ok = cap.isOpened()
        if ok:
            result.append({"index": i, "name": f"Camera {i}"})
        cap.release()
    return result


def _capture_and_encode(device_index: int = 0) -> str | None:
    """Grab one frame from the webcam, encode as base64 JPEG."""
    try:
        import cv2
    except ImportError:
        log.warning("cv2 not available; camera disabled")
        return None
    cap = cv2.VideoCapture(device_index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        log.warning("camera %d not available", device_index)
        cap.release()
        return None
    try:
        # Throw away first couple frames to let auto-exposure settle.
        for _ in range(3):
            cap.read()
        ok, frame = cap.read()
        if not ok or frame is None:
            return None
        # cv2 uses BGR; convert to RGB for PIL.
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(frame_rgb)
        ratio = _TARGET_HEIGHT / img.height
        new_w = int(img.width * ratio)
        img = img.resize((new_w, _TARGET_HEIGHT), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=_JPEG_QUALITY)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception as e:
        log.warning("camera capture failed: %s", e)
        return None
    finally:
        cap.release()


class CameraWatcher:
    def __init__(
        self,
        interval_sec: float = 60.0,
        cooldown_sec: float = 180.0,
        device_index: int = 0,
        target_activity: str = "",
    ) -> None:
        self.interval_sec = interval_sec
        self.cooldown_sec = cooldown_sec
        self.device_index = device_index
        self.target_activity = target_activity
        self.enabled = False
        self._last_emit_t: float = 0.0

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        await asyncio.sleep(25)
        while True:
            try:
                if self.enabled:
                    now = loop.time()
                    if (now - self._last_emit_t) >= self.cooldown_sec:
                        b64 = await loop.run_in_executor(
                            None, _capture_and_encode, self.device_index
                        )
                        if b64:
                            self._last_emit_t = loop.time()
                            await bus.emit(
                                "camera.captured",
                                {"image_b64": b64, "target_activity": self.target_activity},
                            )
            except Exception as e:
                log.warning("camera watcher error: %s", e)
            await asyncio.sleep(self.interval_sec)

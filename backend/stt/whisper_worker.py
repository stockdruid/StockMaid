import asyncio
import logging
import threading
from queue import Queue

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

from ..bus import bus
from ..config import CONFIG

log = logging.getLogger("maid.stt")

# Try to load webrtcvad for better voice detection; fall back to RMS
try:
    import webrtcvad

    _HAS_WEBRTCVAD = True
    log.info("webrtcvad loaded — using WebRTC VAD")
except ImportError:
    _HAS_WEBRTCVAD = False
    log.warning("webrtcvad not installed — falling back to RMS VAD")


class WhisperWorker:
    def __init__(self) -> None:
        cfg = CONFIG["stt"]
        self.sample_rate = cfg["sample_rate"]
        self.language = cfg["language"]
        self.mode = cfg.get("mode", "vad")
        self.device_index = cfg.get("input_device", None)  # None = system default
        vad_cfg = cfg.get("vad", {}) or {}
        self.vad_threshold = float(vad_cfg.get("threshold", 0.02))
        self.vad_aggressiveness = int(vad_cfg.get("aggressiveness", 2))
        self.silence_ms = int(vad_cfg.get("silence_ms", 800))
        self.min_speech_ms = int(vad_cfg.get("min_speech_ms", 400))
        self.max_speech_ms = int(vad_cfg.get("max_speech_ms", 15000))
        self._model_cfg = {
            "size": cfg["model"],
            "device": cfg["device"],
            "compute_type": cfg["compute_type"],
        }
        self.model = None  # preloaded in preload_model()
        self._audio_q: Queue[np.ndarray] = Queue()
        self._recording = False
        self._frames: list[np.ndarray] = []
        self.muted = False

        # WebRTC VAD instance
        if _HAS_WEBRTCVAD:
            self._vad = webrtcvad.Vad(self.vad_aggressiveness)
        else:
            self._vad = None

    def preload_model(self) -> None:
        """Load Whisper model eagerly at startup (called from lifespan)."""
        self._ensure_model()

    def _ensure_model(self) -> WhisperModel:
        if self.model is None:
            log.info("Loading Whisper model: %s (%s, %s)...",
                     self._model_cfg["size"], self._model_cfg["device"],
                     self._model_cfg["compute_type"])
            self.model = WhisperModel(
                self._model_cfg["size"],
                device=self._model_cfg["device"],
                compute_type=self._model_cfg["compute_type"],
            )
            log.info("Whisper model loaded.")
        return self.model

    # --- hotkey (push-to-talk) mode ---
    def start_recording(self) -> None:
        if self._recording or self.muted:
            return
        self._recording = True
        self._frames = []
        threading.Thread(target=self._capture_ptt, daemon=True).start()

    def stop_recording(self) -> None:
        self._recording = False

    def _capture_ptt(self) -> None:
        def callback(indata, frames, time_info, status):
            if self._recording:
                self._frames.append(indata.copy())

        with sd.InputStream(
            samplerate=self.sample_rate, channels=1, dtype="float32",
            device=self.device_index, callback=callback,
        ):
            while self._recording:
                sd.sleep(50)
        if self._frames:
            audio = np.concatenate(self._frames, axis=0).flatten()
            self._audio_q.put(audio)

    # --- always-on VAD mode ---
    def _is_speech_webrtc(self, mono: np.ndarray) -> bool:
        """Check if audio chunk contains speech using WebRTC VAD."""
        int16 = (mono * 32767).astype(np.int16)
        try:
            return self._vad.is_speech(int16.tobytes(), self.sample_rate)
        except Exception:
            # Fallback to RMS if webrtcvad fails (wrong frame size, etc.)
            rms = float(np.sqrt(np.mean(mono * mono) + 1e-9))
            return rms >= self.vad_threshold

    def _is_speech_rms(self, mono: np.ndarray) -> bool:
        """Fallback: check speech using simple RMS energy threshold."""
        rms = float(np.sqrt(np.mean(mono * mono) + 1e-9))
        return rms >= self.vad_threshold

    def _capture_vad(self) -> None:
        # WebRTC VAD requires 10/20/30ms frames at 16kHz
        chunk_ms = 30
        chunk_samples = int(self.sample_rate * chunk_ms / 1000)  # 480
        silence_needed = max(1, self.silence_ms // chunk_ms)
        min_chunks = max(1, self.min_speech_ms // chunk_ms)
        max_chunks = max(min_chunks + 1, self.max_speech_ms // chunk_ms)

        is_speech = (
            self._is_speech_webrtc if self._vad else self._is_speech_rms
        )

        state = {"buf": [], "silence": 0, "in_speech": False}

        def flush():
            if len(state["buf"]) >= min_chunks:
                audio = np.concatenate(state["buf"], axis=0).flatten()
                dur = audio.size / self.sample_rate
                log.info("VAD flush: dur=%.2fs chunks=%d", dur, len(state["buf"]))
                self._audio_q.put(audio)
            state["buf"] = []
            state["silence"] = 0
            state["in_speech"] = False

        def cb(indata, frames, time_info, status):
            if self.muted:
                state["buf"] = []
                state["silence"] = 0
                state["in_speech"] = False
                return
            mono = indata[:, 0] if indata.ndim > 1 else indata.flatten()
            if is_speech(mono):
                state["in_speech"] = True
                state["silence"] = 0
                state["buf"].append(mono.copy())
                if len(state["buf"]) >= max_chunks:
                    flush()
            elif state["in_speech"]:
                state["buf"].append(mono.copy())
                state["silence"] += 1
                if state["silence"] >= silence_needed:
                    flush()

        with sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=chunk_samples,
            device=self.device_index,
            callback=cb,
        ):
            while True:
                sd.sleep(200)

    def _drain_queue(self) -> None:
        """Discard all pending audio chunks (e.g. after crash/restart)."""
        dropped = 0
        while not self._audio_q.empty():
            try:
                self._audio_q.get_nowait()
                dropped += 1
            except Exception:
                break
        if dropped:
            log.info("Drained %d stale audio chunks from queue", dropped)

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        self._drain_queue()  # clear stale audio from previous crash
        if self.mode == "vad":
            threading.Thread(target=self._capture_vad, daemon=True).start()
        while True:
            audio = await loop.run_in_executor(None, self._audio_q.get)
            # Normalize quiet mic input — cap gain to avoid amplifying noise
            peak = float(np.max(np.abs(audio))) if audio.size else 0.0
            if peak < 1e-4:
                log.debug("Skipping near-silent audio (peak=%.6f)", peak)
                continue  # too quiet, probably noise
            gain = min(10.0, 0.9 / peak)
            if gain > 1.0:
                audio = np.clip(audio * gain, -1.0, 1.0).astype(np.float32)
                log.info("STT gain x%.1f", gain)
            model = await loop.run_in_executor(None, self._ensure_model)
            segments, info = await loop.run_in_executor(
                None,
                lambda: model.transcribe(
                    audio,
                    language=self.language,
                    beam_size=5,
                    vad_filter=True,
                    condition_on_previous_text=False,
                    no_speech_threshold=0.6,
                    log_prob_threshold=-1.0,
                    compression_ratio_threshold=2.4,
                    temperature=0.0,
                    initial_prompt="일상 대화. 호호와 주인님의 캐주얼한 한국어 대화.",
                ),
            )
            segs = list(segments)
            text = " ".join(s.text.strip() for s in segs).strip()
            if not text or len(text) < 2 or self.muted:
                continue
            if _is_hallucination(text):
                continue
            await bus.emit("stt.transcript", {"text": text})


# Known Korean whisper hallucinations on silence/noise.
_HALLUCINATION_PATTERNS = [
    "MBC 뉴스",
    "KBS 뉴스",
    "SBS 뉴스",
    "JTBC 뉴스",
    "YTN",
    "뉴스룸",
    "뉴스데스크",
    "이 시각 세계",
    "이 시각 ",
    "지금까지",
    "시청해주셔서 감사",
    "시청해 주셔서 감사",
    "구독과 좋아요",
    "구독 좋아요",
    "이 영상은",
    "자막 제공",
    "한글자막",
    "번역 및 자막",
    "아멘",
]


def _is_hallucination(text: str) -> bool:
    t = text.strip()
    for pat in _HALLUCINATION_PATTERNS:
        if pat in t:
            return True
    if len(t) < 2:
        return True
    return False

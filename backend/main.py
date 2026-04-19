"""Maid backend: FastAPI + WebSocket + STT/LLM/TTS pipeline + activity watcher."""

import asyncio
import json
import logging
import os
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .bus import bus
from .config import CONFIG, ROOT
from .llm.ollama_client import OllamaClient
from .llm.factory import make_llm_client
from .llm.motion_ai import pick_motion
from .live2d import scan_model
from .memory.store import get_store
from .stt.whisper_worker import WhisperWorker
from .tts.gpt_sovits_client import GPTSoVITSClient
from .watchers.activity import ActivityWatcher
from .watchers.media import MediaWatcher
from .watchers.screen import ScreenWatcher, list_monitors
from .watchers.camera import CameraWatcher, list_cameras
from . import tools

# --- File logging (crash 원인 추적용) ---
_log_dir = ROOT / "logs"
_log_dir.mkdir(exist_ok=True)
_file_handler = logging.FileHandler(_log_dir / "backend.log", encoding="utf-8")
_file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler(), _file_handler])
log = logging.getLogger("maid")


def _handle_task_exception(loop, context):
    exc = context.get("exception")
    msg = context.get("message", "")
    log.error("Unhandled asyncio exception: %s | %s", msg, exc, exc_info=exc)

clients: set[WebSocket] = set()
stt: WhisperWorker | None = None
llm = None  # OllamaClient | GeminiClient
tts: GPTSoVITSClient | None = None
screen_watcher: ScreenWatcher | None = None
camera_watcher: CameraWatcher | None = None

# Concurrency guards — prevent overlapping LLM+TTS pipelines
_reply_lock = asyncio.Lock()       # one reply pipeline at a time
_busy = False                       # True while processing transcript/activity/media

EMOTION_RE = re.compile(
    r"\s*\[(happy|sad|sleepy|angry|surprised|neutral)\]\s*(.*)",
    re.DOTALL | re.IGNORECASE,
)


async def broadcast(topic: str, payload: dict) -> None:
    msg = json.dumps({"topic": topic, "payload": payload}, ensure_ascii=False)
    dead = []
    for ws in clients:
        try:
            await ws.send_text(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        clients.discard(ws)


def _unmute_later(delay: float = 30.0) -> None:
    """Safety net — always unmute after max TTS duration even if client never signals end."""
    loop = asyncio.get_event_loop()
    def _do():
        if stt is not None:
            stt.muted = False
    loop.call_later(delay, _do)


async def emit_reply(content: str) -> None:
    """Parse emotion tag, sanitize text, broadcast, synthesize TTS. Mutes STT while speaking."""
    m = EMOTION_RE.match(content)
    if m:
        emotion, speak_text = m.group(1).lower(), m.group(2).strip()
    else:
        emotion, speak_text = "neutral", content
    speak_text = re.sub(r"\[[^\]]*\]", "", speak_text)
    speak_text = re.sub(r"\{[^}]*\}", "", speak_text)
    # Strip CJK ideographs (Hanja) — keep Hangul only for Korean TTS
    speak_text = re.sub(r"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]+", "", speak_text)
    speak_text = re.sub(r"\s+", " ", speak_text).strip()
    if not speak_text:
        return
    log.info("maid: %s", speak_text)
    await broadcast("maid.text", {"text": speak_text, "emotion": emotion})
    if stt is not None:
        stt.muted = True
    try:
        audio_b64 = await tts.synth_b64(speak_text)
        await broadcast(
            "maid.audio",
            {"audio_b64": audio_b64, "text": speak_text, "emotion": emotion},
        )
        _unmute_later(30.0)
    except Exception as e:
        log.warning("tts failed: %s", e)
        if stt is not None:
            stt.muted = False


async def on_transcript(p: dict) -> None:
    global _busy
    text = p["text"]
    log.info("user: %s", text)
    await broadcast("user.text", {"text": text})
    async with _reply_lock:
        _busy = True
        try:
            # Run chat and motion director in parallel
            chat_task = asyncio.create_task(llm.chat(text))
            motion_task = asyncio.create_task(pick_motion(text))
            msg = await chat_task
            try:
                motion = await motion_task
            except Exception as e:
                log.warning("motion pick failed: %s", e)
                motion = {"motion": None, "expression": None}
            if motion.get("motion") or motion.get("expression"):
                log.info("motion: %s", motion)
                await broadcast("live2d.motion", motion)
            content = msg.get("content", "")
            tool_calls = msg.get("tool_calls") or []
            for tc in tool_calls:
                fn = tc.get("function", {})
                name = fn.get("name", "")
                args = fn.get("arguments", {}) or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {}
                result = await tools.dispatch(name, args)
                llm.history.append({"role": "tool", "content": result})
                content = (content + " " + result).strip()

            # Inline tool call fallback: `[open_app name="spotify"]`
            inline_tool = re.search(r'\[(\w+)\s+(\w+\s*=\s*"[^"]*"(?:\s+\w+\s*=\s*"[^"]*")*)\]', content)
            if inline_tool and not tool_calls:
                tname = inline_tool.group(1)
                targs = {}
                for k, v in re.findall(r'(\w+)\s*=\s*"([^"]*)"', inline_tool.group(2)):
                    targs[k] = v
                try:
                    result = await tools.dispatch(tname, targs)
                    log.info("inline tool %s -> %s", tname, result)
                except Exception as e:
                    log.warning("inline tool failed: %s", e)

            if content:
                await emit_reply(content)
        finally:
            _busy = False


async def on_media(p: dict) -> None:
    """React when currently-playing track changes (Spotify, YouTube, etc.)."""
    if llm is None or tts is None:
        return
    if _busy or _reply_lock.locked():
        return  # don't interrupt active conversation
    if stt is not None and stt.muted:
        return
    status = p.get("status", "")
    title = p.get("title", "")
    artist = p.get("artist", "")
    app_name = (p.get("app") or "").split("!")[0]
    if status == "playing" and title:
        label = f"'{artist} - {title}'" if artist else f"'{title}'"
        context = f"{app_name}에서 {label} 곡이 재생되기 시작함."
    elif status == "paused":
        context = f"음악({title}) 일시정지됨."
    else:
        return
    async with _reply_lock:
        try:
            msg = await llm.say_about(context)
            content = (msg.get("content") or "").strip()
            if content:
                await emit_reply(content)
        except Exception as e:
            log.warning("media reply failed: %s", e)


async def on_activity(p: dict) -> None:
    """Proactive remark when user's foreground window changes."""
    if llm is None or tts is None:
        return
    if _busy or _reply_lock.locked():
        return  # don't interrupt active conversation
    if stt is not None and stt.muted:
        return  # don't interrupt current speech
    proc = p.get("proc", "")
    title = p.get("title", "")
    context = f"지금 '{proc}' 앱(창 제목: '{title}')이 열림."
    async with _reply_lock:
        try:
            msg = await llm.say_about(context)
            content = (msg.get("content") or "").strip()
            if content:
                await emit_reply(content)
        except Exception as e:
            log.warning("activity reply failed: %s", e)


async def on_timer(p: dict) -> None:
    """Fire when a set_timer tool expires."""
    message = p.get("message", "시간 다 됐어!")
    await emit_reply(f"[surprised] {message}")


async def on_screen(p: dict) -> None:
    """React to periodic screen capture via Gemini Vision."""
    if llm is None or tts is None:
        return
    if _busy or _reply_lock.locked():
        return
    if stt is not None and stt.muted:
        return
    if not hasattr(llm, "see_screen"):
        return
    image_b64 = p.get("image_b64", "")
    if not image_b64:
        return
    async with _reply_lock:
        try:
            msg = await llm.see_screen(image_b64)
            content = (msg.get("content") or "").strip()
            if content:
                await emit_reply(content)
        except Exception as e:
            log.warning("screen reply failed: %s", e)


async def on_camera(p: dict) -> None:
    """React to periodic webcam capture via Gemini Vision. Nags if off-task."""
    if llm is None or tts is None:
        return
    if _busy or _reply_lock.locked():
        return
    if stt is not None and stt.muted:
        return
    if not hasattr(llm, "see_camera"):
        return
    image_b64 = p.get("image_b64", "")
    if not image_b64:
        return
    target_activity = p.get("target_activity", "")
    async with _reply_lock:
        try:
            msg = await llm.see_camera(image_b64, target_activity)
            content = (msg.get("content") or "").strip()
            if content:
                await emit_reply(content)
        except Exception as e:
            log.warning("camera reply failed: %s", e)


def bind_hotkey() -> None:
    if CONFIG["stt"].get("mode", "vad") != "hotkey":
        return
    try:
        import keyboard
    except ImportError:
        log.warning("keyboard module not installed, hotkey disabled")
        return
    key = CONFIG["stt"]["hotkey"]
    keyboard.on_press_key(key, lambda _: stt.start_recording())
    keyboard.on_release_key(key, lambda _: stt.stop_recording())


async def _stt_loop() -> None:
    """Run STT with auto-restart on crash."""
    while True:
        try:
            await stt.run()
        except Exception:
            log.exception("STT crashed, restarting in 5s...")
            await asyncio.sleep(5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global stt, llm, tts

    # 글로벌 asyncio 예외 핸들러 등록
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(_handle_task_exception)

    stt = WhisperWorker()
    log.info("Preloading Whisper model...")
    await asyncio.get_running_loop().run_in_executor(None, stt.preload_model)
    log.info("Whisper model ready.")
    llm = make_llm_client()
    tts = GPTSoVITSClient()
    bus.on("stt.transcript", on_transcript)
    bus.on("activity.changed", on_activity)
    bus.on("media.changed", on_media)
    bus.on("timer.fire", on_timer)
    bus.on("screen.captured", on_screen)
    bus.on("camera.captured", on_camera)
    asyncio.create_task(_stt_loop())

    try:
        bind_hotkey()
    except Exception as e:
        log.warning("hotkey bind failed (run as admin?): %s", e)

    activity_cfg = CONFIG.get("activity", {}) or {}
    if activity_cfg.get("enabled", True):
        watcher = ActivityWatcher(
            poll_sec=float(activity_cfg.get("poll_sec", 5)),
            react_cooldown_sec=float(activity_cfg.get("cooldown_sec", 90)),
        )
        asyncio.create_task(watcher.run())
        log.info("Activity watcher started.")

    media_cfg = CONFIG.get("media", {}) or {}
    if media_cfg.get("enabled", True):
        mwatcher = MediaWatcher(
            poll_sec=float(media_cfg.get("poll_sec", 4)),
            react_cooldown_sec=float(media_cfg.get("cooldown_sec", 60)),
        )
        asyncio.create_task(mwatcher.run())
        log.info("Media watcher started.")

    global screen_watcher
    screen_cfg = CONFIG.get("screen", {}) or {}
    screen_watcher = ScreenWatcher(
        interval_sec=float(screen_cfg.get("interval_sec", 30)),
        cooldown_sec=float(screen_cfg.get("cooldown_sec", 60)),
        monitor_index=int(screen_cfg.get("monitor", 1)),
    )
    screen_watcher.enabled = screen_cfg.get("enabled", False)
    asyncio.create_task(screen_watcher.run())
    if screen_watcher.enabled:
        log.info("Screen watcher started (monitor=%s, interval=%ss).",
                 screen_cfg.get("monitor", 1), screen_cfg.get("interval_sec", 30))

    global camera_watcher
    camera_cfg = CONFIG.get("camera", {}) or {}
    camera_watcher = CameraWatcher(
        interval_sec=float(camera_cfg.get("interval_sec", 60)),
        cooldown_sec=float(camera_cfg.get("cooldown_sec", 180)),
        device_index=int(camera_cfg.get("device", 0)),
        target_activity=str(camera_cfg.get("target_activity", "")),
    )
    camera_watcher.enabled = camera_cfg.get("enabled", False)
    asyncio.create_task(camera_watcher.run())
    if camera_watcher.enabled:
        log.info("Camera watcher started (device=%s, interval=%ss, target='%s').",
                 camera_cfg.get("device", 0),
                 camera_cfg.get("interval_sec", 60),
                 camera_cfg.get("target_activity", ""))

    mode = CONFIG["stt"].get("mode", "vad")
    log.info("Maid backend ready. STT mode=%s", mode)
    yield


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


@app.post("/chat")
async def chat(payload: dict):
    text = (payload.get("text") or "").strip()
    if not text:
        return {"ok": False, "reason": "empty"}
    await on_transcript({"text": text})
    return {"ok": True}


@app.post("/notify")
async def notify(payload: dict):
    """External notification (e.g. Claude Code hooks). TTS + broadcast."""
    text = payload.get("text", "")
    emotion = payload.get("emotion", "neutral")
    if not text:
        return {"ok": False, "reason": "empty text"}
    from .persona import load_persona
    p = load_persona()
    text = text.replace("{master_title}", p.get("master_title", "주인님"))
    text = text.replace("{name}", p.get("name", "호호"))
    tag = f"[{emotion}] " if emotion else ""
    await emit_reply(tag + text)
    return {"ok": True}


@app.get("/settings")
async def get_settings():
    from .persona import load_persona
    p = load_persona()
    return {"name": p.get("name"), "master_title": p.get("master_title", "ご主人様")}


@app.post("/settings")
async def update_settings(payload: dict):
    import yaml
    from .config import CONFIG, ROOT
    persona_path = ROOT / CONFIG["persona"]["file"]
    with persona_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if "name" in payload and payload["name"]:
        data["name"] = payload["name"]
    if "master_title" in payload and payload["master_title"]:
        data["master_title"] = payload["master_title"]
    with persona_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    if llm is not None:
        llm.reload_persona()
    return {"ok": True, "name": data.get("name"), "master_title": data.get("master_title")}


@app.get("/llm")
async def get_llm():
    import os
    from .config import CONFIG
    lcfg = CONFIG.get("llm", {}) or {}
    gcfg = CONFIG.get("gemini", {}) or {}
    ccfg = CONFIG.get("claude", {}) or {}
    return {
        "provider": lcfg.get("provider", "ollama"),
        "ollama_model": lcfg.get("model", ""),
        "gemini_model": gcfg.get("model", "gemini-2.5-flash"),
        "gemini_api_key_set": bool(os.environ.get("GEMINI_API_KEY")),
        "claude_model": ccfg.get("model", "claude-sonnet-4-20250514"),
        "claude_api_key_set": bool(os.environ.get("ANTHROPIC_API_KEY")),
    }


@app.post("/llm")
async def update_llm(payload: dict):
    """Switch LLM provider / update Gemini key at runtime.

    Provider/model persist to config.yaml. API key persists to .env only.
    """
    global llm
    import yaml
    from .config import CONFIG, ROOT
    from .env import set_env

    cfg_path = ROOT / "config" / "config.yaml"
    with cfg_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    data.setdefault("llm", {})
    data.setdefault("gemini", {})
    # Scrub any legacy plaintext api_key from config.yaml
    if "api_key" in data["gemini"]:
        data["gemini"].pop("api_key", None)
    CONFIG.setdefault("gemini", {}).pop("api_key", None)

    data.setdefault("claude", {})
    # Scrub any legacy plaintext api_key from claude config
    if "api_key" in data["claude"]:
        data["claude"].pop("api_key", None)
    CONFIG.setdefault("claude", {}).pop("api_key", None)

    provider = (payload.get("provider") or "").lower()
    if provider in ("ollama", "gemini", "claude"):
        data["llm"]["provider"] = provider
        CONFIG.setdefault("llm", {})["provider"] = provider
    if "gemini_model" in payload and payload["gemini_model"]:
        data["gemini"]["model"] = payload["gemini_model"]
        CONFIG.setdefault("gemini", {})["model"] = payload["gemini_model"]
    if "claude_model" in payload and payload["claude_model"]:
        data["claude"]["model"] = payload["claude_model"]
        CONFIG.setdefault("claude", {})["model"] = payload["claude_model"]

    if "gemini_api_key" in payload and payload["gemini_api_key"]:
        set_env("GEMINI_API_KEY", payload["gemini_api_key"])
    if "claude_api_key" in payload and payload["claude_api_key"]:
        set_env("ANTHROPIC_API_KEY", payload["claude_api_key"])

    with cfg_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)

    try:
        llm = make_llm_client()
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "provider": data["llm"].get("provider")}


@app.get("/screen")
async def get_screen():
    monitors = list_monitors()
    cfg = CONFIG.get("screen", {}) or {}
    return {
        "enabled": screen_watcher.enabled if screen_watcher else False,
        "monitor": screen_watcher.monitor_index if screen_watcher else 1,
        "interval_sec": cfg.get("interval_sec", 30),
        "cooldown_sec": cfg.get("cooldown_sec", 60),
        "monitors": monitors,
    }


@app.post("/screen")
async def update_screen(payload: dict):
    import yaml
    from .config import CONFIG, ROOT

    cfg_path = ROOT / "config" / "config.yaml"
    with cfg_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    data.setdefault("screen", {})

    if "enabled" in payload:
        val = bool(payload["enabled"])
        data["screen"]["enabled"] = val
        CONFIG.setdefault("screen", {})["enabled"] = val
        if screen_watcher:
            screen_watcher.enabled = val

    if "monitor" in payload:
        idx = int(payload["monitor"])
        data["screen"]["monitor"] = idx
        CONFIG.setdefault("screen", {})["monitor"] = idx
        if screen_watcher:
            screen_watcher.monitor_index = idx

    with cfg_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)

    return {"ok": True, "enabled": screen_watcher.enabled if screen_watcher else False,
            "monitor": screen_watcher.monitor_index if screen_watcher else 1}


@app.get("/camera")
async def get_camera():
    cameras = list_cameras()
    cfg = CONFIG.get("camera", {}) or {}
    return {
        "enabled": camera_watcher.enabled if camera_watcher else False,
        "device": camera_watcher.device_index if camera_watcher else 0,
        "target_activity": camera_watcher.target_activity if camera_watcher else "",
        "interval_sec": cfg.get("interval_sec", 60),
        "cooldown_sec": cfg.get("cooldown_sec", 180),
        "cameras": cameras,
    }


@app.post("/camera")
async def update_camera(payload: dict):
    import yaml
    from .config import CONFIG, ROOT

    cfg_path = ROOT / "config" / "config.yaml"
    with cfg_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    data.setdefault("camera", {})

    if "enabled" in payload:
        val = bool(payload["enabled"])
        data["camera"]["enabled"] = val
        CONFIG.setdefault("camera", {})["enabled"] = val
        if camera_watcher:
            camera_watcher.enabled = val

    if "device" in payload:
        idx = int(payload["device"])
        data["camera"]["device"] = idx
        CONFIG.setdefault("camera", {})["device"] = idx
        if camera_watcher:
            camera_watcher.device_index = idx

    if "target_activity" in payload:
        act = str(payload["target_activity"])
        data["camera"]["target_activity"] = act
        CONFIG.setdefault("camera", {})["target_activity"] = act
        if camera_watcher:
            camera_watcher.target_activity = act

    with cfg_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)

    return {
        "ok": True,
        "enabled": camera_watcher.enabled if camera_watcher else False,
        "device": camera_watcher.device_index if camera_watcher else 0,
        "target_activity": camera_watcher.target_activity if camera_watcher else "",
    }


@app.get("/audio")
async def get_audio():
    import sounddevice as _sd
    devices = _sd.query_devices()
    inputs = []
    for i, d in enumerate(devices):
        if d["max_input_channels"] > 0:
            inputs.append({"index": i, "name": d["name"], "channels": d["max_input_channels"]})
    current = stt.device_index if stt else None
    return {"input_device": current, "input_devices": inputs}


@app.post("/audio")
async def update_audio(payload: dict):
    import yaml
    from .config import CONFIG, ROOT

    cfg_path = ROOT / "config" / "config.yaml"
    with cfg_path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    data.setdefault("stt", {})

    if "input_device" in payload:
        val = payload["input_device"]
        # None or integer
        idx = None if val is None else int(val)
        data["stt"]["input_device"] = idx
        CONFIG.setdefault("stt", {})["input_device"] = idx
        if stt:
            stt.device_index = idx

    with cfg_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)

    return {"ok": True, "input_device": stt.device_index if stt else None}


@app.get("/memory")
async def get_memory():
    store = get_store()
    return {"facts": store.get_all()}


@app.delete("/memory/{index}")
async def delete_memory(index: int):
    store = get_store()
    if store.remove_fact(index):
        return {"ok": True}
    return {"ok": False, "reason": "invalid index"}


@app.delete("/memory")
async def clear_memory():
    store = get_store()
    store.clear()
    return {"ok": True}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    try:
        while True:
            data = await ws.receive_text()
            try:
                msg = json.loads(data)
            except Exception:
                continue
            topic = msg.get("topic")
            payload = msg.get("payload", {}) or {}
            if topic == "user.text":
                await on_transcript({"text": payload.get("text", "")})
            elif topic == "client.audio_end":
                if stt is not None:
                    stt.muted = False
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=CONFIG["app"]["host"],
        port=CONFIG["app"]["ws_port"],
        reload=False,
    )

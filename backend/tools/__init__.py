import asyncio
import logging
from datetime import datetime

from ..bus import bus
from . import music, os_tools

log = logging.getLogger("maid.tools")


async def _timer_task(seconds: int, message: str) -> None:
    await asyncio.sleep(seconds)
    await bus.emit("timer.fire", {"message": message})


async def dispatch(name: str, args: dict) -> str:
    if name == "play_music":
        return music.play(args.get("query", ""))
    if name == "stop_music":
        return music.stop()
    if name == "get_time":
        return datetime.now().strftime("%Y-%m-%d %H:%M")
    if name == "open_app":
        return os_tools.open_app(args.get("name", ""))
    if name == "close_app":
        return os_tools.close_app(args.get("name", ""))
    if name == "run_shell":
        return os_tools.run_shell(args.get("command", ""))
    if name == "set_volume":
        return os_tools.set_volume(args.get("action", ""))
    if name == "web_search":
        return os_tools.web_search(args.get("query", ""))
    if name == "type_text":
        return os_tools.type_text(args.get("text", ""))
    if name == "press_key":
        return os_tools.press_key(args.get("keys", ""))
    if name == "get_clipboard":
        return os_tools.get_clipboard()
    if name == "set_clipboard":
        return os_tools.set_clipboard(args.get("text", ""))
    if name == "set_timer":
        seconds = int(args.get("seconds", 60))
        message = args.get("message", "시간 다 됐어!")
        asyncio.create_task(_timer_task(seconds, message))
        mins = seconds // 60
        label = f"{mins}분" if mins > 0 else f"{seconds}초"
        return f"{label} 타이머 설정했어요"
    return f"알 수 없는 도구: {name}"

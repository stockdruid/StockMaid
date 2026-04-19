"""Foreground window watcher. Emits 'activity.changed' on the bus when user switches apps/tabs."""
import asyncio
import ctypes
import logging
from ctypes import wintypes

from ..bus import bus

log = logging.getLogger("maid.activity")

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def get_foreground_window_info() -> tuple[str, str]:
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    length = _user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd, buf, length + 1)
    title = buf.value or ""

    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc_name = ""
    hproc = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if hproc:
        try:
            buf2 = ctypes.create_unicode_buffer(512)
            size = wintypes.DWORD(512)
            if _kernel32.QueryFullProcessImageNameW(hproc, 0, buf2, ctypes.byref(size)):
                proc_name = buf2.value.split("\\")[-1]
        finally:
            _kernel32.CloseHandle(hproc)
    return proc_name, title


class ActivityWatcher:
    def __init__(self, poll_sec: float = 10.0, react_cooldown_sec: float = 180.0) -> None:
        self.poll_sec = poll_sec
        self.react_cooldown_sec = react_cooldown_sec
        self._last_key: str | None = None
        self._last_react_t: float = 0.0

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        # initial delay so it doesn't fire before frontend is up
        await asyncio.sleep(15)
        while True:
            try:
                proc, title = get_foreground_window_info()
                if proc:
                    key = f"{proc.lower()}|{title[:60]}"
                    now = loop.time()
                    if key != self._last_key and (now - self._last_react_t) > self.react_cooldown_sec:
                        self._last_key = key
                        self._last_react_t = now
                        await bus.emit("activity.changed", {"proc": proc, "title": title})
            except Exception as e:
                log.warning("activity poll failed: %s", e)
            await asyncio.sleep(self.poll_sec)

"""WinRT media session watcher. Tracks currently playing media across all apps
(Spotify, browsers, YouTube Music, etc.) via GlobalSystemMediaTransportControlsSessionManager.

Emits 'media.changed' on bus with {app, title, artist, album, status} when the
track or playback status changes.
"""
import asyncio
import logging

from ..bus import bus

log = logging.getLogger("maid.media")

try:
    from winsdk.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
    )
    _WINSDK_OK = True
except Exception as e:  # pragma: no cover
    log.warning("winsdk not available: %s", e)
    _WINSDK_OK = False


_STATUS_NAMES = {
    0: "closed",
    1: "opened",
    2: "changing",
    3: "stopped",
    4: "playing",
    5: "paused",
}


async def _snapshot() -> dict | None:
    if not _WINSDK_OK:
        return None
    try:
        mgr = await MediaManager.request_async()
        session = mgr.get_current_session()
        if session is None:
            return None
        info = await session.try_get_media_properties_async()
        pinfo = session.get_playback_info()
        status_val = int(pinfo.playback_status) if pinfo else 0
        return {
            "app": session.source_app_user_model_id or "",
            "title": (info.title or "").strip(),
            "artist": (info.artist or "").strip(),
            "album": (info.album_title or "").strip(),
            "status": _STATUS_NAMES.get(status_val, str(status_val)),
        }
    except Exception as e:
        log.debug("media snapshot failed: %s", e)
        return None


class MediaWatcher:
    def __init__(self, poll_sec: float = 8.0, react_cooldown_sec: float = 120.0) -> None:
        self.poll_sec = poll_sec
        self.react_cooldown_sec = react_cooldown_sec
        self._last_key: str | None = None
        self._last_react_t: float = 0.0

    async def run(self) -> None:
        if not _WINSDK_OK:
            log.info("MediaWatcher disabled (winsdk missing)")
            return
        loop = asyncio.get_running_loop()
        await asyncio.sleep(15)
        while True:
            try:
                snap = await _snapshot()
                if snap and snap.get("title"):
                    key = f"{snap['status']}|{snap['artist']}|{snap['title']}"
                    now = loop.time()
                    if key != self._last_key and (now - self._last_react_t) > self.react_cooldown_sec:
                        self._last_key = key
                        self._last_react_t = now
                        await bus.emit("media.changed", snap)
            except Exception as e:
                log.warning("media poll failed: %s", e)
            await asyncio.sleep(self.poll_sec)

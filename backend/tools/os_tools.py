import subprocess
import urllib.parse

import keyboard

# URI protocol / start command mapping for common apps
APP_MAP = {
    "spotify": "spotify:",
    "discord": "discord:",
    "chrome": "chrome",
    "edge": "msedge",
    "firefox": "firefox",
    "notepad": "notepad",
    "calculator": "calc",
    "calc": "calc",
    "explorer": "explorer",
    "file explorer": "explorer",
    "cmd": "cmd",
    "powershell": "powershell",
    "terminal": "wt",
    "vscode": "code",
    "code": "code",
    "obsidian": "obsidian:",
    "telegram": "telegram:",
    "slack": "slack:",
    "zoom": "zoommtg:",
    "steam": "steam:",
}


def open_app(name: str) -> str:
    key = (name or "").strip().lower()
    target = APP_MAP.get(key, key)
    try:
        subprocess.Popen(["cmd", "/c", "start", "", target], shell=False)
        return f"{name} 실행했어요"
    except Exception as e:
        return f"{name} 실행 실패: {e}"


def close_app(name: str) -> str:
    key = (name or "").strip().lower()
    exe_map = {
        "spotify": "Spotify.exe",
        "discord": "Discord.exe",
        "chrome": "chrome.exe",
        "edge": "msedge.exe",
        "firefox": "firefox.exe",
        "notepad": "notepad.exe",
        "vscode": "Code.exe",
        "code": "Code.exe",
        "obsidian": "Obsidian.exe",
        "telegram": "Telegram.exe",
        "slack": "slack.exe",
        "steam": "steam.exe",
    }
    exe = exe_map.get(key, f"{key}.exe")
    try:
        subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True, check=False)
        return f"{name} 종료했어요"
    except Exception as e:
        return f"{name} 종료 실패: {e}"


def run_shell(command: str) -> str:
    """Run arbitrary PowerShell command."""
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if r.returncode != 0:
            return "명령 실패"
        out = (r.stdout or "").strip()
        if not out:
            return "완료"
        first = out.splitlines()[0].strip()
        return first[:80] if first else "완료"
    except Exception:
        return "실행 실패"


def set_volume(action: str) -> str:
    """Control system volume: up, down, mute, or 0-100 level."""
    action = (action or "").strip().lower()
    if action == "up":
        for _ in range(5):
            keyboard.send("volume up")
        return "볼륨 올렸어요"
    if action == "down":
        for _ in range(5):
            keyboard.send("volume down")
        return "볼륨 내렸어요"
    if action == "mute":
        keyboard.send("volume mute")
        return "음소거했어요"
    try:
        level = int(action)
        level = max(0, min(100, level))
        # Set exact volume via PowerShell + nircmd fallback
        ps = (
            f'$w = New-Object -ComObject WScript.Shell; '
            f'1..50 | ForEach-Object {{ $w.SendKeys([char]174) }}; '  # vol down to 0
            f'1..{level // 2} | ForEach-Object {{ $w.SendKeys([char]175) }}'  # vol up
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            timeout=10,
        )
        return f"볼륨 {level}%로 설정했어요"
    except ValueError:
        return "볼륨: up, down, mute, 또는 0~100 숫자"


def web_search(query: str) -> str:
    """Open web browser with search query."""
    encoded = urllib.parse.quote_plus(query)
    url = f"https://www.google.com/search?q={encoded}"
    try:
        subprocess.Popen(["cmd", "/c", "start", "", url], shell=False)
        return f"'{query}' 검색 열었어요"
    except Exception:
        return "검색 실패"


def type_text(text: str) -> str:
    """Type text into currently focused application."""
    try:
        keyboard.write(text, delay=0.02)
        return "타이핑 완료"
    except Exception as e:
        return f"타이핑 실패: {e}"


def press_key(keys: str) -> str:
    """Press keyboard shortcut (e.g. ctrl+c, alt+tab)."""
    try:
        keyboard.send(keys)
        return f"{keys} 눌렀어요"
    except Exception as e:
        return f"키 입력 실패: {e}"


def get_clipboard() -> str:
    """Read text from clipboard."""
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        text = (r.stdout or "").strip()
        return text[:200] if text else "(클립보드 비어있음)"
    except Exception:
        return "클립보드 읽기 실패"


def set_clipboard(text: str) -> str:
    """Copy text to clipboard."""
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value '{text}'"],
            capture_output=True,
            timeout=5,
        )
        return "클립보드에 복사했어요"
    except Exception:
        return "클립보드 복사 실패"

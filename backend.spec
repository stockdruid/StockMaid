# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

hiddenimports = []
hiddenimports += collect_submodules("faster_whisper")
hiddenimports += collect_submodules("ctranslate2")
hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("backend")
hiddenimports += collect_submodules("keyboard")
hiddenimports += collect_submodules("winsdk")
hiddenimports += collect_submodules("cv2")
hiddenimports += collect_submodules("mss")
hiddenimports += [
    "backend",
    "backend.main",
    "backend.bus",
    "backend.config",
    "backend.persona",
    "backend.env",
    "backend.llm.ollama_client",
    "backend.llm.gemini_client",
    "backend.llm.claude_client",
    "backend.llm.factory",
    "backend.llm.history",
    "backend.llm.motion_ai",
    "backend.live2d",
    "backend.stt.whisper_worker",
    "backend.tts.gpt_sovits_client",
    "backend.tools",
    "backend.tools.music",
    "backend.tools.os_tools",
    "backend.watchers.activity",
    "backend.watchers.media",
    "backend.watchers.screen",
    "backend.watchers.camera",
    "backend.memory",
    "backend.memory.store",
    "backend.memory.extractor",
    "backend.llm.tool_defs",
    "webrtcvad",
]
hiddenimports += [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
]

datas = []
datas += [("config/config.yaml", "config")]
datas += [("backend/persona/default.yaml", "backend/persona")]
datas += collect_data_files("faster_whisper")
datas += collect_data_files("cv2")

import os
_root = os.path.abspath(".")

a = Analysis(
    ["run_maid.py"],
    pathex=[_root],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=["hooks"],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "notebook", "__PyInstaller_hooks_0_webrtcvad"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="maid_backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="maid_backend",
)

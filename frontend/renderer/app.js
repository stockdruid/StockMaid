const WS_URL = "ws://127.0.0.1:8765/ws";
const LIVE2D_MODEL_PATH = "../assets/live2d/ANIYA/ANIYA.model3.json";
// VRM_MODEL_PATH resolved async inside VRM init block

const bubble = document.getElementById("bubble");
const stageCanvas = document.getElementById("stage");
const stage3dCanvas = document.getElementById("stage3d");

const MODE = localStorage.getItem("modelMode") || "live2d"; // "live2d" | "vrm"

// ─── Live2D setup ────────────────────────────────────────
let pixiApp = null;
let model = null; // Live2D model reference

if (MODE === "live2d") {
  stageCanvas.style.display = "";
  stage3dCanvas.style.display = "none";

  pixiApp = new PIXI.Application({
    view: stageCanvas,
    resizeTo: window,
    backgroundAlpha: 0,
    antialias: true,
  });

  localStorage.removeItem("userScale");
  let baseSize = parseFloat(localStorage.getItem("baseSize") ?? "1.0");
  let zoom = parseFloat(localStorage.getItem("zoom") ?? "1.0");
  window.maidAPI?.resizeWindow(baseSize);

  function fit() {
    if (!model) return;
    const base = Math.min(
      pixiApp.screen.width / model.internalModel.width,
      pixiApp.screen.height / model.internalModel.height
    ) * 0.95;
    const s = base * zoom;
    model.scale.set(s);
    const facePx = model.internalModel.width / 2;
    const facePy = model.internalModel.height * 0.25;
    model.x = pixiApp.screen.width / 2 - facePx * s;
    model.y = pixiApp.screen.height * 0.5 - facePy * s;
  }

  (async () => {
    try {
      model = await PIXI.live2d.Live2DModel.from(LIVE2D_MODEL_PATH);
      pixiApp.stage.addChild(model);
      fit();
      window.addEventListener("resize", fit);

      window.addEventListener("wheel", (e) => {
        e.preventDefault();
        const factor = e.deltaY > 0 ? 0.92 : 1.08;
        zoom = Math.max(0.3, Math.min(5.0, zoom * factor));
        localStorage.setItem("zoom", String(zoom));
        fit();
      }, { passive: false });

      // Expression params: only apply when emotion changes (not every frame)
      let _lastAppliedEmotion = null;
      pixiApp.ticker.add(() => {
        if (!model || !model.internalModel) return;
        const core = model.internalModel.coreModel;
        try {
          core.setParameterValueById("ParamEyeBallX", 0);
          core.setParameterValueById("ParamEyeBallY", 0);
        } catch {}
        if (_currentEmotion !== _lastAppliedEmotion) {
          const active = EMOTION_PARAM_MAP[_currentEmotion] || [];
          for (const pid of EXPR_PARAMS) {
            try { core.setParameterValueById(pid, active.includes(pid) ? 1 : 0); } catch {}
          }
          _lastAppliedEmotion = _currentEmotion;
        }
      });
    } catch (e) {
      bubble.textContent = `Live2D 로드 실패: ${e?.message || e}`;
      bubble.style.display = "block";
      console.error(e);
    }
  })();
}

// ─── VRM setup ───────────────────────────────────────────
let vrmReady = false;

if (MODE === "vrm") {
  stageCanvas.style.display = "none";
  stage3dCanvas.style.display = "";

  let baseSize = parseFloat(localStorage.getItem("baseSize") ?? "1.0");
  window.maidAPI?.resizeWindow(baseSize);

  function waitForVRM() {
    return new Promise((resolve) => {
      if (window.VRM) { resolve(); return; }
      window.addEventListener("vrm-ready", () => resolve(), { once: true });
    });
  }

  (async () => {
    try {
      const vrmUrl = await window.maidAPI?.getVrmUrl?.() || "../assets/vrm/MANUKA_lilToon.vrm";
      await waitForVRM();
      await window.VRM.init(stage3dCanvas, vrmUrl);
      vrmReady = true;
    } catch (e) {
      bubble.textContent = `VRM 로드 실패: ${e?.message || e}`;
      bubble.style.display = "block";
      console.error(e);
    }
  })();
}

// ─── Shared: subtitles ───────────────────────────────────
function subtitlesEnabled() {
  return (localStorage.getItem("subtitles") ?? "1") === "1";
}
function showText(text) {
  if (!subtitlesEnabled()) {
    bubble.style.display = "none";
    return;
  }
  bubble.textContent = text;
  bubble.style.display = "block";
  clearTimeout(showText._t);
  showText._t = setTimeout(() => (bubble.style.display = "none"), 6000);
}
window.addEventListener("storage", (e) => {
  if (e.key === "subtitles" && e.newValue !== "1") {
    bubble.style.display = "none";
  }
});

// ─── Shared: audio + lip sync ────────────────────────────
let audioCtx = null;
function ensureAudio() {
  if (!audioCtx) {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    // Apply saved output device
    const savedOutput = localStorage.getItem("audioOutputDevice");
    if (savedOutput && audioCtx.setSinkId) {
      audioCtx.setSinkId(savedOutput).catch(() => {});
    }
  }
  if (audioCtx.state === "suspended") audioCtx.resume();
}
// Listen for output device changes from settings window
window.addEventListener("storage", (e) => {
  if (e.key === "audioOutputDevice" && audioCtx && audioCtx.setSinkId) {
    audioCtx.setSinkId(e.newValue || "").catch(() => {});
  }
});
["click", "keydown", "mousedown"].forEach(ev =>
  window.addEventListener(ev, ensureAudio, { once: false })
);

// Expression parameter IDs from ANIYA.cdi3.json
const EXPR_PARAMS = [
  "expression1", "expression2", "expression3", "expression4", "expression5",
  "expression6", "expression7", "expression8", "expression9", "expression10",
  "expression11", "Param80", "Param61",
];
// Emotion → which expression params to activate (value 1)
const EMOTION_PARAM_MAP = {
  happy:     ["expression5", "Param80"],    // 星星 + 呲牙
  sad:       ["expression1"],               // 哭哭
  angry:     ["expression6"],               // 生气
  surprised: ["expression8", "expression2"],// 吃惊 + 震惊
  sleepy:    ["expression9"],               // zzz
  neutral:   [],                            // all off
};
let _currentEmotion = "neutral";

function applyEmotion(emotion) {
  if (MODE === "vrm" && vrmReady) {
    window.VRM.setExpression(emotion);
  } else if (MODE === "live2d" && model && model.internalModel) {
    _currentEmotion = emotion;
    const active = EMOTION_PARAM_MAP[emotion] || [];
    const core = model.internalModel.coreModel;
    for (const pid of EXPR_PARAMS) {
      try { core.setParameterValueById(pid, active.includes(pid) ? 1 : 0); } catch {}
    }
  }
}

function setMouth(value) {
  if (MODE === "vrm" && vrmReady) {
    window.VRM.setMouthOpen(value);
  } else if (MODE === "live2d" && model && model.internalModel) {
    try { model.internalModel.coreModel.setParameterValueById("ParamMouthOpenY", value); } catch {}
  }
}

async function playAudio(b64) {
  ensureAudio();
  const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  const buf = await audioCtx.decodeAudioData(bytes.buffer);
  const src = audioCtx.createBufferSource();
  const analyser = audioCtx.createAnalyser();
  const gain = audioCtx.createGain();
  gain.gain.value = window.__volume ?? 0.25;
  analyser.fftSize = 256;
  src.buffer = buf;
  src.connect(analyser);
  analyser.connect(gain).connect(audioCtx.destination);

  applyEmotion(window.__emotion || "neutral");

  src.start();
  const data = new Uint8Array(analyser.frequencyBinCount);
  const tick = () => {
    analyser.getByteTimeDomainData(data);
    let sum = 0;
    for (let i = 0; i < data.length; i++) {
      const v = (data[i] - 128) / 128;
      sum += v * v;
    }
    const rms = Math.sqrt(sum / data.length);
    setMouth(Math.min(1, rms * 4));
    if (audioCtx.state === "running") requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  src.onended = () => {
    setMouth(0);
    try {
      if (ws && ws.readyState === 1) {
        ws.send(JSON.stringify({ topic: "client.audio_end", payload: {} }));
      }
    } catch {}
  };
}

// ─── Shared: WebSocket ───────────────────────────────────
let ws = null;
function connectWS() {
  ws = new WebSocket(WS_URL);
  ws.onmessage = async (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      const topic = msg.topic;
      const payload = msg.payload || {};
      if (topic === "maid.audio") {
        window.__emotion = payload.emotion || "neutral";
        showText(payload.text || "");
        await playAudio(payload.audio_b64);
      } else if (topic === "maid.text") {
        window.__emotion = payload.emotion || "neutral";
        showText(payload.text || "");
      } else if (topic === "live2d.motion") {
        if (MODE === "vrm" && vrmReady) {
          if (payload.expression) window.VRM.setExpression(payload.expression);
        } else if (MODE === "live2d") {
          try {
            if (model && payload.expression) model.expression(payload.expression);
            if (model && payload.motion) model.motion(payload.motion);
          } catch (err) { console.warn("motion apply failed", err); }
        }
      }
    } catch (e) {
      console.error("ws msg error", e);
    }
  };
  ws.onopen = () => console.log("WS connected");
  ws.onerror = () => {};
  ws.onclose = () => {
    console.log("WS closed, retrying in 2s");
    setTimeout(connectWS, 2000);
  };
}
connectWS();

// ─── Shared: volume + settings sync ─────────────────────
window.__volume = parseFloat(localStorage.getItem("volume") ?? "0.25");
window.addEventListener("storage", (e) => {
  if (e.key === "volume") window.__volume = parseFloat(e.newValue) || 0.25;
  if (e.key === "modelMode" && e.newValue !== MODE) {
    // Mode changed from settings — reload page to switch renderer
    location.reload();
  }
});

// ─── Chat toggle + input ────────────────────────────────
const chatToggle = document.getElementById("chatToggle");
const chatBar = document.getElementById("chatBar");
const chatInput = document.getElementById("chatInput");
const chatSend = document.getElementById("chatSend");
const pomoTimer = document.getElementById("pomoTimer");

function _fmtMs(ms) {
  const s = Math.max(0, Math.floor(ms / 1000));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

if (window.maidAPI?.onPomoState) {
  window.maidAPI.onPomoState((state) => {
    if (!pomoTimer) return;
    const { phase, remainingMs, sessionIndex, totalSessions } = state;
    if (phase === "idle") {
      pomoTimer.style.display = "none";
      pomoTimer.className = "";
      return;
    }
    const total = totalSessions == null ? "∞" : totalSessions;
    const label = phase === "work" ? "작업" : phase === "break" ? "쉬기" : "완료";
    const time = phase === "done" ? "끝!" : _fmtMs(remainingMs);
    pomoTimer.textContent = `${label} ${sessionIndex}/${total} · ${time}`;
    pomoTimer.className = phase;
    pomoTimer.style.display = "block";
  });
  window.maidAPI.pomoQuery?.();
}

chatToggle.addEventListener("click", (e) => {
  e.stopPropagation();
  const open = chatBar.classList.toggle("open");
  if (open) {
    chatToggle.style.display = "none";
    chatInput.focus();
  }
});

function closeChatBar() {
  chatBar.classList.remove("open");
  chatToggle.style.display = "flex";
}

function sendChat() {
  const text = (chatInput.value || "").trim();
  if (!text || !ws || ws.readyState !== 1) return;
  ws.send(JSON.stringify({ topic: "user.text", payload: { text } }));
  chatInput.value = "";
  closeChatBar();
}

chatSend.addEventListener("click", (e) => {
  e.stopPropagation();
  sendChat();
});
chatInput.addEventListener("keydown", (e) => {
  e.stopPropagation();
  if (e.key === "Enter") { e.preventDefault(); sendChat(); }
  if (e.key === "Escape") closeChatBar();
});
// Click outside chat bar closes it
chatInput.addEventListener("mousedown", (e) => e.stopPropagation());
chatSend.addEventListener("mousedown", (e) => e.stopPropagation());

// Right-click → settings
document.addEventListener("contextmenu", (e) => {
  e.preventDefault();
  e.stopPropagation();
  window.maidAPI?.openSettings();
}, { capture: true });

// Manual drag via IPC
let dragging = false;
function isInteractive(target) {
  return !!(target && target.closest && target.closest("button, input"));
}
document.addEventListener("mousedown", (e) => {
  if (e.button !== 0) return;
  if (isInteractive(e.target)) return;
  dragging = true;
  window.maidAPI?.dragStart();
});
document.addEventListener("mousemove", () => {
  if (dragging) window.maidAPI?.dragMove();
});
document.addEventListener("mouseup", () => {
  if (dragging) {
    dragging = false;
    window.maidAPI?.dragEnd();
  }
});

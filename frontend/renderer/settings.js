const API = "http://127.0.0.1:8765";

// Model mode toggle
const modelMode = document.getElementById("modelMode");
modelMode.value = localStorage.getItem("modelMode") || "live2d";
modelMode.addEventListener("change", () => {
  localStorage.setItem("modelMode", modelMode.value);
  // Main window detects via storage event and reloads
});

const volSlider = document.getElementById("volSlider");
const volVal = document.getElementById("volVal");
const sizeSlider = document.getElementById("sizeSlider");
const sizeVal = document.getElementById("sizeVal");
const nameInput = document.getElementById("nameInput");
const titleInput = document.getElementById("titleInput");

// Volume — shared with main window via localStorage (Electron default partition)
let volume = parseFloat(localStorage.getItem("volume") ?? "0.25");
volSlider.value = Math.round(volume * 100);
volVal.textContent = volSlider.value;
volSlider.addEventListener("input", () => {
  volume = parseInt(volSlider.value) / 100;
  volVal.textContent = volSlider.value;
  localStorage.setItem("volume", String(volume));
});

// Character size — drives main window resize via IPC
let baseSize = parseFloat(localStorage.getItem("baseSize") ?? "1.0");
sizeSlider.value = Math.round(baseSize * 100);
sizeVal.textContent = sizeSlider.value;
sizeSlider.addEventListener("input", () => {
  baseSize = parseInt(sizeSlider.value) / 100;
  sizeVal.textContent = sizeSlider.value;
  localStorage.setItem("baseSize", String(baseSize));
  window.maidAPI?.resizeWindow(baseSize);
});

// Subtitle toggle — shared via localStorage
const subToggle = document.getElementById("subToggle");
subToggle.checked = (localStorage.getItem("subtitles") ?? "1") === "1";
subToggle.addEventListener("change", () => {
  localStorage.setItem("subtitles", subToggle.checked ? "1" : "0");
});

// Persona — load and save
async function loadPersona() {
  try {
    const r = await fetch(`${API}/settings`);
    const s = await r.json();
    nameInput.value = s.name || "";
    titleInput.value = s.master_title || "";
  } catch (e) { console.error(e); }
}
loadPersona();

document.getElementById("saveBtn").addEventListener("click", async () => {
  try {
    await fetch(`${API}/settings`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: nameInput.value, master_title: titleInput.value }),
    });
  } catch (e) { console.error(e); }
});

document.getElementById("closeBtn").addEventListener("click", () => {
  window.maidAPI?.closeSettings();
});
// LLM provider settings
const llmProvider = document.getElementById("llmProvider");
const geminiKey = document.getElementById("geminiKey");
const claudeKey = document.getElementById("claudeKey");
const geminiGroup = document.getElementById("geminiGroup");
const claudeGroup = document.getElementById("claudeGroup");

function syncProviderUI() {
  const v = llmProvider.value;
  geminiGroup.style.display = v === "gemini" ? "" : "none";
  claudeGroup.style.display = v === "claude" ? "" : "none";
}
llmProvider.addEventListener("change", syncProviderUI);

async function loadLLM() {
  try {
    const r = await fetch(`${API}/llm`);
    const s = await r.json();
    llmProvider.value = s.provider || "ollama";
    geminiKey.placeholder = s.gemini_api_key_set ? "********** (저장됨)" : "AIza...";
    claudeKey.placeholder = s.claude_api_key_set ? "********** (저장됨)" : "sk-ant-...";
    syncProviderUI();
  } catch (e) { console.error(e); }
}
loadLLM();
document.getElementById("llmSaveBtn").addEventListener("click", async () => {
  const body = { provider: llmProvider.value };
  if (geminiKey.value.trim()) body.gemini_api_key = geminiKey.value.trim();
  if (claudeKey.value.trim()) body.claude_api_key = claudeKey.value.trim();
  try {
    const r = await fetch(`${API}/llm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const res = await r.json();
    if (res.ok) {
      geminiKey.value = "";
      claudeKey.value = "";
      loadLLM();
    } else {
      alert("LLM 저장 실패: " + (res.error || "unknown"));
    }
  } catch (e) { alert("LLM 저장 에러: " + e); }
});

// Screen watcher
const screenToggle = document.getElementById("screenToggle");
const screenMonitor = document.getElementById("screenMonitor");
async function loadScreen() {
  try {
    const r = await fetch(`${API}/screen`);
    const s = await r.json();
    screenToggle.checked = !!s.enabled;
    screenMonitor.innerHTML = "";
    (s.monitors || []).forEach((m) => {
      const opt = document.createElement("option");
      opt.value = m.index;
      opt.textContent = `모니터 ${m.index} (${m.width}x${m.height})`;
      screenMonitor.appendChild(opt);
    });
    screenMonitor.value = String(s.monitor || 1);
  } catch (e) { console.error(e); }
}
loadScreen();
document.getElementById("screenSaveBtn").addEventListener("click", async () => {
  try {
    const r = await fetch(`${API}/screen`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        enabled: screenToggle.checked,
        monitor: parseInt(screenMonitor.value),
      }),
    });
    const res = await r.json();
    if (!res.ok) alert("화면 설정 저장 실패");
  } catch (e) { alert("화면 설정 에러: " + e); }
});

// Camera watcher
const cameraToggle = document.getElementById("cameraToggle");
const cameraDevice = document.getElementById("cameraDevice");
const cameraActivity = document.getElementById("cameraActivity");
async function loadCamera() {
  try {
    const r = await fetch(`${API}/camera`);
    const s = await r.json();
    cameraToggle.checked = !!s.enabled;
    cameraActivity.value = s.target_activity || "";
    cameraDevice.innerHTML = "";
    const cams = s.cameras || [];
    if (cams.length === 0) {
      const opt = document.createElement("option");
      opt.value = "0";
      opt.textContent = "카메라 없음 (기본 0번 시도)";
      cameraDevice.appendChild(opt);
    } else {
      cams.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.index;
        opt.textContent = c.name;
        cameraDevice.appendChild(opt);
      });
    }
    cameraDevice.value = String(s.device ?? 0);
  } catch (e) { console.error(e); }
}
loadCamera();
document.getElementById("cameraSaveBtn").addEventListener("click", async () => {
  try {
    const r = await fetch(`${API}/camera`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        enabled: cameraToggle.checked,
        device: parseInt(cameraDevice.value || "0"),
        target_activity: cameraActivity.value || "",
      }),
    });
    const res = await r.json();
    if (!res.ok) alert("카메라 설정 저장 실패");
  } catch (e) { alert("카메라 설정 에러: " + e); }
});

// Pomodoro
const pomoWork = document.getElementById("pomoWork");
const pomoBreak = document.getElementById("pomoBreak");
const pomoSessions = document.getElementById("pomoSessions");
const pomoStatus = document.getElementById("pomoStatus");
pomoWork.value = localStorage.getItem("pomoWork") || "25";
pomoBreak.value = localStorage.getItem("pomoBreak") || "5";
pomoSessions.value = localStorage.getItem("pomoSessions") || "4";
[pomoWork, pomoBreak, pomoSessions].forEach((el) => {
  el.addEventListener("change", () => {
    localStorage.setItem("pomo" + (el === pomoWork ? "Work" : el === pomoBreak ? "Break" : "Sessions"), el.value);
  });
});
function fmtMs(ms) {
  const s = Math.max(0, Math.floor(ms / 1000));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}
window.maidAPI?.onPomoState?.((s) => {
  if (s.phase === "idle") { pomoStatus.textContent = "대기 중"; return; }
  if (s.phase === "done") { pomoStatus.textContent = "✨ 완료!"; return; }
  const phaseLabel = s.phase === "work" ? "작업" : "쉬기";
  const total = s.totalSessions == null ? "∞" : s.totalSessions;
  pomoStatus.textContent = `${phaseLabel} ${s.sessionIndex}/${total} · ${fmtMs(s.remainingMs)}`;
});
window.maidAPI?.pomoQuery?.();
document.getElementById("pomoStartBtn").addEventListener("click", () => {
  window.maidAPI?.pomoStart?.({
    workMin: parseInt(pomoWork.value) || 25,
    breakMin: parseInt(pomoBreak.value) || 5,
    totalSessions: pomoSessions.value === "inf" ? "inf" : parseInt(pomoSessions.value),
  });
});
document.getElementById("pomoStopBtn").addEventListener("click", () => {
  window.maidAPI?.pomoStop?.();
});

// Audio device selection
const audioInput = document.getElementById("audioInput");
const audioOutput = document.getElementById("audioOutput");

async function loadAudioDevices() {
  // Input devices from backend (sounddevice)
  try {
    const r = await fetch(`${API}/audio`);
    const s = await r.json();
    audioInput.innerHTML = '<option value="">시스템 기본값</option>';
    (s.input_devices || []).forEach((d) => {
      const opt = document.createElement("option");
      opt.value = d.index;
      opt.textContent = d.name;
      audioInput.appendChild(opt);
    });
    if (s.input_device != null) {
      audioInput.value = String(s.input_device);
    }
  } catch (e) { console.error("input devices:", e); }

  // Output devices from browser (Electron/Chromium)
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    const outputs = devices.filter((d) => d.kind === "audiooutput");
    audioOutput.innerHTML = '<option value="">시스템 기본값</option>';
    outputs.forEach((d) => {
      const opt = document.createElement("option");
      opt.value = d.deviceId;
      opt.textContent = d.label || `출력 장치 (${d.deviceId.slice(0, 8)})`;
      audioOutput.appendChild(opt);
    });
    const saved = localStorage.getItem("audioOutputDevice") || "";
    if (saved) audioOutput.value = saved;
  } catch (e) { console.error("output devices:", e); }
}
loadAudioDevices();

document.getElementById("audioSaveBtn").addEventListener("click", async () => {
  // Save input device to backend
  const inputVal = audioInput.value;
  try {
    const r = await fetch(`${API}/audio`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        input_device: inputVal === "" ? null : parseInt(inputVal),
      }),
    });
    const res = await r.json();
    if (!res.ok) alert("입력 장치 저장 실패");
  } catch (e) { alert("입력 장치 저장 에러: " + e); }

  // Save output device to localStorage (main window reads this)
  const outputVal = audioOutput.value;
  localStorage.setItem("audioOutputDevice", outputVal);
});

document.getElementById("logBtn").addEventListener("click", () => {
  window.maidAPI?.openBackendLog();
});
document.getElementById("quitBtn").addEventListener("click", () => {
  window.maidAPI?.quit();
});

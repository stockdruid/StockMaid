const { app, BrowserWindow, ipcMain, screen, protocol, net } = require("electron");
const path = require("path");

// Must be called before app.ready — enables fetch() for custom protocol
protocol.registerSchemesAsPrivileged([
  { scheme: "maid-asset", privileges: { standard: true, secure: true, supportFetchAPI: true } },
]);
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");

// ---------------- Pomodoro ----------------
const POMO_TEMPLATES = {
  work_start:  { text: "와쿠와쿠! 공부 시작이야! {master} 힘내!",              emotion: "happy" },
  break_start: { text: "{master} 수고했어! 아냐랑 같이 쉬자!",                 emotion: "happy" },
  work_resume: { text: "으에에? 쉬는 시간 끝났어! 다시 집중이야 {master}!",     emotion: "surprised" },
  done:        { text: "와아! {master} 다 끝냈어! 아냐가 칭찬해줄게! 대단해!", emotion: "happy" },
};

let masterTitle = "아빠";  // updated from backend /settings on startup

function getPOMO_LINES() {
  const lines = {};
  for (const [k, v] of Object.entries(POMO_TEMPLATES)) {
    lines[k] = { text: v.text.replace(/\{master\}/g, masterTitle), emotion: v.emotion };
  }
  return lines;
}

const pomo = {
  phase: "idle", // idle | work | break | done
  endsAt: 0,
  sessionIndex: 0,   // 1-based, 0 when idle
  totalSessions: 4,  // Infinity for unlimited
  workMs: 25 * 60 * 1000,
  breakMs: 5 * 60 * 1000,
  timer: null,
};

function pomoSendLine(key) {
  const line = getPOMO_LINES()[key];
  if (!line) return;
  const body = JSON.stringify(line);
  const req = http.request({
    host: "127.0.0.1", port: 8765, path: "/notify", method: "POST",
    headers: { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(body) },
    timeout: 2000,
  }, (res) => { res.on("data", () => {}); });
  req.on("error", () => {});
  req.write(body);
  req.end();
}

function pomoBroadcast() {
  const remaining = pomo.phase === "idle" || pomo.phase === "done"
    ? 0 : Math.max(0, pomo.endsAt - Date.now());
  const total = Number.isFinite(pomo.totalSessions) ? pomo.totalSessions : null;
  const payload = {
    phase: pomo.phase,
    remainingMs: remaining,
    sessionIndex: pomo.sessionIndex,
    totalSessions: total, // null = unlimited
  };
  if (settingsWin && !settingsWin.isDestroyed()) {
    settingsWin.webContents.send("pomodoro:state", payload);
  }
  if (mainWin && !mainWin.isDestroyed()) {
    mainWin.webContents.send("pomodoro:state", payload);
  }
}

function pomoTick() {
  if (pomo.phase === "idle" || pomo.phase === "done") return;
  if (Date.now() >= pomo.endsAt) {
    pomoTransition();
  }
  pomoBroadcast();
}

function pomoTransition() {
  if (pomo.phase === "work") {
    const finishedSession = pomo.sessionIndex;
    if (Number.isFinite(pomo.totalSessions) && finishedSession >= pomo.totalSessions) {
      pomo.phase = "done";
      pomo.endsAt = Date.now();
      pomoSendLine("done");
      pomoStopTimer();
      return;
    }
    pomo.phase = "break";
    pomo.endsAt = Date.now() + pomo.breakMs;
    pomoSendLine("break_start");
  } else if (pomo.phase === "break") {
    pomo.sessionIndex += 1;
    pomo.phase = "work";
    pomo.endsAt = Date.now() + pomo.workMs;
    pomoSendLine("work_resume");
  }
}

function pomoStopTimer() {
  if (pomo.timer) { clearInterval(pomo.timer); pomo.timer = null; }
}

function pomoStart(cfg) {
  const workMin = Math.max(1, Number(cfg.workMin) || 25);
  const breakMin = Math.max(1, Number(cfg.breakMin) || 5);
  const sessions = cfg.totalSessions === "inf" || cfg.totalSessions === null
    ? Infinity : Math.max(1, Number(cfg.totalSessions) || 4);
  pomo.workMs = workMin * 60 * 1000;
  pomo.breakMs = breakMin * 60 * 1000;
  pomo.totalSessions = sessions;
  pomo.sessionIndex = 1;
  pomo.phase = "work";
  pomo.endsAt = Date.now() + pomo.workMs;
  pomoStopTimer();
  pomo.timer = setInterval(pomoTick, 1000);
  pomoSendLine("work_start");
  pomoBroadcast();
}

function pomoStop() {
  pomoStopTimer();
  pomo.phase = "idle";
  pomo.sessionIndex = 0;
  pomo.endsAt = 0;
  pomoBroadcast();
}

ipcMain.on("pomodoro:start", (_e, cfg) => pomoStart(cfg || {}));
ipcMain.on("pomodoro:stop", () => pomoStop());
ipcMain.on("pomodoro:query", () => pomoBroadcast());
// ------------- /Pomodoro ------------------

let sovitsProc = null;
let backendProc = null;

const GPTSOVITS_DIR =
  process.env.GPTSOVITS_DIR || "C:\\Users\\User\\Downloads\\GPT-SoVITS";

const PROJECT_ROOT = path.join(__dirname, "..");

function resolveBackendExe() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "maid_backend", "maid_backend.exe");
  }
  return path.join(PROJECT_ROOT, "dist", "maid_backend", "maid_backend.exe");
}

function resolveDevPython() {
  const venvPy = path.join(PROJECT_ROOT, ".venv", "Scripts", "python.exe");
  return fs.existsSync(venvPy) ? venvPy : null;
}

function startSovits() {
  const py = path.join(GPTSOVITS_DIR, "venv", "Scripts", "python.exe");
  if (!fs.existsSync(py)) {
    console.error("[sovits] python missing:", py);
    return;
  }
  sovitsProc = spawn(
    py,
    [
      "api_v2.py",
      "-a",
      "127.0.0.1",
      "-p",
      "9880",
      "-c",
      "GPT_SoVITS/configs/tts_infer.yaml",
    ],
    { cwd: GPTSOVITS_DIR, windowsHide: false }
  );
  sovitsProc.stdout.on("data", (d) => process.stdout.write(`[sovits] ${d}`));
  sovitsProc.stderr.on("data", (d) => process.stderr.write(`[sovits] ${d}`));
  sovitsProc.on("exit", (code) => console.log(`[sovits] exit ${code}`));
}

function getBackendLogPath() {
  const logDir = path.join(PROJECT_ROOT, "logs");
  try { fs.mkdirSync(logDir, { recursive: true }); } catch (e) {}
  return path.join(logDir, "backend.log");
}

let _backendStopping = false;
let _backendRestarts = 0;
const _MAX_RESTARTS = 5;

function startBackend() {
  if (_backendStopping) return;
  const logPath = getBackendLogPath();
  const out = fs.openSync(logPath, "a");
  const err = fs.openSync(logPath, "a");

  let cmd, args, cwd;

  // Dev mode: prefer running Python source directly so code edits take effect
  // without rebuilding the PyInstaller exe.
  if (!app.isPackaged) {
    const devPy = resolveDevPython();
    if (devPy) {
      console.log("[backend] dev mode: launching python from .venv -> log:", logPath);
      cmd = devPy;
      args = ["-m", "backend.main"];
      cwd = PROJECT_ROOT;
    } else {
      console.warn("[backend] .venv not found, falling back to compiled exe");
    }
  }

  if (!cmd) {
    const exe = resolveBackendExe();
    if (!fs.existsSync(exe)) {
      console.error("[backend] exe missing:", exe);
      return;
    }
    cmd = exe;
    args = [];
    cwd = path.dirname(exe);
  }

  backendProc = spawn(cmd, args, {
    cwd,
    stdio: ["ignore", out, err],
    windowsHide: true,
    shell: false,
  });

  // Health check: reset restart counter once backend is actually serving
  const hcInterval = setInterval(() => {
    if (!backendProc || _backendStopping) { clearInterval(hcInterval); return; }
    const hc = http.get("http://127.0.0.1:8765/settings", (res) => {
      if (res.statusCode === 200) {
        if (_backendRestarts > 0) {
          console.log("[backend] healthy — reset restart counter");
          _backendRestarts = 0;
        }
        clearInterval(hcInterval);
      }
      res.resume();
    });
    hc.on("error", () => {});
    hc.setTimeout(2000, () => hc.destroy());
  }, 3000);

  backendProc.on("exit", (code) => {
    console.log(`[backend] exited with code ${code}`);
    clearInterval(hcInterval);
    backendProc = null;
    if (_backendStopping) return;
    _backendRestarts++;
    if (_backendRestarts > _MAX_RESTARTS) {
      console.error("[backend] too many restarts, giving up");
      return;
    }
    console.log(`[backend] restarting in 3s (attempt ${_backendRestarts}/${_MAX_RESTARTS})...`);
    setTimeout(startBackend, 3000);
  });
}

function killChildren() {
  _backendStopping = true;
  // Kill backend process directly first, then taskkill as fallback
  if (backendProc && !backendProc.killed) {
    try { backendProc.kill("SIGTERM"); } catch (e) {}
    try { spawn("taskkill", ["/pid", String(backendProc.pid), "/f", "/t"]); } catch (e) {}
  }
  if (sovitsProc && !sovitsProc.killed) {
    try { sovitsProc.kill("SIGTERM"); } catch (e) {}
    try { spawn("taskkill", ["/pid", String(sovitsProc.pid), "/f", "/t"]); } catch (e) {}
  }
  // Fallback: kill by image name
  try { spawn("taskkill", ["/im", "maid_backend.exe", "/f"]); } catch (e) {}
  try {
    spawn("wmic", [
      "process", "where",
      "CommandLine like '%backend.main%' and Name='python.exe'",
      "delete",
    ]);
  } catch (e) {}
}

let mainWin = null;
let settingsWin = null;
let dragState = null;

function createWindow() {
  const win = new BrowserWindow({
    width: 480,
    height: 720,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    resizable: true,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: false,
      preload: path.join(__dirname, "preload.js"),
    },
  });
  mainWin = win;
  win.webContents.on("context-menu", (e) => e.preventDefault());
  win.loadFile(path.join(__dirname, "renderer", "index.html"));
}

ipcMain.handle("get-vrm-buffer", () => {
  const fs = require("fs");
  try {
    const vrm = path.join(process.resourcesPath, "vrm", "MANUKA_lilToon.vrm");
    return fs.readFileSync(vrm);
  } catch { return null; }
});

ipcMain.on("drag-start", () => {
  if (!mainWin) return;
  const [winX, winY] = mainWin.getPosition();
  const cursor = screen.getCursorScreenPoint();
  dragState = { winX, winY, cursorX: cursor.x, cursorY: cursor.y };
});
ipcMain.on("drag-move", () => {
  if (!mainWin || !dragState) return;
  const cursor = screen.getCursorScreenPoint();
  const dx = cursor.x - dragState.cursorX;
  const dy = cursor.y - dragState.cursorY;
  mainWin.setPosition(dragState.winX + dx, dragState.winY + dy);
  syncSettingsPos();
});
ipcMain.on("drag-end", () => {
  dragState = null;
});

const BASE_W = 480;
const BASE_H = 720;
ipcMain.on("resize-window", (_e, factor) => {
  if (!mainWin) return;
  const f = Math.max(0.3, Math.min(3.0, Number(factor) || 1.0));
  const w = Math.max(160, Math.round(BASE_W * f));
  const h = Math.max(240, Math.round(BASE_H * f));
  mainWin.setSize(w, h);
});

ipcMain.on("open-settings", () => {
  if (settingsWin && !settingsWin.isDestroyed()) {
    settingsWin.focus();
    return;
  }
  if (!mainWin) return;
  const [mx, my] = mainWin.getPosition();
  const [mw] = mainWin.getSize();
  settingsWin = new BrowserWindow({
    width: 320,
    height: 320,
    x: mx + mw + 8,
    y: my,
    frame: false,
    transparent: true,
    alwaysOnTop: true,
    resizable: false,
    skipTaskbar: true,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, "preload.js"),
    },
  });
  settingsWin.webContents.on("context-menu", (e) => e.preventDefault());
  settingsWin.loadFile(path.join(__dirname, "renderer", "settings.html"));
  settingsWin.on("closed", () => { settingsWin = null; });
  // Delay blur-close so button clicks inside the window can fire first
  settingsWin.on("blur", () => {
    setTimeout(() => {
      if (settingsWin && !settingsWin.isDestroyed()) settingsWin.close();
    }, 200);
  });
});

// Settings window follows main window position
function syncSettingsPos() {
  if (!settingsWin || settingsWin.isDestroyed() || !mainWin) return;
  const [mx, my] = mainWin.getPosition();
  const [mw] = mainWin.getSize();
  settingsWin.setPosition(mx + mw + 8, my);
}

ipcMain.on("close-settings", () => {
  if (settingsWin && !settingsWin.isDestroyed()) settingsWin.close();
});

ipcMain.on("open-backend-log", () => {
  const { shell } = require("electron");
  shell.openPath(getBackendLogPath());
});

ipcMain.on("quit-app", () => {
  app.quit();
});

let assetPort = 0;
function startAssetServer() {
  return new Promise((resolve) => {
    const srv = http.createServer((req, res) => {
      const filePath = path.join(process.resourcesPath, "vrm", "MANUKA_lilToon.vrm");
      try {
        const stat = fs.statSync(filePath);
        res.writeHead(200, {
          "Content-Type": "application/octet-stream",
          "Content-Length": stat.size,
          "Access-Control-Allow-Origin": "*",
        });
        fs.createReadStream(filePath).pipe(res);
      } catch {
        res.writeHead(404);
        res.end("Not found");
      }
    });
    srv.listen(0, "127.0.0.1", () => {
      assetPort = srv.address().port;
      console.log("Asset server on port", assetPort);
      resolve();
    });
  });
}

ipcMain.handle("get-vrm-url", () => {
  if (assetPort) return `http://127.0.0.1:${assetPort}/model.vrm`;
  return null;
});

function fetchMasterTitle() {
  const req = http.get("http://127.0.0.1:8765/settings", (res) => {
    let data = "";
    res.on("data", (chunk) => { data += chunk; });
    res.on("end", () => {
      try {
        const parsed = JSON.parse(data);
        if (parsed.master_title) masterTitle = parsed.master_title;
      } catch (e) {}
    });
  });
  req.on("error", () => {});
  req.setTimeout(3000, () => req.destroy());
}

app.whenReady().then(async () => {
  await startAssetServer();
  startSovits();
  setTimeout(startBackend, 3000);
  // Fetch master title after backend has had time to start
  setTimeout(fetchMasterTitle, 15000);
  createWindow();
});

app.on("window-all-closed", () => {
  killChildren();
  app.quit();
});
app.on("before-quit", killChildren);

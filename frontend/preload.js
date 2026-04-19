const { contextBridge, ipcRenderer } = require("electron");
const path = require("path");

contextBridge.exposeInMainWorld("maidAPI", {
  dragStart: () => ipcRenderer.send("drag-start"),
  dragMove: () => ipcRenderer.send("drag-move"),
  dragEnd: () => ipcRenderer.send("drag-end"),
  resizeWindow: (factor) => ipcRenderer.send("resize-window", factor),
  openSettings: () => ipcRenderer.send("open-settings"),
  closeSettings: () => ipcRenderer.send("close-settings"),
  openBackendLog: () => ipcRenderer.send("open-backend-log"),
  quit: () => ipcRenderer.send("quit-app"),
  getVrmPath: () => {
    try {
      return path.join(process.resourcesPath, "vrm", "MANUKA_lilToon.vrm");
    } catch { return null; }
  },
  getVrmUrl: () => ipcRenderer.invoke("get-vrm-url"),
  isPackaged: (() => { try { return !process.defaultApp; } catch { return false; } })(),
  pomoStart: (cfg) => ipcRenderer.send("pomodoro:start", cfg),
  pomoStop: () => ipcRenderer.send("pomodoro:stop"),
  pomoQuery: () => ipcRenderer.send("pomodoro:query"),
  onPomoState: (cb) => ipcRenderer.on("pomodoro:state", (_e, s) => cb(s)),
});

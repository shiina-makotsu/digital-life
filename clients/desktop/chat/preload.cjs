const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('desktopChat', Object.freeze({
  send: (message) => ipcRenderer.invoke('chat:send', message),
  receive: () => ipcRenderer.invoke('chat:receive'),
  acknowledge: (id) => ipcRenderer.invoke('chat:acknowledge', id),
  mouseProgramsAvailable: () => ipcRenderer.invoke('chat:mouse-programs'),
  reviewMouseProgram: (id) => ipcRenderer.invoke('chat:mouse-program', id),
  close: () => ipcRenderer.invoke('chat:close'),
}))

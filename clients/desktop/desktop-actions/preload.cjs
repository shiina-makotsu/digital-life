const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('desktopActions', Object.freeze({
  load: () => ipcRenderer.invoke('desktop-actions:load'),
  submit: (input) => ipcRenderer.invoke('desktop-actions:submit', input),
  pick: (point) => ipcRenderer.send('desktop-actions:pick', point),
}))

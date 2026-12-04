const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('roomDesktop', Object.freeze({
  getProjection: () => ipcRenderer.invoke('room:projection'),
  onProjection: (listener) => {
    const receive = (_event, value) => listener(value)
    ipcRenderer.on('room:state', receive)
    return () => ipcRenderer.removeListener('room:state', receive)
  },
  openRoom: () => ipcRenderer.invoke('room:show'),
  hidePet: () => ipcRenderer.invoke('room:hide-pet'),
  showPet: () => ipcRenderer.invoke('room:show-pet'),
  chatAvailable: () => ipcRenderer.invoke('room:chat-available'),
  openChat: () => ipcRenderer.invoke('room:open-chat'),
  onPointer: (listener) => {
    const receive = (_event, value) => listener(value)
    ipcRenderer.on('room:pointer', receive)
    return () => ipcRenderer.removeListener('room:pointer', receive)
  },
  openFilePanel: () => ipcRenderer.invoke('room:open-file-panel'),
  onFileMotion: (listener) => {
    const receive = (_event, value) => listener(value)
    ipcRenderer.on('room:file-motion', receive)
    return () => ipcRenderer.removeListener('room:file-motion', receive)
  },
  reportHit: (hit) => ipcRenderer.invoke('room:hit-test', hit),
  movePet: (delta) => ipcRenderer.invoke('room:move-pet', delta),
  readSprite: (name) => ipcRenderer.invoke('room:read-sprite', name),
}))

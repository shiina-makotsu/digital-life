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
}))

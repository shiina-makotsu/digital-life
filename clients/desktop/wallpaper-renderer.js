import { BrowserWindow } from 'electron'

export async function wallpaperImage(roomPath, projection) {
  const window = new BrowserWindow({
    width: 1600, height: 900, show: false, frame: false,
    webPreferences: { offscreen: true, backgroundThrottling: false, sandbox: true,
      contextIsolation: true, nodeIntegration: false, devTools: false },
  })
  let timeout
  try {
    window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
    window.webContents.on('will-navigate', (event) => event.preventDefault())
    const render = async () => {
      await window.loadFile(roomPath, { query: { surface: 'wallpaper-frame' } })
      const ready = await window.webContents.executeJavaScript(`window.drawWallpaperFrame(${JSON.stringify(projection)})`)
      if (!ready) throw new Error('wallpaper_frame_unavailable')
      const image = await window.webContents.capturePage(undefined, { stayHidden: true })
      if (image.isEmpty()) throw new Error('wallpaper_frame_unavailable')
      return image.toPNG()
    }
    return await Promise.race([render(), new Promise((_, reject) => {
      timeout = setTimeout(() => reject(new Error('wallpaper_frame_timeout')), 6000)
    })])
  } finally {
    clearTimeout(timeout)
    if (!window.isDestroyed()) window.destroy()
  }
}

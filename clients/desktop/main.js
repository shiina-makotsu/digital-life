import { app, BrowserWindow, ipcMain, Menu, nativeImage, screen, Tray } from 'electron'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { connectionConfig, followRoom, projectionVersion } from './session.js'

const roomPath = fileURLToPath(new URL('./room/index.html', import.meta.url))
const roomUrl = pathToFileURL(roomPath).href
const preload = fileURLToPath(new URL('./preload.cjs', import.meta.url))
const windows = new Map()
const stop = new AbortController()
let latest = { protocol_version: projectionVersion, connection: 'unconfigured', snapshot: null }
let tray
let clickThrough = false

function pushProjection(value) {
  latest = value
  for (const window of windows.values()) {
    if (!window.isDestroyed() && window.webContents.getURL().startsWith(roomUrl + '?')) {
      window.webContents.send('room:state', value)
    }
  }
}

function petOrigin(width, height) {
  const work = screen.getPrimaryDisplay().workArea
  return { x: work.x + Math.max(0, work.width - width - 24), y: work.y + Math.max(0, work.height - height - 24) }
}

function showSurface(surface) {
  const existing = windows.get(surface)
  if (existing) {
    if (surface === 'pet') existing.showInactive()
    else existing.show()
    return
  }
  const pet = surface === 'pet'
  const width = pet ? 260 : 730
  const height = pet ? 209 : 552
  const window = new BrowserWindow({
    width,
    height,
    ...(pet ? petOrigin(width, height) : { minWidth: 370, minHeight: 460 }),
    title: pet ? 'Makotsu · 数字生命' : '数字生命 · 房间',
    show: false,
    frame: !pet,
    transparent: pet,
    backgroundColor: pet ? '#00000000' : '#f2eefb',
    skipTaskbar: pet,
    alwaysOnTop: pet,
    resizable: !pet,
    webPreferences: { preload, sandbox: true, contextIsolation: true, nodeIntegration: false },
  })
  windows.set(surface, window)
  if (pet) window.setIgnoreMouseEvents(clickThrough)
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  window.webContents.on('will-navigate', (event) => event.preventDefault())
  window.webContents.on('will-attach-webview', (event) => event.preventDefault())
  window.on('closed', () => windows.delete(surface))
  window.once('ready-to-show', () => {
    if (pet) window.showInactive()
    else window.show()
  })
  void window.loadFile(roomPath, { query: { surface } }).catch(() => {
    if (!window.isDestroyed()) window.close()
  })
}

function action(name, handler) {
  ipcMain.handle(name, (event) => {
    const frame = event.senderFrame
    const surface = [...windows].find(([, window]) => event.sender === window.webContents)?.[0]
    if (!surface || !frame || frame.parent !== null || frame.url !== `${roomUrl}?surface=${surface}`) {
      throw new Error('invalid_window')
    }
    return handler()
  })
}

function icon() {
  const width = 24
  const pixels = Buffer.alloc(width * width * 4)
  for (let row = 0; row < width; row++) {
    for (let col = 0; col < width; col++) {
      const distance = (col - 11.5) ** 2 + (row - 11.5) ** 2
      if (distance > 110) continue
      const color = distance < 30 ? 0xfff9f4 : col < 12 ? 0x7c5fda : 0xb86bb7
      const offset = 4 * (row * width + col)
      pixels.writeUInt32LE(0xff000000 + color, offset)
    }
  }
  return nativeImage.createFromBitmap(pixels, { width, height: width })
}

function trayMenu() {
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: '显示桌宠', click: () => showSurface('pet') },
    { label: '隐藏桌宠', click: () => windows.get('pet')?.hide() },
    { label: '打开房间', click: () => showSurface('room') },
    {
      label: '桌宠点击穿透',
      type: 'checkbox',
      checked: clickThrough,
      click: (item) => {
        clickThrough = item.checked
        windows.get('pet')?.setIgnoreMouseEvents(clickThrough)
      },
    },
    { type: 'separator' },
    { label: '退出桌面客户端', click: () => app.quit() },
  ]))
}

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('window-all-closed', () => {})
  app.on('before-quit', () => stop.abort())
  app.on('activate', () => showSurface('room'))
  app.on('second-instance', () => { if (app.isReady()) showSurface('room') })

  void app.whenReady().then(() => {
    tray = new Tray(icon())
    tray.setToolTip('数字生命')
    trayMenu()
    tray.on('click', () => showSurface('room'))
    action('room:projection', () => latest)
    action('room:show', () => showSurface('room'))
    action('room:hide-pet', () => windows.get('pet')?.hide())
    action('room:show-pet', () => showSurface('pet'))
    screen.on('display-removed', () => {
      const pet = windows.get('pet')
      if (pet && !screen.getAllDisplays().some((display) => {
        const { x, y, width, height } = display.workArea
        const bounds = pet.getBounds()
        return bounds.x < x + width && bounds.x + bounds.width > x
          && bounds.y < y + height && bounds.y + bounds.height > y
      })) {
        const { width, height } = pet.getBounds()
        const { x, y } = petOrigin(width, height)
        pet.setPosition(x, y)
      }
    })
    showSurface('pet')
    try {
      const config = connectionConfig(process.env)
      void followRoom(config, pushProjection, stop.signal).catch(() => pushProjection({
        ...latest, connection: 'disconnected',
      }))
    } catch {
      pushProjection(latest)
    }
  }).catch(() => {
    console.error('The desktop window or tray could not start.')
    app.quit()
  })
}

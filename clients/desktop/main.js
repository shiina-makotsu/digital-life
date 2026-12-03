import { app, BrowserWindow, ipcMain, Menu, nativeImage, screen, Tray } from 'electron'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { connectionConfig, followRoom, projectionVersion } from './session.js'
import { createFixtureChat } from './chat-session.js'

const roomPath = fileURLToPath(new URL('./room/index.html', import.meta.url))
const roomUrl = pathToFileURL(roomPath).href
const preload = fileURLToPath(new URL('./preload.cjs', import.meta.url))
const chatPath = fileURLToPath(new URL('./chat/index.html', import.meta.url))
const chatUrl = pathToFileURL(chatPath).href
const chatPreload = fileURLToPath(new URL('./chat/preload.cjs', import.meta.url))
const windows = new Map()
const stop = new AbortController()
let latest = { protocol_version: projectionVersion, connection: 'unconfigured', snapshot: null }
let tray
let clickThrough = false
let fixtureChat

function pushProjection(value) {
  latest = { ...value, sampled_at_ms: Date.now() }
  for (const window of windows.values()) {
    if (!window.isDestroyed() && window.webContents.getURL().startsWith(roomUrl + '?')) {
      window.webContents.send('room:state', latest)
    }
  }
}

function petOrigin(width, height) {
  const work = screen.getPrimaryDisplay().workArea
  return { x: work.x + Math.max(0, work.width - width - 24), y: work.y + Math.max(0, work.height - height - 24) }
}

function showSurface(surface) {
  if (surface === 'chat' && !fixtureChat) return
  const existing = windows.get(surface)
  if (existing) {
    if (surface === 'pet') existing.showInactive()
    else existing.show()
    return
  }
  const pet = surface === 'pet'
  const chat = surface === 'chat'
  const width = chat ? 450 : pet ? 260 : 730
  const height = chat ? 560 : pet ? 209 : 552
  const window = new BrowserWindow({
    width,
    height,
    ...(pet ? petOrigin(width, height) : { minWidth: 370, minHeight: 460 }),
    title: chat ? 'Makotsu · 聊天演练' : pet ? 'Makotsu · 数字生命' : '数字生命 · 房间',
    show: chat,
    frame: !pet,
    transparent: pet,
    backgroundColor: pet ? '#00000000' : '#f2eefb',
    skipTaskbar: pet,
    alwaysOnTop: pet,
    resizable: !pet,
    webPreferences: { preload: chat ? chatPreload : preload, sandbox: true, contextIsolation: true, nodeIntegration: false },
  })
  windows.set(surface, window)
  if (pet) window.setIgnoreMouseEvents(clickThrough)
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  window.webContents.on('will-navigate', (event) => event.preventDefault())
  window.webContents.on('will-attach-webview', (event) => event.preventDefault())
  if (chat) window.on('close', (event) => {
    if (stop.signal.aborted) return
    event.preventDefault()
    window.hide()
  })
  window.on('closed', () => windows.delete(surface))
  window.once('ready-to-show', () => {
    if (pet) window.showInactive()
    else if (!chat) window.show()
  })
  void window.loadFile(chat ? chatPath : roomPath, { query: { surface } }).catch(() => {
    if (!window.isDestroyed()) window.close()
  })
}

function action(name, handler, chat = false) {
  ipcMain.handle(name, (event, input) => {
    const frame = event.senderFrame
    const [surface, source] = [...windows].find(([, window]) => event.sender === window.webContents) || []
    const url = chat ? chatUrl : roomUrl
    if (!surface || !frame || frame.parent !== null || frame.url !== `${url}?surface=${surface}`
      || (chat ? surface !== 'chat' || !source.isVisible() || source.isMinimized() : surface === 'chat')) {
      throw new Error('invalid_window')
    }
    return handler(input)
  })
}

function chatAction(name, handler) {
  action(name, async (input) => {
    try { return { value: await handler(input) } }
    catch (error) {
      const codes = ['invalid', 'denied', 'conflict']
      return { error: codes.includes(error.message) ? error.message : 'unavailable' }
    }
  }, true)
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
    ...(fixtureChat ? [{ label: '聊天演练', click: () => showSurface('chat') }] : []),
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
    try { fixtureChat = createFixtureChat(process.env, stop.signal) } catch { /* Keep the room usable. */ }
    tray = new Tray(icon())
    tray.setToolTip('数字生命')
    trayMenu()
    tray.on('click', () => showSurface('room'))
    action('room:projection', () => latest)
    action('room:show', () => showSurface('room'))
    action('room:hide-pet', () => windows.get('pet')?.hide())
    action('room:show-pet', () => showSurface('pet'))
    action('room:chat-available', () => Boolean(fixtureChat))
    action('room:open-chat', () => showSurface('chat'))
    if (fixtureChat) {
      chatAction('chat:send', fixtureChat.send)
      chatAction('chat:receive', fixtureChat.receive)
      chatAction('chat:acknowledge', fixtureChat.acknowledge)
    }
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

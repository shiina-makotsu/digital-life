import { app, BrowserWindow, ipcMain, Menu, nativeImage, powerMonitor, screen, Tray } from 'electron'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { connectionConfig, followRoom, projectionVersion } from './session.js'
import { createFixtureChat } from './chat-session.js'
import { followLife, pluginConfig } from './life.js'
import { WallpaperController } from './wallpaper-controller.js'
import { WallpaperHost } from './wallpaper-host.js'
import { wallpaperImage } from './wallpaper-renderer.js'
import { windowsWallpaper } from './windows-wallpaper.js'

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
const legacy = process.env.DL_DESKTOP_LEGACY_REHEARSAL === '1'
const plugins = new Map()
let locked = false
let pointerTimer
let systemWallpaper
let wallpaperStatus = 'off'
let wallpaperTransition
let quitPending = false
let quitAllowed = false
const sprites = new Set(['desk.png', 'fidgets.png', 'gestures.png', 'kitchen.png', 'makotsu_idle_front.png',
  'makotsu_walk.png', 'movement.png', 'postures.png', 'relaxed-postures.png', 'rest.png'])

function projectionFor(surface) {
  return plugins.get(surface)?.projection || latest
}

function pushPlugin(surface, projection) {
  const plugin = plugins.get(surface)
  plugin.projection = { ...projection, sampled_at_ms: Date.now() }
  const window = windows.get(surface)
  if (!window?.isDestroyed() && window?.webContents.getURL().startsWith(roomUrl + '?')) {
    window.webContents.send('room:state', plugin.projection)
  }
  if (projection.connection === 'denied') window?.hide()
  if (surface === 'wallpaper' && systemWallpaper) {
    systemWallpaper.update(plugin.projection)
    if (projection.connection === 'denied' && systemWallpaper.active) changeWallpaper(false)
  }
}

function showPlugin(surface) {
  if (!plugins.has(surface) || locked) return
  showSurface(surface)
  startReader(surface)
}

function startReader(surface) {
  const plugin = plugins.get(surface)
  if (!plugin || plugin.reader || locked) return
  const reader = new AbortController()
  plugin.reader = reader
  void followLife(plugin.config, (value) => pushPlugin(surface, value), reader.signal).finally(() => {
    if (plugin.reader === reader) plugin.reader = null
  })
}

function stopReader(surface) {
  const plugin = plugins.get(surface)
  plugin?.reader?.abort()
  if (plugin) plugin.reader = null
}

function hidePlugin(surface) {
  if (surface !== 'wallpaper' || !systemWallpaper?.active || locked) stopReader(surface)
  windows.get(surface)?.hide()
}

function reportWallpaper(status) {
  wallpaperStatus = status
  if (tray && !quitPending) trayMenu()
}

function changeWallpaper(enabled, { preserveReader = false } = {}) {
  if (!systemWallpaper || wallpaperTransition || quitPending) return
  const job = async () => {
    if (enabled) {
      await systemWallpaper.start()
      if (!systemWallpaper.active || quitPending) return
      const plugin = plugins.get('wallpaper')
      if (plugin.reader && !locked) systemWallpaper.update(plugin.projection)
      startReader('wallpaper')
    } else {
      await systemWallpaper.stop()
      if (!preserveReader && !windows.get('wallpaper')?.isVisible()) stopReader('wallpaper')
    }
  }
  wallpaperTransition = job().catch(() => reportWallpaper('wallpaper_unavailable')).finally(() => {
    wallpaperTransition = null
    if (!quitPending) trayMenu()
  })
}

function pushProjection(value) {
  latest = { ...value, sampled_at_ms: Date.now() }
  for (const [surface, window] of windows) {
    if (plugins.has(surface)) continue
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
    if (surface === 'pet' || surface === 'desktop') existing.showInactive()
    else existing.show()
    return
  }
  const pet = surface === 'pet' || surface === 'desktop'
  const desktop = surface === 'desktop'
  const chat = surface === 'chat'
  const width = chat ? 450 : desktop ? 240 : pet ? 260 : 730
  const height = chat ? 560 : desktop ? 240 : pet ? 209 : 552
  const window = new BrowserWindow({
    width,
    height,
    ...(pet ? petOrigin(width, height) : { minWidth: 370, minHeight: 460 }),
    title: chat ? 'Makotsu · 聊天演练' : pet ? 'Makotsu · 桌宠' : surface === 'wallpaper' ? 'Makotsu · 生活壁纸预览' : '数字生命 · 房间',
    show: chat,
    frame: !pet,
    transparent: pet,
    focusable: !desktop,
    backgroundColor: pet ? '#00000000' : '#f2eefb',
    skipTaskbar: pet,
    alwaysOnTop: pet,
    resizable: !pet,
    webPreferences: { preload: chat ? chatPreload : preload, sandbox: true, contextIsolation: true, nodeIntegration: false },
  })
  windows.set(surface, window)
  if (pet) window.setIgnoreMouseEvents(desktop || clickThrough)
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  window.webContents.on('will-navigate', (event) => event.preventDefault())
  window.webContents.on('will-attach-webview', (event) => event.preventDefault())
  if (chat) window.on('close', (event) => {
    if (stop.signal.aborted) return
    event.preventDefault()
    window.hide()
  })
  window.on('closed', () => windows.delete(surface))
  if (surface === 'wallpaper') window.on('closed', () => hidePlugin(surface))
  window.once('ready-to-show', () => {
    if (plugins.get(surface)?.projection?.connection === 'denied' || locked) return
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
    return handler(input, surface, source)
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
  const pet = legacy ? 'pet' : 'desktop'
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: '显示桌宠', enabled: legacy || plugins.has(pet), click: () => legacy ? showSurface(pet) : showPlugin(pet) },
    { label: '隐藏桌宠', enabled: legacy || plugins.has(pet), click: () => hidePlugin(pet) },
    ...(legacy ? [{ label: '打开房间', click: () => showSurface('room') }] : []),
    { label: '生活壁纸预览', enabled: plugins.has('wallpaper'), click: () => showPlugin('wallpaper') },
    { label: '关闭生活壁纸预览', enabled: plugins.has('wallpaper'), click: () => hidePlugin('wallpaper') },
    ...(systemWallpaper ? [
      { label: systemWallpaper.active ? '关闭 Windows 生活壁纸' : '启用 Windows 生活壁纸',
        enabled: plugins.has('wallpaper') && !wallpaperTransition && !locked,
        click: () => changeWallpaper(!systemWallpaper.active) },
      { label: ({ off: '系统壁纸关闭', awaiting_snapshot: '等待已授权的生活状态', applied: '生活壁纸已应用',
        partly_applied: '部分屏幕已应用', apply_unconfirmed: '系统变更待核实', static_wallpaper_required: '当前桌面需要先选一张静态图片',
        no_restorable_display: '暂无可还原的显示器', restore_pending: '部分显示器待恢复',
        user_wallpaper_kept: '已保留你后来设置的壁纸', wallpaper_unavailable: '系统壁纸宿主暂不可用' })[wallpaperStatus],
      enabled: false },
      ...(wallpaperStatus === 'restore_pending' ? [{ label: '重试恢复原壁纸', enabled: !wallpaperTransition,
        click: () => changeWallpaper(false) }] : []),
    ] : []),
    ...(fixtureChat ? [{ label: '聊天演练', click: () => showSurface('chat') }] : []),
    {
      label: '桌宠点击穿透',
      type: 'checkbox',
      checked: clickThrough,
      click: (item) => {
        clickThrough = item.checked
        windows.get(pet)?.setIgnoreMouseEvents(clickThrough || !legacy)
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
  app.on('before-quit', (event) => {
    if (systemWallpaper && !quitAllowed) {
      event.preventDefault()
      if (quitPending) return
      quitPending = true
      stopReader('wallpaper')
      void (async () => {
        await wallpaperTransition
        await systemWallpaper.stop()
      })().catch(() => {}).finally(() => {
        quitAllowed = true
        app.quit()
      })
      return
    }
    stop.abort()
    clearInterval(pointerTimer)
    for (const plugin of plugins.values()) plugin.reader?.abort()
  })
  app.on('activate', () => legacy ? showSurface('room') : showPlugin('desktop'))
  app.on('second-instance', () => { if (app.isReady()) legacy ? showSurface('room') : showPlugin('desktop') })

  void app.whenReady().then(() => {
    try { fixtureChat = createFixtureChat(process.env, stop.signal) } catch { /* Keep the room usable. */ }
    if (!legacy) for (const surface of ['desktop', 'wallpaper']) {
      try {
        const config = pluginConfig(process.env, surface)
        if (config) plugins.set(surface, { config, reader: null, projection: { ...latest } })
      } catch { console.error(`Invalid ${surface} plugin configuration`) }
    }
    if (!legacy && process.platform === 'win32') {
      const host = new WallpaperHost(join(app.getPath('userData'), 'life-wallpaper'), windowsWallpaper())
      systemWallpaper = new WallpaperController(host, (projection) => wallpaperImage(roomPath, projection), reportWallpaper)
    }
    tray = new Tray(icon())
    tray.setToolTip('数字生命')
    trayMenu()
    // 异常退出的系统修改通过本机记录恢复。宿主每次启动仍需用户显式启用。
    if (systemWallpaper) changeWallpaper(false, { preserveReader: true })
    tray.on('click', () => legacy ? showSurface('room') : showPlugin('desktop'))
    action('room:projection', (_, surface) => projectionFor(surface))
    action('room:show', () => { if (legacy) showSurface('room') })
    action('room:hide-pet', () => hidePlugin(legacy ? 'pet' : 'desktop'))
    action('room:show-pet', () => legacy ? showSurface('pet') : showPlugin('desktop'))
    action('room:chat-available', () => Boolean(fixtureChat))
    action('room:open-chat', () => showSurface('chat'))
    action('room:read-sprite', async (name, surface) => {
      if (surface !== 'desktop' || typeof name !== 'string' || !sprites.has(name)) throw new Error('invalid_sprite')
      // 文件 URL 会污染 Canvas。仅通过固定白名单读取本项目图集用于透明像素判定。
      const asset = await readFile(new URL(`./room/assets/makotsu/${name}`, import.meta.url))
      return `data:image/png;base64,${asset.toString('base64')}`
    })
    action('room:hit-test', (hit, surface, window) => {
      if (surface === 'desktop') window.setIgnoreMouseEvents(clickThrough || hit !== true)
    })
    action('room:move-pet', (delta, surface, window) => {
      if (surface !== 'desktop' || !Number.isInteger(delta?.x) || !Number.isInteger(delta?.y)
        || Math.abs(delta.x) > 160 || Math.abs(delta.y) > 160) return
      const [x, y] = window.getPosition()
      window.setPosition(x + delta.x, y + delta.y)
    })
    if (fixtureChat) {
      chatAction('chat:send', fixtureChat.send)
      chatAction('chat:receive', fixtureChat.receive)
      chatAction('chat:acknowledge', fixtureChat.acknowledge)
    }
    screen.on('display-removed', () => {
      const pet = windows.get(legacy ? 'pet' : 'desktop')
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
    screen.on('display-added', () => {
      if (systemWallpaper && !systemWallpaper.active && wallpaperStatus === 'restore_pending') changeWallpaper(false)
    })
    if (!legacy) {
      // 透明区域继续交给桌面。即使窗体处于穿透态，也能读取系统光标进行命中检测。
      let wasInside = false
      pointerTimer = setInterval(() => {
        const pet = windows.get('desktop')
        if (locked || clickThrough || !pet?.isVisible()) return
        const point = screen.getCursorScreenPoint()
        const box = pet.getBounds()
        const x = point.x - box.x
        const y = point.y - box.y
        const inside = x >= 0 && y >= 0 && x < box.width && y < box.height
        if (inside || wasInside) pet.webContents.send('room:pointer', { x, y })
        if (!inside) pet.setIgnoreMouseEvents(true)
        wasInside = inside
      }, 70)
      const restore = new Set()
      const pauses = new Set()
      const suspendDisplay = (reason) => {
        pauses.add(reason)
        if (locked) return
        locked = true
        systemWallpaper?.pause(true)
        for (const surface of plugins.keys()) {
          if (windows.get(surface)?.isVisible()) restore.add(surface)
          hidePlugin(surface)
        }
        stopReader('wallpaper')
      }
      const resumeDisplay = (reason) => {
        pauses.delete(reason)
        if (!locked || pauses.size > 0) return
        locked = false
        systemWallpaper?.pause(false)
        for (const surface of restore) showPlugin(surface)
        if (systemWallpaper?.active) startReader('wallpaper')
        restore.clear()
      }
      powerMonitor.on('lock-screen', () => suspendDisplay('lock'))
      powerMonitor.on('unlock-screen', () => resumeDisplay('lock'))
      powerMonitor.on('suspend', () => suspendDisplay('system'))
      powerMonitor.on('resume', () => resumeDisplay('system'))
      showPlugin('desktop')
      if (process.env.DL_DESKTOP_WALLPAPER_PREVIEW === '1') showPlugin('wallpaper')
      return
    }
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

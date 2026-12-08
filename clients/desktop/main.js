import { app, BrowserWindow, ipcMain, Menu, nativeImage, powerMonitor, screen, shell, Tray } from 'electron'
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { connectionConfig, followRoom, projectionVersion } from './session.js'
import { createFixtureChat } from './chat-session.js'
import { followLife, pluginConfig } from './life.js'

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
let clockSyncAt = 0
const outfitGroups = [
  ['日常装束', {
    coat:'原版外套', 'coat-elegant':'骷髅蕾丝裙', 'coat-punk':'银扣束腰裤装',
    'coat-knit':'高领毛衣裙', 'coat-mesh':'网纱短上衣与双腰带裙',
  }],
  ['内衣', {
    underwear:'蓝绣骷髅', 'underwear-bow':'缎带束边', 'underwear-cross':'交叉骨扣',
    'underwear-bone':'野性骨饰', 'underwear-veil':'骷髅帽短裙',
  }],
  ['睡衣', {
    pajamas:'原版蓝绣长裙', 'pajamas-robe':'骷髅浴袍', 'pajamas-shorts':'背心短裤',
    'pajamas-slip':'半透骷髅边长裙', 'pajamas-shirt':'长款纽扣睡衣',
  }],
]
const outfitChoices = Object.fromEntries(outfitGroups.map(([, choices]) => {
  const family = Object.keys(choices)[0]
  return [family, family]
}))
let desktopOutfitMode = 'auto'
const managed = ['desktop', 'wallpaper'].includes(process.env.DL_DESKTOP_SURFACE)
const managedSurface = managed ? process.env.DL_DESKTOP_SURFACE : null
const lifecycleFile = managed ? process.env.DL_DESKTOP_LIFECYCLE_FILE : null
const launchId = managed ? process.env.DL_DESKTOP_LAUNCH_ID : undefined
const legacy = !managed && process.env.DL_DESKTOP_LEGACY_REHEARSAL === '1'
const plugins = new Map()
let locked = false
let pointerTimer
let fileInteractions
let systemWallpaper
let wallpaperStatus = 'off'
let wallpaperTransition
let quitPending = false
let quitAllowed = false
let reportedConnection
let launchFailed = false
let supervisorTimer

function loadPlugin(name) {
  const url = managed
    ? pathToFileURL(join(process.env.DL_DESKTOP_PLUGIN_DIR, name + '.js'))
    : new URL('./' + name + '.js', import.meta.url)
  return import(url.href)
}

function reportLifecycle(state, error) {
  if (!lifecycleFile) return
  // Windows 图形进程不一定有终端输出。由桌面宿主记录它实际到达的状态。
  try {
    writeFileSync(lifecycleFile, JSON.stringify({ state, launch_id: launchId, pid: process.pid, ...(error ? { error } : {}) }))
  } catch {
    console.warn('Cannot write the desktop plugin lifecycle state.')
  }
}

function projectionFor(surface) {
  const value = plugins.get(surface)?.projection || latest
  return surface === 'desktop' ? {...value, outfit_mode:desktopOutfitMode, outfit_choices:outfitChoices} : value
}

function outfitFile() {
  return join(app.getPath('userData'), 'desktop-outfit.txt')
}

function setDesktopOutfit(mode) {
  desktopOutfitMode = mode
  if (mode !== 'auto') outfitChoices[mode.split('-')[0]] = mode
  try {
    const path = outfitFile()
    writeFileSync(path + '.new', JSON.stringify({mode, choices:outfitChoices}) + '\n', 'utf8')
    renameSync(path + '.new', path)
  } catch { console.warn('Cannot save the desktop outfit preference.') }
  const pet = windows.get('desktop')
  if (pet && !pet.isDestroyed()) pet.webContents.send('room:state', projectionFor('desktop'))
}

function syncLocalClock(projection) {
  if (!process.env.DL_LOCAL_CONSOLE_DIR || !fixtureChat || projection.connection !== 'connected'
    || projection.snapshot?.environment !== 'desktop' || Date.now() < clockSyncAt) return
  const zone = new Intl.DateTimeFormat().resolvedOptions().timeZone
  if (!zone || zone === projection.snapshot.world_timezone) return
  clockSyncAt = Date.now() + 15000
  void fixtureChat.syncClock(zone).catch(() => {})
}

function pushPlugin(surface, projection) {
  const plugin = plugins.get(surface)
  plugin.projection = { ...projection, sampled_at_ms: Date.now() }
  const window = windows.get(surface)
  if (!window?.isDestroyed() && window?.webContents.getURL().startsWith(roomUrl + '?')) {
    window.webContents.send('room:state', projectionFor(surface))
  }
  if (projection.connection === 'denied') window?.hide()
  if (surface === 'desktop' && fileInteractions) {
    if (projection.connection === 'denied' || projection.snapshot?.environment === 'scenes') fileInteractions.cancel()
    fileInteractions.observe(plugin.projection)
    syncLocalClock(projection)
  }
  if (managed && projection.connection !== reportedConnection) {
    reportedConnection = projection.connection
    reportLifecycle(reportedConnection)
  }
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
  if (surface === 'desktop') {
    fileInteractions?.cancel()
    windows.get('chat')?.hide()
  }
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

function placeChatBesidePet(chat) {
  const pet = windows.get('desktop')
  if (!chat || !pet?.isVisible()) return
  const bounds = pet.getBounds()
  const area = screen.getDisplayMatching(bounds).workArea
  const {width, height} = chat.getBounds()
  const right = bounds.x + bounds.width + 8
  const x = right + width <= area.x + area.width ? right : bounds.x - width - 8
  const y = bounds.y + Math.round((bounds.height - height) / 2)
  chat.setPosition(Math.max(area.x, Math.min(x, area.x + area.width - width)),
    Math.max(area.y, Math.min(y, area.y + area.height - height)))
}

function showSurface(surface) {
  if (surface === 'chat' && (!fixtureChat || locked)) return
  const existing = windows.get(surface)
  if (existing) {
    if (surface === 'chat') placeChatBesidePet(existing)
    if (surface === 'pet' || surface === 'desktop') existing.showInactive()
    else existing.show()
    return
  }
  const pet = surface === 'pet' || surface === 'desktop'
  const desktop = surface === 'desktop'
  const chat = surface === 'chat'
  const compactChat = chat && !legacy
  const width = chat ? (compactChat ? 320 : 450) : desktop ? 240 : pet ? 260 : 730
  const height = chat ? (compactChat ? 300 : 560) : desktop ? 240 : pet ? 209 : 552
  const window = new BrowserWindow({
    width,
    height,
    ...(pet || compactChat ? petOrigin(width, height) : { minWidth: 370, minHeight: 460 }),
    title: chat ? '和 Makotsu 对话' : pet ? 'Makotsu · 桌宠' : surface === 'wallpaper' ? 'Makotsu · 生活壁纸预览' : '数字生命 · 房间',
    show: chat,
    frame: !pet && !compactChat,
    transparent: pet,
    focusable: !desktop,
    backgroundColor: pet ? '#00000000' : '#f2eefb',
    skipTaskbar: pet || compactChat,
    alwaysOnTop: pet || compactChat,
    resizable: !pet && !compactChat,
    webPreferences: { preload: chat ? chatPreload : preload, sandbox: true, contextIsolation: true, nodeIntegration: false },
  })
  windows.set(surface, window)
  if (pet) window.setIgnoreMouseEvents(desktop || clickThrough)
  if (compactChat) placeChatBesidePet(window)
  if (desktop) window.on('move', () => {
    const chat = windows.get('chat')
    if (chat?.isVisible()) placeChatBesidePet(chat)
  })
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
  const hasPet = legacy || plugins.has(pet)
  const hasWallpaper = plugins.has('wallpaper')
  tray.setContextMenu(Menu.buildFromTemplate([
    ...(hasPet ? [
      { label: '显示桌宠', click: () => legacy ? showSurface(pet) : showPlugin(pet) },
      { label: '隐藏桌宠', click: () => hidePlugin(pet) },
      ...(!legacy ? [
        { label: '桌面文件…', click: () => fileInteractions?.show() },
      ] : []),
    ] : []),
    ...(legacy ? [{ label: '打开房间', click: () => showSurface('room') }] : []),
    ...(hasWallpaper ? [
      { label: '生活壁纸预览', click: () => showPlugin('wallpaper') },
      { label: '关闭生活壁纸预览', click: () => hidePlugin('wallpaper') },
    ] : []),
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
    ...(fixtureChat ? [{ label: process.env.DL_LOCAL_CONSOLE_DIR ? '和 Makotsu 聊天' : '聊天演练',
      click: () => showSurface('chat') }] : []),
    ...(hasPet ? [{
      label: '桌宠点击穿透',
      type: 'checkbox',
      checked: clickThrough,
      click: (item) => {
        clickThrough = item.checked
        windows.get(pet)?.setIgnoreMouseEvents(clickThrough || !legacy)
      },
    }] : []),
    ...(managed && plugins.has(managedSurface) ? [{ label: '管理桌面插件', click: () => {
      if (process.env.DL_LOCAL_CONSOLE_DIR) {
        writeFileSync(join(process.env.DL_LOCAL_CONSOLE_DIR, 'open'), '')
        return
      }
      const url = new URL('/console/plugins', plugins.get(managedSurface).config.endpoint)
      void shell.openExternal(url.href).catch(() => {})
    } }] : []),
    { type: 'separator' },
    ...(process.env.DL_LOCAL_CONSOLE_DIR ? [
      { label: '打开控制台', click: () => writeFileSync(join(process.env.DL_LOCAL_CONSOLE_DIR, 'open'), '') },
      { label: '退出数字生命', click: () => writeFileSync(join(process.env.DL_LOCAL_CONSOLE_DIR, 'exit'), '') },
    ] : []),
    { label: '退出桌面客户端', click: () => app.quit() },
  ]))
}

reportLifecycle('booting')
const portableProfile = managed && process.env.DL_DESKTOP_PROFILE
if (portableProfile || managedSurface === 'desktop') {
  // 便携版各组件的运行缓存随角色资料保存。其他桌面包保留原有的独立配置。
  const profile = portableProfile || join(app.getPath('userData'), 'desktop-pet')
  mkdirSync(profile, { recursive: true })
  app.setPath('userData', profile)
  app.setPath('sessionData', profile)
  if (portableProfile) {
    app.setPath('crashDumps', profile)
    app.setPath('logs', profile)
  }
}
try {
  const saved = readFileSync(outfitFile(), 'utf8').trim()
  const {mode, choices} = saved.startsWith('{') ? JSON.parse(saved) : {mode:saved}
  if (mode === 'auto' || outfitGroups.some(([, options]) => Object.hasOwn(options, mode))) desktopOutfitMode = mode
  for (const [, options] of outfitGroups) {
    const family = Object.keys(options)[0]
    const choice = choices?.[family] ?? mode
    if (Object.hasOwn(options, choice)) outfitChoices[family] = choice
  }
} catch {}

if (!app.requestSingleInstanceLock()) {
  reportLifecycle('already_running')
  app.quit()
} else {
  if (managed) {
    const stopFile = process.env.DL_DESKTOP_STOP_FILE
    const supervisor = Number(process.env.DL_DESKTOP_SUPERVISOR_PID)
    const stopDesktop = () => {
      clearInterval(supervisorTimer)
      app.quit()
    }
    // Windows 的图形进程可能把继承的标准输入当作已经关闭。用明确的关停请求
    // 或启动器退出执行正常退出，让系统壁纸完成还原。
    supervisorTimer = setInterval(() => {
      if (stopFile && existsSync(stopFile)) return stopDesktop()
      if (Number.isSafeInteger(supervisor) && supervisor > 0) {
        try { process.kill(supervisor, 0) } catch (error) {
          if (error.code === 'ESRCH') stopDesktop()
        }
      }
    }, 350)
  }
  app.on('window-all-closed', () => {})
  app.on('quit', () => { if (!launchFailed) reportLifecycle('stopped') })
  app.on('before-quit', (event) => {
    if (systemWallpaper && !quitAllowed) {
      event.preventDefault()
      if (quitPending) return
      quitPending = true
      stopReader('wallpaper')
      void (async () => {
        await wallpaperTransition
        await systemWallpaper.stop()
        if (wallpaperStatus === 'restore_pending') console.warn('Windows wallpaper restoration is pending.')
      })().catch(() => console.warn('Windows wallpaper restoration could not run.')).finally(() => {
        quitAllowed = true
        app.quit()
      })
      return
    }
    stop.abort()
    clearInterval(pointerTimer)
    clearInterval(supervisorTimer)
    for (const plugin of plugins.values()) plugin.reader?.abort()
  })
  const activate = () => legacy ? showSurface('room') : showPlugin(managedSurface || 'desktop')
  app.on('activate', activate)
  app.on('second-instance', () => { if (app.isReady()) activate() })

  void app.whenReady().then(async () => {
    if (managedSurface !== 'wallpaper') {
      try { fixtureChat = createFixtureChat(process.env, stop.signal) } catch { /* 聊天未配置时仍能展示。 */ }
    }
    if (!legacy) for (const surface of managed ? [managedSurface] : ['desktop', 'wallpaper']) {
      try {
        const config = pluginConfig(process.env, surface)
        if (config) plugins.set(surface, { config, reader: null, projection: { ...latest } })
      } catch { console.error(`Invalid ${surface} plugin configuration`) }
    }
    if (managed && !plugins.has(managedSurface)) throw new Error('missing_managed_plugin_token')
    if (plugins.has('wallpaper')) {
      const { startWallpaper } = await loadPlugin('wallpaper-plugin')
      systemWallpaper = startWallpaper(roomPath, reportWallpaper)
    }
    tray = new Tray(icon())
    tray.setToolTip(managed ? (managedSurface === 'desktop' ? '数字生命 · 桌宠' : '数字生命 · 生活壁纸') : '数字生命')
    trayMenu()
    // 异常退出的系统修改通过本机记录恢复。宿主每次启动仍需用户显式启用。
    if (systemWallpaper) changeWallpaper(false, { preserveReader: true })
    tray.on('click', activate)
    action('room:projection', (_, surface) => projectionFor(surface))
    action('room:show', () => { if (legacy) showSurface('room') })
    action('room:hide-pet', () => hidePlugin(legacy ? 'pet' : 'desktop'))
    action('room:show-pet', () => legacy ? showSurface('pet') : showPlugin('desktop'))
    action('room:chat-available', () => Boolean(fixtureChat))
    action('room:open-chat', () => showSurface('chat'))
    if (fixtureChat) {
      chatAction('chat:send', fixtureChat.send)
      chatAction('chat:receive', fixtureChat.receive)
      chatAction('chat:acknowledge', fixtureChat.acknowledge)
      action('chat:close', (_, surface, window) => { if (surface === 'chat') window.hide() }, true)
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
      if (plugins.has('desktop')) {
        const { startDesktopPet } = await loadPlugin('desktop-pet')
        const { startDesktopFileInteractions } = await loadPlugin('desktop-file-interactions')
        fileInteractions = await startDesktopFileInteractions({
          roomPath, petWindow: () => windows.get('desktop'), signal: stop.signal, offerSnack: fixtureChat?.offerSnack,
          available: () => {
            const projection = projectionFor('desktop')
            return !locked && projection.connection === 'connected' && projection.snapshot?.environment === 'desktop'
          },
        })
        pointerTimer = startDesktopPet({ action, windows, roomPath,
          isLocked: () => locked || fileInteractions.busy(), isClickThrough: () => clickThrough,
          canRoam: () => {
            const {connection, snapshot} = projectionFor('desktop')
            return connection === 'connected' && snapshot?.environment === 'desktop'
              && snapshot.runtime_status === 'running' && snapshot.sleep_phase === 'awake'
              && snapshot.activity?.status !== 'running' && !fileInteractions.panelOpen()
              && !windows.get('chat')?.isVisible()
          },
          nearby: fileInteractions.nearby,
          menuItems: () => [
            {label: '打招呼', click: () => windows.get('desktop')?.webContents.send('room:pet-greeting')},
            ...(fixtureChat ? [{label:'递点吃的', click: () => void fileInteractions.feed()}] : []),
            ...(fixtureChat ? [{label: '聊天…', click: () => showSurface('chat')}] : []),
            {label:'装束', submenu:[
              {label:'自动换装', type:'checkbox', checked:desktopOutfitMode === 'auto', click:() => setDesktopOutfit('auto')},
              ...outfitGroups.map(([label, options]) => ({
                label,
                submenu:Object.entries(options).map(([mode, name]) => ({
                  label:name, type:'checkbox', checked:mode === desktopOutfitMode, click:() => setDesktopOutfit(mode),
                })),
              })),
            ]},
            {type: 'separator'},
            {label: '看看附近的桌面物件', click: () => void fileInteractions.lookNearby()},
            {label: '吃掉桌面图标…', click: () => void fileInteractions.eatIcon()},
            {label: '桌面物件…', click: () => fileInteractions.show()},
            {type: 'separator'},
            {label: '隐藏桌宠', click: () => hidePlugin('desktop')},
          ],
        })
      }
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
      if (managedSurface === 'wallpaper' || process.env.DL_DESKTOP_WALLPAPER_PREVIEW === '1') showPlugin('wallpaper')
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
  }).catch((error) => {
    launchFailed = true
    reportLifecycle('launch_failed', String(error?.message || 'desktop_unavailable').slice(0, 400))
    console.error('The desktop window or tray could not start.')
    app.quit()
  })
}

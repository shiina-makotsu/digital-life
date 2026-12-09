import { app, BrowserWindow, dialog, Menu, nativeImage, shell, Tray } from 'electron'
import { existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, isAbsolute, join } from 'node:path'

const directory = process.env.DL_LOCAL_CONSOLE_DIR
const launcher = process.env.DL_PORTABLE_ENTRY_EXE
const handoff = process.env.DL_PORTABLE_WINDOW_HANDOFF
const supervisor = Number(process.env.DL_DESKTOP_SUPERVISOR_PID)
if (!directory || !isAbsolute(directory) || !Number.isSafeInteger(supervisor) || supervisor < 1) {
  throw Error('invalid_console_configuration')
}
const profile = join(directory, 'electron')
const brandIcon = nativeImage.createFromPath(join(process.resourcesPath, 'app', 'digital-life.ico'))
const startupUrl = new URL('./console-startup.html', import.meta.url).href
const statePath = join(directory, 'window-state.json')
const pending = join(directory, 'open-window.json')
const claimed = join(directory, 'open-window.in-use')
const locationGrant = join(profile, 'weather-location-allowed')
const isConsole = path => path === '/console' || path.startsWith('/console/')
const loopback = /^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}$/
const startupSteps = new Map([
  ['database', { text: '正在启动本地数据库…', done: 0 }],
  ['migrations', { text: '正在准备角色资料…', done: 1 }],
  ['api', { text: '正在连接本地服务…', done: 2 }],
  ['ready', { text: '正在打开生活总览…', done: 3 }],
])

function allowed(value) {
  if (!origin || typeof value !== 'string' || !URL.canParse(value)) return false
  const parsed = new URL(value)
  return parsed.origin === origin && !parsed.username && !parsed.password
    && (parsed.pathname === '/login' || isConsole(parsed.pathname))
}

app.setName('数字生命')
app.setAppUserModelId('DigitalLife.Console')
mkdirSync(profile, { recursive: true })
for (const key of ['userData', 'sessionData', 'crashDumps']) app.setPath(key, profile)
app.setPath('logs', profile)

let window
let tray
let timer
let origin
let startupShown = false
let shownPhase
let quitting = false

function signalFile(name) {
  writeFileSync(join(directory, name), '')
}

function writeState(path, record) {
  writeFileSync(path + '.tmp', JSON.stringify(record))
  renameSync(path + '.tmp', path)
}

function state() {
  const value = window?.webContents.getURL()
  const path = value === startupUrl ? '/starting' : allowed(value) ? new URL(value).pathname : ''
  const record = { pid: process.pid, visible: Boolean(window?.isVisible()), path, tray: Boolean(tray), at_ms: Date.now() }
  writeState(statePath, record)
  return record
}

function createWindow() {
  window = new BrowserWindow({
    title: '数字生命', width: 1200, height: 850, minWidth: 620, minHeight: 440, show: false,
    icon: brandIcon.isEmpty() ? undefined : brandIcon,
    backgroundColor: '#f2eefb',
    webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false },
  })
  const contents = window.webContents
  contents.setWindowOpenHandler(() => ({ action: 'deny' }))
  const restrictNavigation = event => {
    if (!allowed(event.url)) event.preventDefault()
  }
  contents.on('will-frame-navigate', restrictNavigation)
  contents.on('will-redirect', restrictNavigation)
  contents.on('will-attach-webview', event => event.preventDefault())
  const overviewLocation = (sender, permission, topLevel, url) => {
    if (sender !== contents || permission !== 'geolocation' || !topLevel || !allowed(url)) return false
    return ['/console', '/console/'].includes(new URL(url).pathname)
  }
  let locationAllowed = existsSync(locationGrant)
  let locationPrompt
  contents.session.setPermissionCheckHandler((sender, permission, requestingOrigin, details) =>
    locationAllowed === true && requestingOrigin === origin &&
    overviewLocation(sender, permission, details.isMainFrame, details.requestingUrl || sender?.getURL()))
  contents.session.setPermissionRequestHandler((sender, permission, callback, details) => {
    if (!overviewLocation(sender, permission, details.isMainFrame, details.requestingUrl)) return callback(false)
    if (locationAllowed) return callback(true)
    locationPrompt ??= dialog.showMessageBox(window, {
      type: 'question', message: '允许数字生命使用设备位置？',
      detail: '应用会使用大致位置查询当地天气。也可以在总览手动选择天气地址。',
      buttons: ['允许定位', '手动设置'], defaultId: 0, cancelId: 1,
    }).then(result => {
      locationAllowed = result.response === 0
      if (locationAllowed) writeFileSync(locationGrant, '')
      return locationAllowed
    })
      .catch(() => false).finally(() => { locationPrompt = undefined })
    void locationPrompt.then(callback)
  })
  contents.on('did-finish-load', state)
  window.on('close', event => {
    if (quitting) return
    event.preventDefault()
    window.hide()
  })
  window.on('show', state)
  window.on('hide', state)
  // 先绘制本地页，连接就绪后由同一个窗口接管。
  window.once('ready-to-show', () => {
    window.show()
    writeState(join(directory, 'window-started.json'), state())
    if (handoff && isAbsolute(handoff)) {
      try { writeFileSync(handoff, '', { flag: 'wx' }) } catch (error) {
        if (!['ENOENT', 'EEXIST'].includes(error.code)) console.error('Startup window handoff:', error.code)
      }
    }
    startupShown = true
    check()
  })
  void window.loadURL(startupUrl).catch(error => console.error('Could not show startup:', error.code))
}

function activate() {
  if (!startupShown) return
  if (window.isMinimized()) window.restore()
  window.show()
  window.focus()
  const current = window.webContents.getURL()
  if (origin && (!current || !isConsole(new URL(current).pathname))) signalFile('open')
}

function navigate(url) {
  const current = window.webContents.getURL()
  if (!current || !isConsole(new URL(current).pathname) || new URL(url).hash.endsWith('&page=storage')) {
    void window.loadURL(url).catch(error => console.error('Could not open the local console:', error.code))
  } else {
    activate()
  }
}

function readSupervisorRecord(name) {
  try {
    const record = JSON.parse(readFileSync(join(directory, name), 'utf8'))
    if (record?.pid === supervisor) return record
  } catch (error) {
    if (error.code !== 'ENOENT') console.error('Could not read the local console state:', error.code)
  }
}

function check() {
  try { process.kill(supervisor, 0) } catch (error) {
    if (error.code === 'ESRCH') return app.quit()
  }
  if (existsSync(join(directory, 'window.stop'))) return app.quit()
  if (!startupShown) return
  if (window.webContents.getURL() === startupUrl) {
    const step = startupSteps.get(readSupervisorRecord('startup.json')?.phase)
    if (step && step !== shownPhase) {
      shownPhase = step
      void window.webContents.executeJavaScript(
        `document.getElementById('startup-step').textContent = ${JSON.stringify(step.text)};
         document.getElementById('startup-progress').value = ${step.done};
         document.getElementById('startup-count').textContent = '已完成 ${step.done} / 3 步';`,
      ).catch(() => {})
    }
  }
  if (!origin) {
    const candidate = readSupervisorRecord('ready.json')?.origin
    if (typeof candidate !== 'string' || !loopback.test(candidate) || !URL.canParse(candidate)) {
      const opened = join(directory, 'open')
      if (existsSync(opened)) {
        rmSync(opened, { force: true })
        activate()
      }
      return
    }
    origin = candidate
  }
  try { renameSync(pending, claimed) } catch (error) {
    if (error.code !== 'ENOENT') console.error('Could not read the local console request:', error.code)
    return
  }
  try {
    const { url } = JSON.parse(readFileSync(claimed, 'utf8'))
    if (allowed(url)) navigate(url)
  } finally { rmSync(claimed, { force: true }) }
}

function createShortcuts() {
  const link = { target: launcher, cwd: dirname(launcher), description: '打开数字生命' }
  const programs = join(app.getPath('appData'), 'Microsoft', 'Windows', 'Start Menu', 'Programs')
  const results = [app.getPath('desktop'), programs].map(folder => {
    const file = join(folder, '数字生命.lnk')
    try {
      return existsSync(file)
        ? shell.readShortcutLink(file).target.toLowerCase() === launcher.toLowerCase()
        : shell.writeShortcutLink(file, 'create', link)
    } catch { return false }
  })
  void dialog.showMessageBox({
    type: results.every(Boolean) ? 'info' : 'warning', title: '数字生命',
    message: results.every(Boolean) ? '桌面与开始菜单快捷方式已就绪。' : '部分快捷方式无法创建，请检查对应目录中是否已有同名文件。',
  })
}

app.on('window-all-closed', () => {})
app.on('before-quit', () => {
  quitting = true
  clearInterval(timer)
  rmSync(statePath, { force: true })
})

void app.whenReady().then(() => {
  const shortcuts = process.platform === 'win32' && launcher && isAbsolute(launcher) && existsSync(launcher)
  const actions = [
    { label: '在浏览器打开控制台', click: () => signalFile('open-browser') },
    ...(shortcuts ? [{ label: '创建桌面和开始菜单快捷方式', click: createShortcuts }] : []),
    { type: 'separator' },
    { label: '退出数字生命', click: () => signalFile('exit') },
  ]
  const icon = nativeImage.createFromBitmap(Buffer.from(Array.from({ length: 256 }, (_, i) => {
    const x = i % 16 - 7.5
    const y = Math.floor(i / 16) - 7.5
    return x * x + y * y > 55 ? [0, 0, 0, 0] : [218, 107, 116, 255]
  }).flat()), { width: 16, height: 16 })
  tray = new Tray(brandIcon.isEmpty() ? icon : brandIcon)
  tray.setToolTip('数字生命 · 控制台')
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: '打开控制台', click: activate }, ...actions,
  ]))
  tray.on('click', activate)
  Menu.setApplicationMenu(Menu.buildFromTemplate([{ label: '数字生命', submenu: actions }]))
  createWindow()
  timer = setInterval(check, 300)
})

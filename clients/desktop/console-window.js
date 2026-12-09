import { app, BrowserWindow, dialog, Menu, nativeImage, protocol, shell, Tray } from 'electron'
import { existsSync, mkdirSync, readFileSync, renameSync, rmSync, rmdirSync, writeFileSync } from 'node:fs'
import { dirname, isAbsolute, join } from 'node:path'
import { bootstrapPage, bootstrapResponse, consoleScheme, initialConsole } from './console-bootstrap.js'

const bootstrap = process.env.DL_PORTABLE_BOOTSTRAP_DIR
const home = process.env.DL_PORTABLE_HOME
const launcher = process.env.DL_PORTABLE_ENTRY_EXE
let directory = bootstrap ? null : process.env.DL_LOCAL_CONSOLE_DIR
let supervisor = bootstrap ? null : Number(process.env.DL_DESKTOP_SUPERVISOR_PID)
const validPath = value => typeof value === 'string' && isAbsolute(value)
const validPid = value => Number.isSafeInteger(value) && value > 0
if (bootstrap ? !validPath(bootstrap) || !validPath(home) : !validPath(directory) || !validPid(supervisor)) {
  throw Error('invalid_console_configuration')
}
const profile = validPath(home) ? join(home, 'app', 'console-profile') : join(directory, 'electron')
const brandIcon = nativeImage.createFromPath(join(process.resourcesPath, 'app', 'digital-life.ico'))
const staticConsole = join(process.resourcesPath, 'app', 'console-ui')
const isConsole = path => path === '/console' || path.startsWith('/console/')
const loopback = /^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}$/
const startupSteps = new Map([
  ['database', '正在启动本机数据库'],
  ['migrations', '正在读取角色资料'],
  ['api', '正在连接本机服务'],
  ['ready', '正在同步角色状态'],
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
protocol.registerSchemesAsPrivileged([{scheme: consoleScheme, privileges: {standard: true, secure: true}}])
if (!app.requestSingleInstanceLock()) {
  if (bootstrap) writeFileSync(join(bootstrap, 'cancel'), '')
  app.exit(0)
}

let window
let tray
let timer
let origin
let firstWindow
let shownPhase
let connecting = false
let connectionFailed = false
let quitting = false
let sceneReported = false

function signalFile(name) {
  if (directory) writeFileSync(join(directory, name), '')
}

function exitApplication() {
  if (directory && !bootstrapFailure()) return signalFile('exit')
  if (bootstrap) writeFileSync(join(bootstrap, 'cancel'), '')
  app.quit()
}

function writeState(path, record) {
  writeFileSync(path + '.tmp', JSON.stringify(record))
  renameSync(path + '.tmp', path)
}

function state() {
  const value = window?.webContents.getURL()
  const preparing = Boolean(bootstrapPage(value))
  const path = preparing || allowed(value) ? new URL(value).pathname : ''
  const record = {pid: process.pid, visible: Boolean(window?.isVisible()), path, preparing,
    tray: Boolean(tray), at_ms: Date.now()}
  if (directory) writeState(join(directory, 'window-state.json'), record)
  return record
}

function recordSceneFrame(contents) {
  const url = contents.getURL()
  if (sceneReported || !directory || !allowed(url) || !['/console', '/console/'].includes(new URL(url).pathname)) return
  void contents.executeJavaScript(`new Promise(resolve => {
    const scene = document.getElementById('scene')
    if (!scene || scene.hasAttribute('data-live')) return resolve(Boolean(scene))
    const observer = new MutationObserver(() => {
      if (!scene.hasAttribute('data-live')) return
      observer.disconnect()
      resolve(true)
    })
    observer.observe(scene, {attributes: true, attributeFilter: ['data-live']})
  })`).then(visible => {
    if (!visible || quitting || contents.isDestroyed() || contents.getURL() !== url || sceneReported) return
    sceneReported = true
    writeState(join(directory, 'scene-started.json'), {pid: process.pid, at_ms: Date.now()})
  }).catch(() => {})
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
    if (!allowed(event.url) && !(bootstrapPage(contents.getURL()) && bootstrapPage(event.url))) {
      event.preventDefault()
    }
  }
  contents.on('will-frame-navigate', restrictNavigation)
  contents.on('will-redirect', restrictNavigation)
  contents.on('will-attach-webview', event => event.preventDefault())
  const overviewLocation = (sender, permission, topLevel, url) => {
    if (sender !== contents || permission !== 'geolocation' || !topLevel || !allowed(url)) return false
    return ['/console', '/console/'].includes(new URL(url).pathname)
  }
  const savedLocationGrant = () => directory && join(directory, 'electron', 'weather-location-allowed')
  const locationAllowed = () => {
    const file = savedLocationGrant()
    return Boolean(file && existsSync(file))
  }
  let locationPrompt
  contents.session.setPermissionCheckHandler((sender, permission, requestingOrigin, details) =>
    locationAllowed() && requestingOrigin === origin &&
    overviewLocation(sender, permission, details.isMainFrame, details.requestingUrl || sender?.getURL()))
  contents.session.setPermissionRequestHandler((sender, permission, callback, details) => {
    if (!overviewLocation(sender, permission, details.isMainFrame, details.requestingUrl)) return callback(false)
    if (locationAllowed()) return callback(true)
    locationPrompt ??= dialog.showMessageBox(window, {
      type: 'question', message: '允许数字生命使用设备位置？',
      detail: '应用会使用大致位置查询当地天气。也可以在总览手动选择天气地址。',
      buttons: ['允许定位', '手动设置'], defaultId: 0, cancelId: 1,
    }).then(result => {
      const allowed = result.response === 0
      const grant = savedLocationGrant()
      if (allowed && grant) {
        mkdirSync(dirname(grant), {recursive: true})
        writeFileSync(grant, '')
      }
      return allowed
    })
      .catch(() => false).finally(() => { locationPrompt = undefined })
    void locationPrompt.then(callback)
  })
  let painted = false
  let loaded = false
  function showFirstPage() {
    if (firstWindow || !painted || !loaded) return
    window.show()
    firstWindow = state()
    if (bootstrap) writeState(join(bootstrap, 'window-started.json'), firstWindow)
    if (directory) writeState(join(directory, 'window-started.json'), firstWindow)
    check()
  }
  contents.on('did-finish-load', () => {
    shownPhase = undefined
    state()
    updateComponentStatus()
    recordSceneFrame(contents)
    loaded = true
    showFirstPage()
  })
  window.on('close', event => {
    if (quitting) return
    event.preventDefault()
    window.hide()
  })
  window.on('show', state)
  window.on('hide', state)
  window.once('ready-to-show', () => {
    painted = true
    showFirstPage()
  })
  void window.loadURL(initialConsole).catch(error => {
    console.error('Could not show the console:', error.code)
    app.exit(1)
  })
}

function activate() {
  if (!firstWindow) return
  if (window.isMinimized()) window.restore()
  window.show()
  window.focus()
  const current = window.webContents.getURL()
  if (origin && !allowed(current)) signalFile('open')
}

async function navigate(url) {
  const current = window.webContents.getURL()
  const destination = new URL(url)
  const handoff = new URLSearchParams(destination.hash.slice(1))
  const storage = handoff.get('page') === 'storage'
  if (!storage && allowed(current) && isConsole(new URL(current).pathname)) return activate()
  const ticket = handoff.get('ticket')
  if (destination.pathname !== '/login' || !ticket) return
  const session = window.webContents.session
  const response = await session.fetch(origin + '/console/api/session/local', {
    method: 'POST', credentials: 'include', redirect: 'error', signal: AbortSignal.timeout(5000),
    headers: {'Origin': origin, 'Content-Type': 'application/json'}, body: JSON.stringify({ticket}),
  })
  await response.body?.cancel()
  if (!response.ok) throw Error('console_session_unavailable')
  const selected = window.webContents.getURL()
  const selectedRoute = bootstrapPage(selected) ? new URL(selected).pathname : '/console'
  let route = storage ? '/console/settings?tab=storage' : selectedRoute
  if (!storage && route !== '/console') {
    const pane = await session.fetch(origin + route, {credentials: 'include', signal: AbortSignal.timeout(5000)})
    await pane.body?.cancel()
    if (!pane.ok) route = '/console'
  }
  await window.loadURL(origin + route)
}

function readState(folder, name) {
  try {
    return JSON.parse(readFileSync(join(folder, name), 'utf8'))
  } catch (error) {
    if (error.code !== 'ENOENT') console.error('Could not read the local console state:', error.code)
  }
}

function readSupervisorRecord(name) {
  if (!directory) return
  const record = readState(directory, name)
  if (record?.pid === supervisor) return record
}

function bootstrapFailure() {
  return bootstrap && ['unpack.failed', 'backend.failed'].find(name => existsSync(join(bootstrap, name)))
}

function updateComponentStatus() {
  if (!bootstrapPage(window.webContents.getURL())) return
  const failed = bootstrapFailure()
  const preparing = bootstrap && !existsSync(join(bootstrap, 'core-files'))
    ? existsSync(join(bootstrap, 'database-files')) ? '正在准备数据库组件' : '正在准备本机运行组件'
    : '正在准备本机数据'
  const status = failed === 'unpack.failed' ? '组件准备失败，请检查应用目录的写入权限和可用空间'
    : failed ? '本机服务启动失败，可查看启动记录'
    : connectionFailed ? '连接本机服务失败，重新打开控制台可重试'
    : startupSteps.get(readSupervisorRecord('startup.json')?.phase) || preparing
  if (shownPhase === status) return
  shownPhase = status
  const text = JSON.stringify({'snapshot-status': status, 'boot-panel-status': status})
  void window.webContents.executeJavaScript(
    `for (const [id, text] of Object.entries(${text})) { const item = document.getElementById(id); if (item) item.textContent = text; }`,
  ).catch(() => {})
}

function check() {
  if (bootstrap && existsSync(join(bootstrap, 'stop'))) return app.quit()
  if (!directory && bootstrap) {
    const attachment = readState(bootstrap, 'supervisor.json')
    if (validPath(attachment?.directory) && validPid(attachment?.pid)) {
      directory = attachment.directory
      supervisor = attachment.pid
      if (firstWindow) writeState(join(directory, 'window-started.json'), firstWindow)
      state()
    }
  }
  updateComponentStatus()
  if (!directory || !firstWindow) return
  if (existsSync(join(directory, 'window.stop'))) return app.quit()
  try { process.kill(supervisor, 0) } catch (error) {
    if (error.code === 'ESRCH') {
      if (bootstrapFailure()) return
      return app.quit()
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
  if (connecting) return
  const pending = join(directory, 'open-window.json')
  const claimed = join(directory, 'open-window.in-use')
  try { renameSync(pending, claimed) } catch (error) {
    if (error.code !== 'ENOENT') console.error('Could not read the local console request:', error.code)
    return
  }
  try {
    const { url } = JSON.parse(readFileSync(claimed, 'utf8'))
    if (allowed(url)) {
      connecting = true
      connectionFailed = false
      void navigate(url).catch(error => {
        if (quitting) return
        console.error('Could not connect the local console:', error.message)
        connectionFailed = true
        updateComponentStatus()
      }).finally(() => { connecting = false })
    }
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
app.on('second-instance', activate)
app.on('before-quit', () => {
  quitting = true
  clearInterval(timer)
  if (directory && readState(directory, 'window-state.json')?.pid === process.pid) {
    rmSync(join(directory, 'window-state.json'), {force: true})
  }
  if (bootstrap && existsSync(join(bootstrap, 'presentation.ready')) && existsSync(join(bootstrap, 'stop'))) {
    for (const file of ['window.pid', 'window-started.json', 'supervisor.json', 'database-files', 'core-files',
      'presentation.ready', 'stop', 'cancel', 'unpack.failed', 'backend.failed']) {
      rmSync(join(bootstrap, file), {force: true})
    }
    try { rmdirSync(bootstrap) } catch {}
  }
})

void app.whenReady().then(() => {
  protocol.handle(consoleScheme, request => bootstrapResponse(staticConsole, request))
  const shortcuts = process.platform === 'win32' && launcher && isAbsolute(launcher) && existsSync(launcher)
  const actions = [
    { label: '在浏览器打开控制台', click: () => signalFile('open-browser') },
    ...(shortcuts ? [{ label: '创建桌面和开始菜单快捷方式', click: createShortcuts }] : []),
    { type: 'separator' },
    { label: '退出数字生命', click: exitApplication },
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

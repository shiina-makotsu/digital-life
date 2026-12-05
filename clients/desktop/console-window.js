import { app, BrowserWindow, dialog, Menu, nativeImage, shell, Tray } from 'electron'
import { existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, isAbsolute, join } from 'node:path'

const directory = process.env.DL_LOCAL_CONSOLE_DIR
const origin = process.env.DL_DESKTOP_URL
const launcher = process.env.DL_PORTABLE_ENTRY_EXE
const supervisor = Number(process.env.DL_DESKTOP_SUPERVISOR_PID)
if (!directory || !isAbsolute(directory) || !/^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}$/.test(origin)
  || !Number.isSafeInteger(supervisor) || supervisor < 1) throw Error('invalid_console_configuration')
const profile = join(directory, 'electron')
const brandIcon = nativeImage.createFromPath(join(process.resourcesPath, 'app', 'digital-life.ico'))
const statePath = join(directory, 'window-state.json')
const pending = join(directory, 'open-window.json')
const claimed = join(directory, 'open-window.in-use')
const isConsole = path => path === '/console' || path.startsWith('/console/')
const allowed = value => {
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
let quitting = false

function signalFile(name) {
  writeFileSync(join(directory, name), '')
}

function state() {
  const value = window?.webContents.getURL()
  const path = value && allowed(value) ? new URL(value).pathname : ''
  const record = { pid: process.pid, visible: Boolean(window?.isVisible()), path }
  writeFileSync(statePath + '.tmp', JSON.stringify(record))
  renameSync(statePath + '.tmp', statePath)
}

function show(url) {
  if (!window) {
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
    contents.session.setPermissionRequestHandler((_contents, _permission, callback) => callback(false))
    contents.session.setPermissionCheckHandler(() => false)
    contents.on('did-finish-load', state)
    window.on('close', event => {
      if (quitting) return
      event.preventDefault()
      window.hide()
    })
    window.on('show', state)
    window.on('hide', state)
    window.once('ready-to-show', () => window.show())
  }
  const current = window.webContents.getURL()
  if (!current || !isConsole(new URL(current).pathname) || new URL(url).hash.endsWith('&page=storage')) {
    void window.loadURL(url).catch(error => console.error('Could not open the local console:', error.code))
  } else {
    if (window.isMinimized()) window.restore()
    window.show()
    window.focus()
  }
}

function check() {
  try { process.kill(supervisor, 0) } catch (error) {
    if (error.code === 'ESRCH') return app.quit()
  }
  if (existsSync(join(directory, 'window.stop'))) return app.quit()
  try { renameSync(pending, claimed) } catch (error) {
    if (error.code !== 'ENOENT') console.error('Could not read the local console request:', error.code)
    return
  }
  try {
    const { url } = JSON.parse(readFileSync(claimed, 'utf8'))
    if (typeof url === 'string' && allowed(url)) show(url)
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
    { label: '打开控制台', click: () => signalFile('open') }, ...actions,
  ]))
  tray.on('click', () => signalFile('open'))
  Menu.setApplicationMenu(Menu.buildFromTemplate([{ label: '数字生命', submenu: actions }]))
  check()
  timer = setInterval(check, 300)
})

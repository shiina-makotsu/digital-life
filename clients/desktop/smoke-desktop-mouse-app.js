import assert from 'node:assert/strict'
import { app, BrowserWindow, screen } from 'electron'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { setTimeout as delay } from 'node:timers/promises'
import { mouseExecutable, openMouseBridge } from './desktop-mouse-native.js'

const temp = await mkdtemp(join(tmpdir(), 'dl-desktop-mouse-'))
app.setPath('userData', temp)
app.on('window-all-closed', () => {})
const stop = new AbortController()
const output = join('dist', 'acceptance')
const result = {native: [], permission: false}
let pilot, code = 0

async function waitFor(condition, label, timeout = 9000) {
  const end = Date.now() + timeout
  while (Date.now() < end) {
    const outcome = await condition()
    if (outcome) return outcome
    await delay(35)
  }
  throw new Error('Timed out: ' + label)
}

async function smoke() {
  const binary = (await readFile('dist/desktop-binary.txt', 'utf8')).trim()
  const resources = join(dirname(binary), process.platform === 'darwin' ? '../Resources' : 'resources')
  const staged = join(resources, 'app')
  const { startDesktopFileInteractions } = await import(
    pathToFileURL(join(staged, 'desktop-file-interactions.js')).href)
  try {
    pilot = await openMouseBridge(mouseExecutable(resources, staged))
  } catch (error) {
    if (process.platform !== 'darwin' || error.message !== 'mouse_permission_required') throw error
  }
  result.permission = Boolean(pilot)
  const work = screen.getPrimaryDisplay().workArea
  const window = new BrowserWindow({x: work.x + 36, y: work.y + 48, width: 540, height: 370,
    frame: false, show: false, webPreferences: {sandbox: true}})
  await window.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(`
    <!doctype html><meta charset="utf-8">
    <style>
      body { margin: 0; font: 17px system-ui; background: #f7f5fe; user-select: none }
      #source, #target { position: absolute; top: 74px; width: 136px; height: 116px;
        display: grid; place-content: center; border: 1px solid #bcadd5; border-radius: 14px; }
      #source { left: 34px; background: #e8ddf7; }
      #target { left: 320px; background: #e1edfa; }
      h2 { margin: 14px 34px; }
      p { margin: 245px 34px 0; }
    </style>
    <h2>本机鼠标事件验收</h2><div id="source">按钮 / 拖拽起点</div><div id="target">拖拽目标</div>
    <p id="latest">等待动作</p>
    <script>
      window.events = [];
      for (const type of ['mousedown','mouseup','dblclick','contextmenu','auxclick','wheel','mousemove']) {
        document.addEventListener(type, event => {
          if (type === 'contextmenu') event.preventDefault();
          if (event.target.id !== 'source' && event.target.id !== 'target') return;
          events.push({type, id:event.target.id, button:event.button, buttons:event.buttons,
            x:event.deltaX || 0, y:event.deltaY || 0, trusted:event.isTrusted});
          if (type !== 'mousemove') document.getElementById('latest').textContent = event.target.id + ' · ' + type;
        });
      }
    </script>`))
  window.show()
  const pet = new BrowserWindow({x: work.x + work.width - 250, y: work.y + work.height - 220,
    width: 190, height: 190, frame: false, focusable: false, show: false,
    webPreferences: {sandbox: true}})
  await pet.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(`
    <!doctype html><meta charset="utf-8"><style>body{margin:22px;background:#faf4ff;color:#472b60;font:19px system-ui}</style>
    <strong>Makotsu</strong><p>鼠标操作验收</p>`))
  pet.setIgnoreMouseEvents(true)
  pet.show()
  const interactions = await startDesktopFileInteractions({
    roomPath: join(staged, 'room', 'index.html'), petWindow: () => pet,
    available: () => true, signal: stop.signal,
  })
  const bounds = window.getContentBounds()
  const source = {x: bounds.x + 99, y: bounds.y + 127}
  const target = {x: bounds.x + 386, y: bounds.y + 127}
  const readEvents = () => window.webContents.executeJavaScript('window.events')
  const convert = p => process.platform === 'darwin' ? p : screen.dipToScreenPoint(p)
  let panel

  async function launch(kind, button = 0, direction = 'down', duration = 500) {
    await waitFor(() => !interactions.busy(), 'mouse action to finish')
    interactions.show('mouse')
    panel = await waitFor(() => BrowserWindow.getAllWindows().find(candidate =>
      candidate.isVisible() && !candidate.webContents.isLoadingMainFrame()
      && candidate.webContents.getURL().endsWith('/desktop-actions/index.html?view=mouse')), 'mouse panel')
    const evaluate = script => panel.webContents.executeJavaScript(script)
    await waitFor(() => evaluate('!document.getElementById("mouse-start").disabled'), 'mouse controls')
    await evaluate(`(() => {
      document.getElementById('mouse-kind').value = ${JSON.stringify(kind)};
      document.getElementById('mouse-kind').dispatchEvent(new Event('change'));
      document.getElementById('mouse-button').value = '${button}';
      document.getElementById('mouse-direction').value = '${direction}';
      document.getElementById('mouse-duration').value = '${duration}';
      document.getElementById('mouse-start').click();
    })()`)
  }

  async function choose(point, phase, clear = true) {
    const picker = await waitFor(() => BrowserWindow.getAllWindows().find(w =>
      w.isVisible() && !w.webContents.isLoadingMainFrame()
      && w.webContents.getURL().includes('purpose=' + phase)), 'visible point picker')
    await pilot.move(convert(point))
    if (clear) await window.webContents.executeJavaScript('window.events.length = 0')
    await delay(120)
    await pilot.down(0, 1)
    await delay(40)
    await pilot.up()
    await waitFor(() => picker.isDestroyed(), 'picker handing off to the native gesture')
  }

  if (!pilot) {
    await launch('click')
    await waitFor(() => panel.webContents.executeJavaScript(
      'document.getElementById("notice").textContent.includes("授予鼠标控制权限")'), 'macOS permission prompt')
    assert.deepEqual(await readEvents(), [])
    return
  }

  await launch('double')
  await choose(source, 'mouse-target')
  await waitFor(async () => (await readEvents()).find(event =>
    event.trusted && event.type === 'dblclick' && event.id === 'source'), 'real double click')
  result.native.push('double-click')
  await launch('click', 1)
  await choose(source, 'mouse-target')
  await waitFor(async () => (await readEvents()).find(event =>
    event.trusted && event.type === 'contextmenu' && event.id === 'source'), 'real right click')
  result.native.push('right-click')
  await launch('click', 2)
  await choose(source, 'mouse-target')
  await waitFor(async () => (await readEvents()).find(event =>
    event.trusted && event.type === 'auxclick' && event.button === 1 && event.id === 'source'), 'real middle click')
  result.native.push('middle-click')
  await launch('scroll', 0, 'down')
  await choose(source, 'mouse-target')
  await waitFor(async () => (await readEvents()).find(event =>
    event.trusted && event.type === 'wheel' && event.y > 0 && event.id === 'source'), 'real vertical wheel')
  result.native.push('vertical-scroll')
  await launch('scroll', 0, 'right')
  await choose(source, 'mouse-target')
  await waitFor(async () => (await readEvents()).find(event =>
    event.trusted && event.type === 'wheel' && event.x > 0 && event.id === 'source'), 'real horizontal wheel')
  result.native.push('horizontal-scroll')
  await launch('drag')
  await choose(source, 'mouse-start')
  await choose(target, 'mouse-drop')
  await waitFor(async () => {
    const events = await readEvents()
    return events.some(event => event.trusted && event.type === 'mousedown' && event.id === 'source')
      && events.some(event => event.trusted && event.type === 'mouseup' && event.id === 'target')
  }, 'real down, move, up from source to target')
  result.native.push('drag')
  await launch('hold', 0, 'down', 5000)
  await choose(source, 'mouse-target')
  await waitFor(async () => (await readEvents()).find(event =>
    event.trusted && event.type === 'mousedown' && event.id === 'source'), 'start hold')
  await pilot.move(convert({x: source.x + 34, y: source.y + 15}))
  // 原生拖动可以让窗口放弃 DOM mouseup。用系统键态判定，且必须早于五秒长按自然结束。
  await waitFor(async () => !(await pilot.state()).busy, 'automatic release on pointer takeover', 1800)
  await waitFor(() => !interactions.busy(), 'hold cancellation')
  await waitFor(() => panel.webContents.executeJavaScript(
    'document.getElementById("notice").textContent.includes("光标位置变化")'), 'takeover notice')
  result.native.push('hold-cancel-release')
  await waitFor(() => panel.webContents.executeJavaScript(
    'document.getElementById("receipts").textContent.includes("拖拽")'), 'recorded mouse gesture')
  if (process.platform === 'win32') {
    // 使用真实操作面板留存截图。只截取导航、动作及最近的操作记录。
    const height = await panel.webContents.executeJavaScript(
      'Math.ceil(document.getElementById("receipts").getBoundingClientRect().top + 120)')
    const image = await panel.webContents.capturePage({x: 0, y: 0, width: panel.getContentBounds().width,
      height: Math.min(height, panel.getContentBounds().height)})
    assert.equal(image.isEmpty(), false)
    await mkdir(output, {recursive: true})
    await writeFile(join(output, '16-desktop-mouse.png'), image.toPNG())
  }
}

// Electron 等模块加载结束才发 ready，因此这里不在模块顶层 await ready。
void app.whenReady().then(async () => {
  try {
    await smoke()
    console.log('Desktop mouse acceptance:', JSON.stringify(result))
    await mkdir(output, {recursive: true})
    await writeFile(join(output, 'desktop-mouse-acceptance.json'), JSON.stringify(result, null, 2) + '\n')
  } catch (error) {
    console.error(error.stack)
    code = 1
  } finally {
    stop.abort()
    await pilot?.close()
    for (const window of BrowserWindow.getAllWindows()) window.destroy()
    await rm(temp, {recursive: true, force: true}).catch(() => {})
    app.exit(code)
  }
})

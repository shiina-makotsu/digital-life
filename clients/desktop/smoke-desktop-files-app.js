import assert from 'node:assert/strict'
import { app, BrowserWindow, ipcMain, screen } from 'electron'
import { mkdtemp, mkdir, readFile, rm, stat, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { setTimeout as delay } from 'node:timers/promises'
import { startDesktopPet } from './desktop-pet.js'
import { windowsFiles } from './desktop-files-native.js'

if (process.platform === 'darwin' && process.arch === 'x64') app.disableHardwareAcceleration()

const roomPath = fileURLToPath(new URL('./room/index.html', import.meta.url))
const fixtureRoot = process.platform === 'linux' ? app.getPath('home') : tmpdir()
const local = await mkdtemp(join(fixtureRoot, 'Makotsu files smoke-'))
const testDesktop = join(local, 'desktop')
const realDesktop = app.getPath('desktop')
const profile = join(local, 'profile')
await mkdir(testDesktop)
await mkdir(profile)
if (process.platform === 'linux') {
  process.env.XDG_DATA_HOME = join(local, 'xdg-data')
  await mkdir(process.env.XDG_DATA_HOME)
}
app.setPath('desktop', testDesktop)
app.setPath('userData', profile)
app.on('window-all-closed', () => {})

async function waitFor(read, label, timeout = 11000) {
  const limit = Date.now() + timeout
  while (Date.now() < limit) {
    const value = await read()
    if (value) return value
    await delay(60)
  }
  throw new Error('Timed out: ' + label)
}

async function nativePort() {
  if (process.platform !== 'win32') return {status:'portable'}
  const binary = (await readFile('dist/desktop-binary.txt', 'utf8')).trim()
  const path = join(dirname(binary), 'resources', 'app', 'DesktopFilesBridge.exe')
  const port = windowsFiles(path, screen)
  await mkdir(realDesktop, {recursive:true})
  const isolated = await mkdtemp(join(realDesktop, 'Makotsu 方位测试-'))
  try {
    const name = join(isolated, '文件.txt')
    const destination = join(isolated, '目的地.txt')
    await writeFile(name, 'native test')
    await writeFile(destination, 'existing')
    await assert.rejects(port.moveFile(name, destination), {message:'desktop_move_conflict'})
    await rm(destination)
    await port.moveFile(name, destination)
    assert.equal(await readFile(destination, 'utf8'), 'native test')
    const initial = await port.layout.list().catch(() => null)
    if (!initial) return {status:'passed_file_move', iconLayout:'explorer_unavailable'}
    const icon = await waitFor(async () => (await port.layout.list()).items.find(item =>
      item.path.toLowerCase() === isolated.toLowerCase()), 'real Desktop fixture icon', 7000).catch(() => null)
    assert(icon, 'Expected an actual Explorer location for this run’s temporary Desktop folder')
    let repositioned = false
    if (initial.canPlace) {
      const {x, y, width, height} = screen.getDisplayNearestPoint(icon.point).workArea
      const target = {x: Math.round(x + width * .73), y: Math.round(y + height * .63)}
      if (Math.hypot(icon.point.x - target.x, icon.point.y - target.y) > 100) {
        await port.layout.place(isolated, target)
        const moved = await waitFor(async () => (await port.layout.list()).items.find(item =>
          item.path.toLowerCase() === isolated.toLowerCase() &&
          Math.hypot(item.point.x - icon.point.x, item.point.y - icon.point.y) >= 20), 'actual Explorer icon move')
        assert(moved)
        repositioned = true
      }
    }
    return {status:'passed', iconLayout:'explorer_position', position:icon.point,
      canPlace:initial.canPlace, repositioned}
  } finally { await rm(isolated, {recursive:true, force:true}) }
}

const stop = new AbortController()
void app.whenReady().then(async () => {
  await writeFile(join(testDesktop, '阅读计划.md'), 'temporary fixture')
  await writeFile(join(testDesktop, '空白纸条.txt'), 'temporary fixture')
  const target = join(testDesktop, '已分类')
  await mkdir(target)
  let window = new BrowserWindow({width:240, height:240, x:40, y:50, show:false, transparent:true, frame:false,
    webPreferences:{preload:join(dirname(roomPath),'../preload.cjs'), sandbox:true, contextIsolation:true}})
  const native = await nativePort()
  const options = process.platform === 'win32'
    ? pathToFileURL(join(dirname((await readFile('dist/desktop-binary.txt','utf8')).trim()), 'resources', 'app',
      'desktop-file-interactions.js')).href
    : new URL('./desktop-file-interactions.js', import.meta.url).href
  const {startDesktopFileInteractions} = await import(options)
  const interactions = await startDesktopFileInteractions({roomPath, petWindow:() => window,
    available:() => true, signal:stop.signal})
  const initial = {protocol_version:1, connection:'connected', outfit_mode:'coat', snapshot:{environment:'desktop',
    world_time:'2026-12-04T08:00:00Z', sleep_phase:'awake', runtime_status:'running', state_revision:1}}
  for (const [key, result] of [['room:projection', initial], ['room:chat-available', false]]) {
    ipcMain.handle(key, () => result)
  }
  const pointerTimer = startDesktopPet({
    action:(name, handler) => ipcMain.handle(name, (_, input) => handler(input, 'desktop', window)),
    windows:new Map([['desktop', window]]), roomPath, isLocked:() => interactions.busy(), isClickThrough:() => false,
    menuItems:() => [{label:'桌面物件…', click:() => interactions.show()}],
  })
  stop.signal.addEventListener('abort', () => clearInterval(pointerTimer), {once:true})
  await window.loadFile(roomPath, {query:{surface:'desktop'}})
  window.show()
  if (process.platform === 'win32') {
    const [x, y] = window.getPosition()
    const cursor = screen.getCursorScreenPoint()
    const point = {x: Math.abs(cursor.x - x - 67.25) < 16 ? 132.25 : 67.25, y:80.75}
    const errors = []
    const recordError = error => errors.push(error)
    process.on('uncaughtException', recordError)
    try {
      assert.equal(await window.webContents.executeJavaScript(
        `roomDesktop.beginPetDrag(${JSON.stringify(point)})`), true)
      await waitFor(() => {
        if (errors.length) throw errors[0]
        const [left, top] = window.getPosition()
        return left !== x || top !== y
      }, 'fractional desktop pointer moves the native window')
      await delay(150)
      assert.equal(await window.webContents.executeJavaScript('roomDesktop.endPetDrag(false)'), null)
      assert.deepEqual(errors, [])
      window.setPosition(x, y)
    } finally {
      process.off('uncaughtException', recordError)
    }
  }
  window.webContents.send('room:pet-greeting')
  await waitFor(() => window.webContents.executeJavaScript(
    'document.getElementById("desktop-bubble").textContent === "你好呀。"'), 'desktop greeting')
  interactions.observe(initial)
  interactions.show()
  const panel = await waitFor(() => BrowserWindow.getAllWindows().find(candidate =>
    candidate.webContents.getURL().includes('/desktop-actions/index.html') && !candidate.webContents.getURL().includes('?')),
  'desktop files panel')
  const script = code => panel.webContents.executeJavaScript(code)
  await waitFor(() => script('document.querySelector("#items")?.options.length === 3'), 'listed fixture files')
  await script(`
    const items = document.querySelector('#items');
    items.value = [...items.options].find(option => option.textContent.includes('阅读计划')).value;
    items.dispatchEvent(new Event('change'));
    const folders = document.querySelector('#folders');
    folders.selectedIndex = 1;
    folders.dispatchEvent(new Event('change'));
    document.querySelector('#grant-mode').value = 'allow';
    document.querySelector('#grant').click()
  `)
  await waitFor(() => script('document.querySelector("#grants")?.textContent.includes("允许自主")'), 'saved local grant')
  const output = join('dist','acceptance')
  await mkdir(output, {recursive:true})
  if (process.env.DL_FILE_SMOKE_IMAGES !== '0') {
    await delay(350)
    await writeFile(join(output,'14-desktop-files.png'), (await panel.webContents.capturePage()).toPNG())
  }
  panel.hide()
  interactions.observe({...initial, snapshot:{...initial.snapshot, activity:{id:'clean-1',kind:'clean',status:'running'}}})
  await waitFor(() => stat(join(target, '阅读计划.md')).catch(() => null), 'authorized move created destination')
  assert.equal(await readFile(join(target, '阅读计划.md'), 'utf8'), 'temporary fixture')
  await assert.rejects(stat(join(testDesktop, '阅读计划.md')), {code:'ENOENT'})
  await waitFor(() => !interactions.busy(), 'finished desktop operation')
  interactions.show()
  await waitFor(() => script('document.querySelector("#receipts")?.textContent.includes("阅读计划")'), 'operation receipt')
  await script(`(() => {
    const items = document.querySelector('#items');
    items.value = [...items.options].find(option => option.textContent.includes('空白纸条')).value;
    items.dispatchEvent(new Event('change'));
    document.querySelector('#grant-kind').value = 'trash';
    document.querySelector('#grant-kind').dispatchEvent(new Event('change'));
    document.querySelector('#grant-mode').value = 'confirm';
    document.querySelector('#grant').click()
  })()`)
  await waitFor(() => script('document.querySelector("#grants")?.textContent.includes("执行前确认")'), 'trash grant requires confirmation')
  panel.hide()
  interactions.observe({...initial, snapshot:{...initial.snapshot, activity:{id:'clean-2',kind:'clean',status:'running'}}})
  await waitFor(() => window.webContents.executeJavaScript('document.querySelector("#desktop-bubble").textContent.includes("等你确认")'),
    'pending trash proposal')
  const paper = join(testDesktop, '空白纸条.txt')
  assert.equal(await readFile(paper,'utf8'), 'temporary fixture')
  interactions.show()
  await waitFor(() => script('!document.querySelector("#proposal")?.hidden'), 'visible local confirmation')
  await window.webContents.executeJavaScript(`(() => {
    const avatar = document.querySelector('#pet-avatar');
    const observer = new MutationObserver(() => {
      if (avatar.dataset.clip === 'desktop_icon_bite') {
        avatar.dataset.smokeEating = 'seen';
        observer.disconnect();
      }
    });
    observer.observe(avatar, {attributes:true, attributeFilter:['data-clip']});
  })()`)
  await script('document.querySelector("#approve").click()')
  await waitFor(() => window.webContents.executeJavaScript('document.querySelector("#pet-avatar").dataset.smokeEating === "seen"'), 'eating sprite', 20000)
  if (process.env.DL_FILE_SMOKE_IMAGES !== '0') {
    await writeFile(join(output,'15-desktop-file-eating.png'), (await window.webContents.capturePage()).toPNG())
  }
  await waitFor(async () => !(await stat(paper).catch(() => null)), 'temporary paper in system trash')
  await waitFor(() => !interactions.busy(), 'recorded trash operation')
  const state = JSON.parse(await readFile(join(profile, 'desktop-files.json'),'utf8'))
  assert.equal(state.grants.length, 0)
  assert.deepEqual(state.receipts.map(item => [item.kind, item.source]), [['trash','autonomous'], ['move','autonomous']])
  await writeFile(join(output,'desktop-files-acceptance.json'), JSON.stringify({native, operations:state.receipts,
    commit:process.env.GITHUB_SHA || null}, null, 2) + '\n')
  stop.abort()
  window.destroy()
  console.log('Desktop file UI, local authorization, native move and system trash verified.', JSON.stringify(native))
  await rm(testDesktop, {recursive:true, force:true})
  // Windows 会一直占用此进程的 Chromium 配置数据库，测试机退出后再清理这些临时数据。
  await rm(local, {recursive:true, force:true}).catch(error => {
    if (process.platform !== 'win32' || !['EBUSY','EPERM','EACCES'].includes(error.code)) throw error
  })
  app.exit(0)
}).catch(async error => {
  stop.abort()
  await rm(local, {recursive:true, force:true}).catch(() => {})
  console.error(error.message)
  app.exit(1)
})

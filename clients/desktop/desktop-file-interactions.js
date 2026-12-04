import { app, BrowserWindow, dialog, ipcMain, screen, shell } from 'electron'
import { mkdir } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { setTimeout as delay } from 'node:timers/promises'
import { DesktopFiles, petBesideIcon } from './desktop-files.js'
import { DesktopFilePermits } from './desktop-file-permits.js'
import { portableMove, windowsFiles } from './desktop-files-native.js'

const motionNames = {open: '打开', run: '运行', trash: '吃掉', place: '拖动', move: '拖动'}
const knownFileErrors = /^desktop_[a-z_]+$/

export async function startDesktopFileInteractions({roomPath, petWindow, available, signal}) {
  const native = process.platform === 'win32'
    ? windowsFiles(fileURLToPath(new URL('./DesktopFilesBridge.exe', import.meta.url)), screen)
    : {moveFile: portableMove(process.platform)}
  const catalog = new DesktopFiles(app.getPath('desktop'), {shell, ...native})
  const local = app.getPath('userData')
  const permits = new DesktopFilePermits(join(local, 'desktop-files.json'))
  let permissionError
  try {
    await mkdir(local, {recursive: true})
    await permits.load()
  } catch (error) { permissionError = error }

  const actionPage = join(dirname(roomPath), '..', 'desktop-actions', 'index.html')
  const actionUrl = pathToFileURL(actionPage).href
  const preferences = {preload: join(dirname(actionPage), 'preload.cjs'),
    sandbox: true, contextIsolation: true, nodeIntegration: false}
  const pickerWindows = new Set()
  let pane
  let pickResolve
  let working
  let busy = false
  let pending
  let latest
  let attempted
  let lastCheck = 0

  function restrict(window) {
    window.webContents.setWindowOpenHandler(() => ({action: 'deny'}))
    window.webContents.on('will-navigate', event => event.preventDefault())
    window.webContents.on('will-attach-webview', event => event.preventDefault())
  }

  function assertReady(sign) {
    if (sign?.aborted || signal.aborted) throw new Error('desktop_cancelled')
    const pet = petWindow()
    if (!available() || !pet?.isVisible()) throw new Error('desktop_unavailable')
    return pet
  }

  function publish(clip, label, extra = {}) {
    const pet = petWindow()
    if (pet && !pet.isDestroyed()) pet.webContents.send('room:file-motion', {clip, label, ...extra})
  }

  async function toPoint(point, label, sign, carrying = false) {
    const pet = assertReady(sign)
    pet.setIgnoreMouseEvents(true)
    if (!point) return
    const start = pet.getBounds()
    const end = petBesideIcon(start, screen.getDisplayNearestPoint(point).workArea, point)
    const distance = Math.hypot(end.x - start.x, end.y - start.y)
    if (distance < 5) return
    const duration = Math.min(4500, Math.max(160, distance / 1.1))
    const steps = Math.ceil(duration / 20)
    publish('walk', label, {carrying, left: end.x < start.x})
    for (let step = 1; step <= steps; step++) {
      await delay(duration / steps, undefined, {signal: sign})
      assertReady(sign)
      const fraction = step / steps
      pet.setPosition(Math.round(start.x + (end.x - start.x) * fraction),
        Math.round(start.y + (end.y - start.y) * fraction))
    }
  }

  function finishPick(value) {
    const resolve = pickResolve
    pickResolve = undefined
    for (const window of pickerWindows) if (!window.isDestroyed()) window.destroy()
    pickerWindows.clear()
    resolve?.(value)
  }

  function pickPoint(purpose) {
    return new Promise(resolve => {
      pickResolve = resolve
      for (const display of screen.getAllDisplays()) {
        const window = new BrowserWindow({...display.workArea, frame: false, transparent: true,
          resizable: false, movable: false, fullscreenable: false, alwaysOnTop: true,
          skipTaskbar: true, show: false, webPreferences: preferences})
        restrict(window)
        pickerWindows.add(window)
        window.on('closed', () => { if (pickResolve) finishPick(null) })
        window.once('ready-to-show', () => window.show())
        void window.loadFile(actionPage, {query: {view: 'pick', purpose}}).catch(() => finishPick(null))
      }
      if (!pickerWindows.size) finishPick(null)
    })
  }

  function waitForPoint(purpose) {
    return pickPoint(purpose).then(point => {
      if (!point) throw new Error('desktop_cancelled')
      return point
    })
  }

  ipcMain.on('desktop-actions:pick', (event, point) => {
    const frame = event.senderFrame
    const picker = [...pickerWindows].find(window => window.webContents === event.sender)
    if (!pickResolve || !picker || !frame || frame.parent !== null
      || !frame.url.startsWith(actionUrl + '?view=pick&purpose=')) return
    if (point === null) { finishPick(null); return }
    if (!Number.isInteger(point?.x) || !Number.isInteger(point?.y)) return
    const bounds = picker.getBounds()
    if (point.x < bounds.x || point.x >= bounds.x + bounds.width
      || point.y < bounds.y || point.y >= bounds.y + bounds.height) return
    finishPick(point)
  })

  function show() {
    try { assertReady() } catch { return }
    if (busy) return
    if (pane?.isVisible()) { pane.focus(); return }
    if (!pane || pane.isDestroyed()) {
      pane = new BrowserWindow({width: 530, height: 790, minWidth: 390, minHeight: 450,
        title: 'Makotsu · 桌面文件', backgroundColor: '#f4effa', autoHideMenuBar: true,
        show: false, webPreferences: preferences})
      restrict(pane)
      pane.on('closed', () => { pane = undefined })
      pane.once('ready-to-show', () => pane?.show())
      void pane.loadFile(actionPage).catch(() => pane?.close())
    } else {
      pane.reload()
      pane.show()
    }
  }

  function motionDuration(clip) {
    return {wave: 850, pick_up: 860, eating: 980, adjust_coat: 700}[clip]
  }

  async function gesture(clip, text, sign, carrying = false) {
    assertReady(sign)
    publish(clip, text, {carrying, clicking:clip === 'wave'})
    await delay(motionDuration(clip), undefined, {signal: sign})
  }

  async function perform(request, sign, automatic = false) {
    assertReady(sign)
    if (!Object.hasOwn(motionNames, request.kind)) throw new Error('desktop_action_unsupported')
    const item = await catalog.item(request.id)
    const target = request.kind === 'move' ? await catalog.item(request.targetId) : null
    if (target && (target.view.kind !== 'directory' || target.path === item.path)) {
      throw new Error('desktop_move_unsupported')
    }
    if (!automatic && (request.kind === 'trash' || request.kind === 'run'
      || (request.kind === 'open' && item.view.kind === 'program'))) {
      const verb = request.kind === 'trash' ? '送入回收站' : request.kind === 'open' ? '打开程序或快捷方式' : '运行程序'
      const choice = await dialog.showMessageBox(pane, {
        type:'question', message:`让 Makotsu ${verb}？`,
        detail: item.view.name, buttons:['取消', '继续'], defaultId:0, cancelId:0,
      })
      if (choice.response !== 1) throw new Error('desktop_cancelled')
    }
    assertReady(sign)
    pane?.hide()
    const name = item.view.name
    const label = motionNames[request.kind] + ' · ' + name
    const source = await catalog.position(item) ?? (automatic ? null : await waitForPoint('source'))
    const destination = request.kind === 'place' ? await waitForPoint('destination')
      : target ? await catalog.position(target) ?? (automatic ? null : await waitForPoint('destination')) : null
    await toPoint(source, '走向 · ' + name, sign)
    if (request.kind === 'trash') {
      await gesture('pick_up', '捡起 · ' + name, sign, true)
      await gesture('eating', label, sign, true)
    } else if (request.kind === 'place' || request.kind === 'move') {
      await gesture('pick_up', '拿起 · ' + name, sign, true)
      await toPoint(destination, label, sign, true)
      await gesture('adjust_coat', '放下 · ' + name, sign, true)
    } else {
      await gesture('wave', label, sign)
    }
    assertReady(sign)
    if (automatic) {
      if (!isAwake()) throw new Error('desktop_cancelled')
      await permits.consume(request.grantId)
      assertReady(sign)
    }
    const receipt = await catalog.execute({...request, point: destination})
    const result = {...receipt, source: automatic ? 'autonomous' : 'manual'}
    if (!permissionError) {
      try { await permits.record(result) } catch { publish(null, '操作已完成，记录未能保存'); return }
    }
    publish(null, request.kind === 'trash' ? '已进回收站 · ' + name
      : request.kind === 'open' || request.kind === 'run' ? '已交给系统 · ' + name : '已放好 · ' + name)
  }

  async function data() {
    const list = await catalog.list()
    return {...list, ...permits.view(), proposal: pending ? {kind: pending.kind, name: pending.source.name} : null}
  }

  function validPanel(event) {
    const frame = event.senderFrame
    return pane && !pane.isDestroyed() && event.sender === pane.webContents
      && frame && frame.parent === null && frame.url === actionUrl
  }

  async function exclusive(callback) {
    if (busy) throw new Error('desktop_busy')
    busy = true
    const operation = new AbortController()
    working = operation
    try { return await callback(operation.signal) }
    finally { busy = false; working = undefined }
  }

  function fileError(error) {
    return error.name === 'AbortError' ? 'desktop_cancelled'
      : knownFileErrors.test(error.message) ? error.message : 'desktop_native_unavailable'
  }

  ipcMain.handle('desktop-actions:load', async event => {
    if (!validPanel(event)) return {error:'desktop_unavailable'}
    try { return {data: await exclusive(data)} }
    catch (error) { return {error:fileError(error)} }
  })

  ipcMain.handle('desktop-actions:submit', async (event, input) => {
    if (!validPanel(event)) return {error:'desktop_unavailable'}
    let motion = false
    try {
      return await exclusive(async sign => {
        assertReady(sign)
        switch (input?.op) {
          case 'grant':
            if (permissionError) throw permissionError
            await permits.authorize(catalog, input)
            break
          case 'revoke':
          case 'skip':
            await permits.consume(input.op === 'skip' ? pending?.grantId : input.grantId)
            if (input.op === 'skip' || input.grantId === pending?.grantId) pending = undefined
            break
          case 'approve': {
            if (!pending) throw new Error('desktop_permission_revoked')
            const chosen = await permits.refreshProposal(catalog, pending)
            pending = undefined
            motion = true
            await perform(chosen, sign, true)
            break
          }
          case 'perform':
            motion = true
            await perform({kind:input.kind, id:input.id, targetId:input.targetId}, sign)
            break
          default: throw new Error('desktop_action_unsupported')
        }
        return {data:await data()}
      })
    } catch (error) {
      if (motion) {
        publish(null, fileError(error) === 'desktop_cancelled' ? '' : '操作未完成')
        if (available() && !pane?.isDestroyed()) pane?.show()
      }
      return {error:fileError(error)}
    }
  })

  function isAwake() {
    return latest?.connection === 'connected' && latest.snapshot?.environment === 'desktop'
      && latest.snapshot?.runtime_status === 'running' && latest.snapshot.sleep_phase === 'awake'
  }

  function observe(value) {
    latest = value
    if (!permits.canPropose || busy || pending || pane?.isVisible() || !isAwake() || !available()
      || !petWindow()?.isVisible()) return
    const activity = latest.snapshot.activity
    if (activity?.status !== 'running' || !activity.id || activity.id === attempted || Date.now() - lastCheck < 5000) return
    lastCheck = Date.now()
    void exclusive(async sign => {
      const proposal = await permits.propose(catalog, activity.kind)
      if (!proposal || sign.aborted || !isAwake()) return
      attempted = activity.id
      if (proposal.mode === 'confirm') {
        pending = proposal
        publish(null, '有一项文件操作等你确认')
      } else {
        await perform(proposal, sign, true)
      }
    }).catch(() => publish(null, '自主文件操作未完成'))
  }

  function cancel() {
    working?.abort()
    finishPick(null)
    if (pane && !pane.isDestroyed()) pane.hide()
    pending = undefined
    publish(null, '')
  }

  const monitor = setInterval(() => observe(latest), 5000)
  signal.addEventListener('abort', () => {
    cancel()
    clearInterval(monitor)
    if (pane && !pane.isDestroyed()) pane.destroy()
  }, {once: true})
  return {show, observe, cancel, busy: () => busy}
}

import { app, BrowserWindow, dialog, globalShortcut, ipcMain, screen, shell } from 'electron'
import { mkdir } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { setTimeout as delay } from 'node:timers/promises'
import { DesktopFiles, petBesideIcon } from './desktop-files.js'
import { DesktopFilePermits } from './desktop-file-permits.js'
import { portableMove, windowsFiles } from './desktop-files-native.js'
import { containsPoint, localMouseProgram, mouseProgram, mouseRequest, nearPoint, runMouseGesture } from './desktop-mouse.js'
import { mouseExecutable, mousePlatform, openMouseBridge } from './desktop-mouse-native.js'

const motionNames = {open: '打开', run: '运行', trash: '吃掉', place: '拖动', move: '拖动'}
const knownFileErrors = /^(desktop|mouse)_[a-z_]+$/

export async function startDesktopFileInteractions({roomPath, petWindow, available, signal, offerSnack}) {
  const native = process.platform === 'win32'
    ? windowsFiles(fileURLToPath(new URL('./DesktopFilesBridge.exe', import.meta.url)), screen)
    : {moveFile: portableMove(process.platform)}
  const mouseUnavailable = mousePlatform()
  const helper = mouseExecutable(join(dirname(roomPath), '..', '..'), dirname(fileURLToPath(import.meta.url)))
  const desktopRoot = app.getPath('desktop')
  const catalog = new DesktopFiles(desktopRoot, {shell, ...native})
  const observer = native.layout ? new DesktopFiles(desktopRoot, {shell, ...native}) : null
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
  const mousePlans = new Map()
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

  async function toPoint(point, label, sign, carrying = false, check = () => {}) {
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
      check()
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
        const mousePoint = purpose.startsWith('mouse-')
        const bounds = mousePoint ? display.bounds : display.workArea
        const window = new BrowserWindow({...bounds, frame: false, transparent: true,
          resizable: false, movable: false, fullscreenable: false, alwaysOnTop: true,
          // macOS 下切换窗口时，第一下点击也要用于取点。
          skipTaskbar: true, show: false, acceptFirstMouse: mousePoint, webPreferences: preferences})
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
    if (!containsPoint(picker.getBounds(), point)) return
    finishPick(point)
  })

  function show(view = 'files') {
    const query = view === 'mouse' ? {view: 'mouse'} : {}
    const url = view === 'mouse' ? actionUrl + '?view=mouse' : actionUrl
    try { assertReady() } catch { return }
    if (busy) return
    if (pane?.isVisible()) {
      if (pane.webContents.getURL() !== url) void pane.loadFile(actionPage, {query}).catch(() => pane?.close())
      pane.focus()
      return
    }
    if (!pane || pane.isDestroyed()) {
      pane = new BrowserWindow({width: 530, height: 790, minWidth: 390, minHeight: 450,
        title: 'Makotsu · 桌面操作', backgroundColor: '#f4effa', autoHideMenuBar: true,
        show: false, webPreferences: preferences})
      restrict(pane)
      pane.on('closed', () => { pane = undefined })
      pane.once('ready-to-show', () => pane?.show())
      void pane.loadFile(actionPage, {query}).catch(() => pane?.close())
    } else {
      void pane.loadFile(actionPage, {query}).catch(() => pane?.close())
      pane.show()
    }
  }

  function motionDuration(clip) {
    return {wave: 850, pick_up: 860, adjust_coat: 700,
      desktop_icon_take: 520, desktop_icon_bite: 270, desktop_icon_done: 410}[clip]
  }

  async function gesture(clip, text, sign, carrying = false) {
    assertReady(sign)
    publish(clip, text, {carrying, clicking:clip === 'wave'})
    await delay(motionDuration(clip), undefined, {signal: sign})
  }

  async function lookNearby() {
    if (!available() || pane?.isVisible() || busy) return
    const seen = await exclusive(async sign => {
      const pet = assertReady(sign)
      const bounds = pet.getBounds()
      await catalog.list()
      const match = catalog.nearest({x:bounds.x+bounds.width/2, y:bounds.y+bounds.height*.82})
      if (!match) return false
      const item = await catalog.item(match.id)
      const position = await catalog.position(item)
      if (!position) return false
      await toPoint(position, `走向「${match.name}」`, sign)
      assertReady(sign)
      publish('look_around', `我看到「${match.name}」。`)
      await delay(1100, undefined, {signal:sign})
      publish(null, `我看到「${match.name}」。`)
      return true
    }).catch(() => false)
    if (!seen && available()) show()
  }

  async function nearby(bounds) {
    if (!observer || busy || pane?.isVisible() || !available()) return null
    await observer.list()
    const match = observer.nearest({x:bounds.x + bounds.width / 2, y:bounds.y + bounds.height * .82},
      {min: 110, max: 370})
    if (!match) return null
    const point = await observer.position(await observer.item(match.id))
    if (!point || !inDesktop(point)) return null
    return {name:match.name, position:petBesideIcon(bounds, screen.getDisplayNearestPoint(point).workArea, point)}
  }

  async function eatIcon() {
    if (!available() || busy) return
    if (sleeping()) { publish(null, '等我醒了再给我吧……'); return }
    try {
      const shown = await exclusive(async sign => {
        const {usesDesktopIcons} = await catalog.list()
        if (!usesDesktopIcons) return false
        const point = await waitForPoint('eat-icon')
        assertReady(sign)
        const match = catalog.nearest(point, {max: 46})
        if (!match) throw new Error('desktop_icon_unavailable')
        const current = await catalog.position(await catalog.item(match.id))
        if (!current || !nearPoint(current, point, 46)) throw new Error('desktop_icon_unavailable')
        await perform({kind:'trash', id:match.id}, sign)
        return true
      })
      if (!shown) show()
    } catch (error) {
      if (fileError(error) !== 'desktop_cancelled') publish(null, '图标操作未完成，请在桌面物件里重新选择。')
    }
  }

  async function feed() {
    if (!offerSnack || busy || !available()) return
    if (!isAwake()) { publish(null, '唔……'); return }
    if (latest.snapshot.activity?.status === 'running') {
      publish(null, '等我做完手头的事。')
      return
    }
    try {
      await exclusive(async sign => {
        for (const clip of ['desktop_icon_take', 'desktop_icon_bite']) {
          assertReady(sign)
          publish(clip, '', {carrying:true, snack:true, origin:{x:32, y:49}})
          await delay(motionDuration(clip), undefined, {signal:sign})
        }
        assertReady(sign)
        const result = await offerSnack(sign)
        if (sign.aborted) return
        publish('desktop_icon_done', result.accepted ? '谢谢。' : '我吃饱了。')
        await delay(motionDuration('desktop_icon_done'), undefined, {signal:sign})
        publish(null, result.accepted ? '谢谢。' : '我吃饱了。')
      })
    } catch (error) {
      if (error.name !== 'AbortError') publish(null, '这次没能收下。')
    }
  }

  async function perform(request, sign, automatic = false) {
    const pet = assertReady(sign)
    if (!Object.hasOwn(motionNames, request.kind)) throw new Error('desktop_action_unsupported')
    if (request.kind === 'trash' && sleeping()) throw new Error('desktop_sleeping')
    const item = await catalog.item(request.id)
    const target = request.kind === 'move' ? await catalog.item(request.targetId) : null
    if (target && (target.view.kind !== 'directory' || target.path === item.path)) {
      throw new Error('desktop_move_unsupported')
    }
    if (!automatic && (request.kind === 'trash' || request.kind === 'run'
      || (request.kind === 'open' && item.view.kind === 'program'))) {
      const verb = request.kind === 'trash' ? '送入回收站' : request.kind === 'open' ? '打开程序或快捷方式' : '运行程序'
      const choice = await dialog.showMessageBox(pane?.isVisible() ? pane : pet, {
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
      const bounds = pet.getBounds()
      const graphic = await app.getFileIcon(item.path, {size:'normal'}).catch(() => null)
      const icon = graphic?.isEmpty() === false ? graphic.toDataURL() : undefined
      const left = source?.x > bounds.x + bounds.width / 2
      const origin = source ? {
        x: Math.max(5, Math.min(95, (source.x - bounds.x) / bounds.width * 100)),
        y: Math.max(10, Math.min(90, (source.y - bounds.y) / bounds.height * 100)),
      } : undefined
      const displayIcon = {carrying:true, icon, origin, left}
      assertReady(sign)
      publish('desktop_icon_take', '', displayIcon)
      await delay(motionDuration('desktop_icon_take'), undefined, {signal:sign})
      assertReady(sign)
      publish('desktop_icon_bite', '', displayIcon)
      await delay(motionDuration('desktop_icon_bite'), undefined, {signal:sign})
    } else if (request.kind === 'place' || request.kind === 'move') {
      await gesture('pick_up', '拿起 · ' + name, sign, true)
      await toPoint(destination, label, sign, true)
      await gesture('adjust_coat', '放下 · ' + name, sign, true)
    } else {
      await gesture('wave', label, sign)
    }
    assertReady(sign)
    if (request.kind === 'trash' && sleeping()) throw new Error('desktop_sleeping')
    if (automatic) {
      if (!isAwake()) throw new Error('desktop_cancelled')
      await permits.consume(request.grantId)
      assertReady(sign)
    }
    const receipt = await catalog.execute({...request, point: destination})
    const result = {...receipt, source: automatic ? 'autonomous' : 'manual'}
    if (request.kind === 'trash') publish('desktop_icon_done', '')
    if (!permissionError) {
      try { await permits.record(result) } catch { publish(null, '操作已完成，记录未能保存'); return }
    }
    if (request.kind === 'trash') await delay(motionDuration('desktop_icon_done'), undefined, {signal:sign}).catch(() => {})
    publish(null, request.kind === 'trash' ? '已进回收站 · ' + name
      : request.kind === 'open' || request.kind === 'run' ? '已交给系统 · ' + name : '已放好 · ' + name)
  }

  async function selectMousePoint(purpose, aim) {
    const prompt = purpose === 'mouse-drop' ? '选择拖放终点' : purpose === 'mouse-start' ? '选择拖拽起点' : '选择鼠标目标'
    const timer = setTimeout(() => finishPick(null), 30000)
    let hasKey = false
    try {
      if (aim === 'screen') return await waitForPoint(purpose)
      publish(null, prompt + ' · F8 取点 · Esc 取消', {persistent: true})
      const selected = await new Promise((resolve, reject) => {
        pickResolve = resolve
        hasKey = globalShortcut.register('F8', () => finishPick(screen.getCursorScreenPoint()))
        if (!hasKey) reject(new Error('mouse_shortcut_unavailable'))
      })
      if (!selected) throw new Error('desktop_cancelled')
      return selected
    } finally {
      clearTimeout(timer)
      if (hasKey) globalShortcut.unregister('F8')
      finishPick(null)
    }
  }

  function inDesktop(point) {
    return screen.getAllDisplays().some(display => containsPoint(display.bounds, point))
  }

  async function withMouse(sign, run) {
    if (mouseUnavailable) throw new Error(mouseUnavailable)
    if (!globalShortcut.register('Escape', () => { working?.abort(); finishPick(null) })) {
      throw new Error('mouse_shortcut_unavailable')
    }
    let mouse
    const cancelOnDisplayChange = () => { working?.abort(); finishPick(null) }
    try {
      mouse = await openMouseBridge(helper)
      assertReady(sign)
      for (const event of ['display-removed', 'display-metrics-changed']) screen.on(event, cancelOnDisplayChange)
      return await run(mouse)
    } finally {
      for (const event of ['display-removed', 'display-metrics-changed']) screen.removeListener(event, cancelOnDisplayChange)
      globalShortcut.unregister('Escape')
      await mouse?.close()
    }
  }

  async function driveMouse(steps, mouse, sign, expected, label) {
    const convert = point => process.platform === 'darwin' ? point : screen.dipToScreenPoint(point)
    for (const request of steps) {
      const {source, target, via = []} = request
      const guard = () => {
        assertReady(sign)
        if (!nearPoint(expected, screen.getCursorScreenPoint())) throw new Error('mouse_cursor_moved')
      }
      guard()
      if (request.kind !== 'wait') {
        if (![source, ...(target ? [target, ...via] : [])].every(inDesktop)) throw new Error('mouse_invalid')
        await toPoint(source, request.label + ' · Esc 停止', sign, false, guard)
      }
      guard()
      if ((await mouse.state()).busy) throw new Error('mouse_button_busy')
      const travelling = request.kind === 'drag'
      publish(travelling ? 'walk' : request.kind === 'wait' ? null : 'wave',
        (request.label || '等待') + ' · Esc 停止', {persistent:true,
          left:travelling && target.x < source.x, clicking:!['move','drag','wait'].includes(request.kind)})
      await runMouseGesture(request, source, target, {
        guard, signal: sign, down: mouse.down, up: mouse.up, scroll: mouse.scroll,
        move: async point => {
          guard()
          // 显示器之间有空隙时，保持拖拽并跳到下一块可见区域。
          if (!inDesktop(point)) return
          const physical = convert(point)
          await mouse.move(physical)
          expected = point
          for (let retry = 0; retry < 4; retry++) {
            if (nearPoint(physical, await mouse.state(), 3)) return
            await delay(12, undefined, {signal: sign})
          }
          throw new Error('mouse_cursor_moved')
        },
        slide: point => {
          if (!inDesktop(point)) return
          const pet = assertReady(sign)
          const position = petBesideIcon(pet.getBounds(), screen.getDisplayNearestPoint(point).workArea, point)
          pet.setPosition(position.x, position.y)
        },
      })
    }
    if (!permissionError) {
      await permits.record({kind:'mouse', name:label, source:'manual', at:new Date().toISOString()}).catch(() => {})
    }
    publish(null, '已发送鼠标操作')
  }

  async function useMouse(input, sign) {
    const request = mouseRequest(input)
    await withMouse(sign, async mouse => {
      pane.hide()
      const source = await selectMousePoint(request.kind === 'drag' ? 'mouse-start' : 'mouse-target', request.aim)
      assertReady(sign)
      const target = request.kind === 'drag' ? await selectMousePoint('mouse-drop', request.aim) : null
      assertReady(sign)
      if (target && nearPoint(source, target, 4)) throw new Error('mouse_same_point')
      // 取点层销毁后，给系统把输入焦点交还给下方窗口的时间。
      if (request.aim === 'screen') await delay(140, undefined, {signal:sign})
      await driveMouse([{...request, source, target}], mouse, sign, target || source, request.label)
    })
  }

  function stageMouseProgram(id, script) {
    if (mouseUnavailable || typeof id !== 'string' || !/^[a-z0-9-]{1,128}$/i.test(id)) return false
    try {
      if (mousePlans.has(id)) return Boolean(mousePlans.get(id))
      mousePlans.set(id, mouseProgram(script))
    } catch { return false }
    if (mousePlans.size > 24) mousePlans.delete(mousePlans.keys().next().value)
    return true
  }

  async function reviewMouseProgram(id, chat) {
    const steps = mousePlans.get(id)
    if (!steps) return {error:'mouse_invalid'}
    const point = ({x, y}) => `(${x}, ${y})`
    const detail = steps.map(step => {
      if (step.kind === 'wait') return `等 ${step.duration} 毫秒`
      const suffix = step.kind === 'scroll' ? ` · 纵向 ${step.y} 格，横向 ${step.x} 格`
        : step.kind === 'hold' ? ` · ${step.duration} 毫秒` : ''
      const route = [step.source, ...(step.via ?? []), ...(step.target ? [step.target] : [])].map(point)
      return step.label + ' ' + route.join(' → ') + suffix
    }).join('\n')
    try {
      return await exclusive(async sign => {
        assertReady(sign)
        const {response} = await dialog.showMessageBox(chat, {
          type:'question', message:'执行这些鼠标步骤？', detail: detail + '\n\n按 Esc 停止。',
          buttons:['取消','执行'], defaultId:0, cancelId:0,
        })
        if (response !== 1) return {cancelled:true}
        assertReady(sign)
        const points = steps.flatMap(step => [step.source, step.target, ...(step.via ?? [])].filter(Boolean))
        if (!points.every(inDesktop)) throw new Error('mouse_invalid')
        await withMouse(sign, async mouse => {
          mousePlans.set(id, null)
          const expected = screen.getCursorScreenPoint()
          chat.hide()
          pane?.hide()
          await delay(140, undefined, {signal:sign})
          await driveMouse(steps, mouse, sign, expected, `鼠标编排 · ${steps.length} 步`)
        })
        return {done:true}
      })
    } catch (error) {
      publish(null, '鼠标操作已停止')
      return {error:fileError(error), ran:!mousePlans.get(id)}
    }
  }

  async function data() {
    const list = await catalog.list()
    return {...list, ...permits.view(), proposal: pending ? {kind: pending.kind, name: pending.source.name} : null}
  }

  function validPanel(event) {
    const frame = event.senderFrame
    return pane && !pane.isDestroyed() && event.sender === pane.webContents
      && frame && frame.parent === null && [actionUrl, actionUrl + '?view=mouse'].includes(frame.url)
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
    if (input?.op === 'mouse-status') return {receipts: permits.view().receipts,
      mouse: {error: mouseUnavailable, permission: process.platform === 'darwin'}}
    try {
      return await exclusive(async sign => {
        assertReady(sign)
        switch (input?.op) {
          case 'mouse-permission': {
            if (process.platform !== 'darwin') throw new Error('mouse_unsupported')
            const bridge = await openMouseBridge(helper, 'request')
            await bridge.close()
            return {}
          }
          case 'mouse':
            motion = true
            await useMouse(input, sign)
            return {receipts: permits.view().receipts}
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
        publish(null, fileError(error) === 'desktop_cancelled' ? '' : input?.op === 'mouse' ? '鼠标操作已停止' : '操作未完成')
        if (available() && !pane?.isDestroyed()) pane?.show()
      }
      return {error:fileError(error)}
    }
  })

  function isAwake() {
    return latest?.connection === 'connected' && latest.snapshot?.environment === 'desktop'
      && latest.snapshot?.runtime_status === 'running' && latest.snapshot.sleep_phase === 'awake'
  }

  function sleeping() {
    return ['sleeping', 'forced_sleep'].includes(latest?.snapshot?.sleep_phase)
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
  return {show, lookNearby, eatIcon, feed, nearby, observe, cancel, stageMouseProgram, reviewMouseProgram,
    localMouseProgram, mouseProgramsAvailable: !mouseUnavailable, busy: () => busy, panelOpen: () => pane?.isVisible()}
}

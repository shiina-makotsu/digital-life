const activities = window.lifeActivities

const bridge = window.roomDesktop
const element = (id) => document.getElementById(id)
const root = document.documentElement
const query = new URLSearchParams(location.search)
const surface = query.get('surface')
const staticFrame = surface === 'wallpaper-frame'
const consoleFrame = query.get('embed') === 'console' && location.origin !== 'null' && window.parent !== window
root.dataset.surface = staticFrame || consoleFrame ? 'wallpaper' : ['pet', 'desktop', 'wallpaper'].includes(surface) ? surface : 'room'
if (consoleFrame) root.dataset.embed = 'console'
const pet = startPetPlayer(element('pet-avatar'), surface === 'desktop' && bridge?.readSprite ? bridge.readSprite : undefined)
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)')
const preview = element('preview-motion')
const replay = element('replay-motion')
const previewLabel = element('preview-label')
if (root.dataset.surface === 'pet') element('room-title').textContent = firstEditionPet

const labels = {
  unconfigured: '等待配置', connecting: '正在连接', connected: '已连接',
  disconnected: '连接中断', denied: '访问不可用',
}
const runtimeLabels = {
  running: '运行中', offline: '运行器离线', stopping: '准备停止',
  starting: '正在启动', recovering: '正在恢复', unknown: '状态待核对',
}
const past = { paused: '暂停', completed: '完成', failed: '失败', cancelled: '取消' }
const counterActivities = new Set(['boil_water', 'prepare_noodles', 'brew_tea', 'cook', 'grind_coffee', 'brew_coffee', 'drink_coffee'])
const working = new Set(['draft', 'read', 'craft', 'use_computer', 'game', 'maintain_server', 'assemble_model'])
let projection
let sampledAt = performance.now()
let quietSince = sampledAt
let nextStrollAt = 0
let motionTimer
let desktopFileClip
let displayedActivity = '等待角色状态'

function worldTime(snapshot) {
  const time = new Date(snapshot.world_time)
  const settings = { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }
  try {
    return new Intl.DateTimeFormat('zh-CN', { ...settings, timeZone: snapshot.world_timezone }).format(time)
  } catch {
    return new Intl.DateTimeFormat('zh-CN', { ...settings, timeZone: 'UTC' }).format(time)
  }
}

function updateMotion(restart = false) {
  clearTimeout(motionTimer)
  const snapshot = projection?.snapshot
  const preferredClip = root.dataset.surface === 'room' && everydayMotions.has(preview.value) ? preview.value : null
  const keepStill = staticFrame || document.hidden || reducedMotion.matches
  const connected = projection?.connection === 'connected' && snapshot?.runtime_status === 'running'
  const paused = keepStill || (!desktopFileClip && !preferredClip && !connected)
  let sceneClip = sceneMotionClip()
  let clip = sceneClip || desktopFileClip || preferredClip || petClipFor(snapshot)
  previewLabel.hidden = !preferredClip
  if (preferredClip) {
    const label = `预览 · ${everydayMotions.get(preferredClip)}`
    if (previewLabel.textContent !== label) previewLabel.textContent = label
  }
  if (!sceneClip && !desktopFileClip && !preferredClip && !paused && canUseEverydayMotion(snapshot)) {
    const now = performance.now()
    const startDelay = 2400 - (now - quietSince)
    if (now - quietSince > 19_000 && now >= nextStrollAt && strollBedroom(() => updateMotion(true), pet.setFrame)) {
      nextStrollAt = now + 70_000
      clip = sceneClip = 'walk'
    } else if (startDelay > 0) {
      motionTimer = setTimeout(updateMotion, startDelay)
    } else {
      const time = Date.parse(snapshot.world_time) + (now - sampledAt)
      const motion = everydayMotionAt(time)
      clip = motion.clip
      motionTimer = setTimeout(updateMotion, Math.ceil(motion.until))
    }
  }
  const sampledWorldTime = Date.parse(snapshot?.world_time)
  const currentWorldTime = () => sampledWorldTime + (paused ? 0 : Math.max(0, performance.now() - sampledAt))
  const noodles = !sceneClip && !desktopFileClip && !preferredClip
    ? noodlePhase(snapshot, currentWorldTime()) : null
  const bedroom = Boolean(snapshot?.scene?.bedroom)
  const layered = root.dataset.bedroom === 'true'
  const roomSeat = layered && ['sit_down','chair_rest','rise_from_chair'].includes(clip)
  if (!sceneClip) setRoomSeat(roomSeat, () => updateMotion(true), pet.setFrame)
  if (roomSeat) clip = 'idle'
  const wash = !layered && !sceneClip && clip === 'wash_brush' ? washMotionAt(currentWorldTime() - snapshot.activity.started_at) : null
  if (wash) {
    clip = wash.clip
    if (!paused && Number.isFinite(wash.wait)) motionTimer = setTimeout(updateMotion, Math.ceil(wash.wait))
  }
  root.dataset.washPhase = wash?.clip || ''
  const sleepPose = clip === 'bed_sleep' && snapshot?.sleep_phase !== 'awake'
    ? sleepMotionAt(currentWorldTime() - snapshot.sleep_since, paused || snapshot.sleep_phase !== 'sleeping') : null
  if (sleepPose?.until) motionTimer = setTimeout(updateMotion, Math.ceil(sleepPose.until))
  drawBedCover(sleepPose)
  root.dataset.sleepMotion = sleepPose?.name || ''
  root.dataset.nightAway = String(bedroom && snapshot.activity?.kind === 'bathroom'
    && snapshot.activity.status === 'running' && !sceneClip)
  if (noodles && !layered) {
    clip = noodles.key === 'eat' ? petClipFor(snapshot)
      : bedroom && noodles.key !== 'discard' ? 'bed_desk_writing' : noodles.clip
    const now = currentWorldTime()
    if (!paused && noodles.until > now) {
      const moving = now < noodles.since + 1600 && noodles.key !== 'cover'
      motionTimer = setTimeout(updateMotion, Math.ceil(Math.min(noodles.until - now, moving ? 1000 / 24 : Infinity)))
    }
  }
  root.dataset.noodlePhase = noodles?.key || ''
  root.dataset.noodleProduct = noodles?.product.id || ''
  root.dataset.noodlePackage = noodles?.product.package || ''
  if (noodles) {
    const [base, accent] = noodlePackageStyle(noodles.product)
    root.style.setProperty('--noodle-pack-base', base)
    root.style.setProperty('--noodle-pack-accent', accent)
  }
  const productLabel = element('noodle-product')
  productLabel.hidden = !noodles
  if (noodles && productLabel.textContent !== noodles.product.name) productLabel.textContent = noodles.product.name
  const activityLabel = element('activity')
  root.dataset.baseActivity = noodles?.label || displayedActivity
  const label = sceneCaption() || wash?.label || noodles?.label || displayedActivity
  if (activityLabel.textContent !== label) activityLabel.textContent = label
  pet.setRoomLayout(root.dataset.bedroom === 'true')
  pet.setProps(noodles && !layered ? (ctx, cursor) => drawNoodleProps(ctx, noodles, {
    cursor,
    bedroom,
    progress: paused ? 0.7 : Math.max(0.08, Math.min(1, (currentWorldTime() - noodles.since) / 1600)),
  }) : !layered && clip === 'bed_desk_writing' ? drawDeskWriting : null,
  sleepPose?.roll ? (ctx) => rotateSleepingSprite(ctx, sleepPose.roll) : null)
  const frame = pet.select(clip, { restart, frame: sceneMotionFrame(), still: keepStill })
  root.dataset.paused = String(paused)
  pet.setPaused(Boolean(paused))
  return frame
}

function show(value) {
  const wasQuiet = projection?.connection === 'connected' && canUseEverydayMotion(projection.snapshot)
  projection = value?.protocol_version === 1 ? value : null
  const status = projection?.connection || 'unconfigured'
  const snapshot = projection?.snapshot
  if (staticFrame || surface === 'wallpaper') {
    root.dataset.surface = snapshot?.environment === 'desktop' ? 'desktop-preview' : 'wallpaper'
  }
  if (snapshot?.scene?.bedroom && ['room', 'wallpaper'].includes(root.dataset.surface)) {
    if (!staticFrame && !reducedMotion.matches) pet.preload('room_walk')
    if (snapshot.scene.bedroom.anchor === 'rest' && !staticFrame) pet.preload('bed_raise', 'bed_sitting', 'bed_pushing', 'bed_upright')
    if (snapshot.activity?.kind === 'wash_up') pet.preload('wash_brush')
  }
  const now = performance.now()
  const age = Number.isFinite(projection?.sampled_at_ms) ? Math.max(0, Date.now() - projection.sampled_at_ms) : 0
  sampledAt = now - age
  if (!wasQuiet || !canUseEverydayMotion(snapshot) || status !== 'connected') quietSince = now
  root.dataset.phase = snapshot?.sleep_phase || 'unknown'
  root.dataset.stateRevision = snapshot ? String(snapshot.state_revision) : ''
  root.dataset.worldPeriod = snapshot?.world_period || 'day'
  const kind = snapshot?.activity?.status === 'running' ? snapshot.activity.kind : null
  root.dataset.kettle = snapshot?.background?.includes('boil_water') || kind === 'boil_water' ? 'on' : 'off'
  root.dataset.place = snapshot && ['sleeping', 'forced_sleep'].includes(snapshot.sleep_phase)
    ? 'rest' : counterActivities.has(kind) ? 'counter' : working.has(kind) ? 'desk' : 'center'
  element('connection').textContent = labels[status] || labels.unconfigured
  element('runtime').textContent = snapshot ? runtimeLabels[snapshot.runtime_status] : ''
  element('world-time').textContent = snapshot ? worldTime(snapshot) : ''

  let activity = '等待角色状态'
  if (snapshot) {
    if (snapshot.sleep_phase === 'sleeping') activity = '在睡觉'
    else if (snapshot.sleep_phase === 'forced_sleep') activity = '强制休眠'
    else if (snapshot.activity?.night_trip) activity = '夜起去洗手间'
    else if (snapshot.activity) {
      const label = activities.get(snapshot.activity.kind) || `活动 · ${snapshot.activity.kind}`
      activity = past[snapshot.activity.status] ? `${label} · ${past[snapshot.activity.status]}` : label
    } else activity = root.dataset.surface === 'desktop-preview' ? '在桌面休息' : '正在休息'
  }
  displayedActivity = activity
  const game = snapshot?.activity?.game
  const board = element('wall-game')
  board.hidden = !['wallpaper', 'desktop-preview'].includes(root.dataset.surface) || !game || snapshot.sleep_phase !== 'awake'
  if (!board.hidden) {
    board.setAttribute('aria-label', `游戏第 ${game.frame} 帧，角色在第 ${game.lane + 1} 道`)
    board.replaceChildren(...[0, 1, 2].map((lane) => {
      const cell = document.createElement('span')
      cell.textContent = lane === game.lane ? '角色' : lane === game.blocked_lane ? '障碍' : '·'
      return cell
    }))
  }
  const notice = element('notice')
  notice.hidden = status === 'connected' || status === 'connecting'
  if (status === 'unconfigured') notice.textContent = '设置本机接入服务与只读令牌后，重新打开客户端。'
  if (status === 'disconnected') notice.textContent = snapshot
    ? `显示上次同步状态 · ${new Date(snapshot.observed_at).toLocaleTimeString('zh-CN')}`
    : '正在等待本机接入服务。'
  if (status === 'denied') notice.textContent = '请核对角色 ID 和访问令牌后，重新打开客户端。'
  const canAnimateScene = !staticFrame && !document.hidden && !reducedMotion.matches
    && status === 'connected' && snapshot?.runtime_status === 'running'
  return Promise.all([
    drawScene(projection, { animate: canAnimateScene, onMotion: () => updateMotion(true), onActorFrame: pet.setFrame }),
    updateMotion(),
  ]).then(([ready]) => ready)
}

if (staticFrame) window.drawWallpaperFrame = async (value) => {
  if (value?.connection !== 'connected' || !value.snapshot) return false
  if (!await show(value)) return false
  // 隐藏的离屏窗可能暂停动画帧，等一帧时保留定时回退。
  await new Promise((resolve) => {
    const timer = setTimeout(resolve, 70)
    requestAnimationFrame(() => { clearTimeout(timer); resolve() })
  })
  return !element('pet-avatar').hidden
}

if (consoleFrame) window.addEventListener('message', (event) => {
  // 网页与原生壁纸走同一个绘制入口。网页只接受同源父页面送出的展示投影。
  if (event.origin !== location.origin || event.source !== window.parent || event.data?.type !== 'life-projection') return
  root.dataset.surface = event.data.display === 'desktop' ? 'desktop-preview' : 'wallpaper'
  show(event.data.projection)
})

if (root.dataset.surface === 'room') {
  for (const [key, label] of everydayMotions) preview.add(new Option(label, key))
  preview.addEventListener('change', () => {
    replay.disabled = !preview.value
    updateMotion()
  })
  replay.addEventListener('click', () => updateMotion(true))
  element('motion-preview').addEventListener('toggle', (event) => {
    if (event.currentTarget.open || !preview.value) return
    preview.value = ''
    replay.disabled = true
    updateMotion()
  })
}

if (bridge) {
  show(null)
  let receivedUpdate = false
  bridge.onProjection((value) => { receivedUpdate = true; show(value) })
  void bridge.getProjection().then((value) => { if (!receivedUpdate) show(value) })
  element('open-room').addEventListener('click', () => bridge.openRoom())
  element('show-pet').addEventListener('click', () => bridge.showPet())
  element('hide-pet').addEventListener('click', () => bridge.hidePet())
  if (bridge.chatAvailable) {
    void bridge.chatAvailable().then((available) => { element('open-chat').hidden = !available })
    element('open-chat').addEventListener('click', () => bridge.openChat())
  }
} else {
  if (!staticFrame) show(null)
  element('pet-controls').hidden = true
}

if (surface === 'desktop' && bridge) {
  const canvas = element('pet-avatar')
  const bubble = element('desktop-bubble')
  const held = element('desktop-held-file')
  const tap = element('desktop-file-tap')
  let press
  let bubbleTimeout
  let lastHit
  function showBubble(text, persistent = false) {
    clearTimeout(bubbleTimeout)
    bubble.textContent = text
    bubble.hidden = !text
    if (!persistent && text) bubbleTimeout = setTimeout(() => { bubble.hidden = true }, 4800)
  }
  bridge.onFileMotion(({clip, label, carrying, clicking, left, persistent}) => {
    desktopFileClip = ['walk', 'wave', 'pick_up', 'eating', 'adjust_coat'].includes(clip) ? clip : undefined
    root.dataset.fileFacing = desktopFileClip === 'walk' && left ? 'left' : 'right'
    held.hidden = !carrying
    tap.hidden = !clicking
    if (!desktopFileClip) lastHit = undefined
    held.classList.toggle('swallowing', clip === 'eating')
    showBubble(label, Boolean(desktopFileClip) || persistent)
    updateMotion(true)
  })
  const hit = (value) => {
    if (lastHit !== value) {
      lastHit = value
      void bridge.reportHit(value)
    }
  }
  bridge.onPointer(({ x, y }) => {
    if (press && (Date.now() - press.startedAt) < 30_000) return hit(true)
    const bounds = canvas.getBoundingClientRect()
    if (canvas.hidden || x < bounds.left || y < bounds.top || x >= bounds.right || y >= bounds.bottom) return hit(false)
    const column = Math.floor((x - bounds.left) * canvas.width / bounds.width)
    const row = Math.floor((y - bounds.top) * canvas.height / bounds.height)
    try {
      hit(canvas.getContext('2d').getImageData(column, row, 1, 1).data[3] > 40)
    } catch {
      hit(false)
    }
  })
  const view = document.querySelector('.view')
  view.addEventListener('contextmenu', (event) => {
    if (!lastHit) return
    event.preventDefault()
    void bridge.openFilePanel()
  })
  view.addEventListener('pointerdown', (event) => {
    if (event.button !== 0 || !lastHit) return
    press = { x: event.screenX, y: event.screenY, dragged: false, startedAt: Date.now() }
    view.setPointerCapture(event.pointerId)
  })
  view.addEventListener('pointermove', (event) => {
    if (!press) return
    const x = event.screenX - press.x
    const y = event.screenY - press.y
    if (!press.dragged && Math.hypot(x, y) < 5) return
    press = { ...press, x: event.screenX, y: event.screenY, dragged: true }
    void bridge.movePet({ x, y })
  })
  view.addEventListener('pointercancel', () => { press = null })
  view.addEventListener('pointerup', async () => {
    const click = press && !press.dragged
    press = null
    if (!click) return
    if (await bridge.chatAvailable()) return bridge.openChat()
    showBubble(element('activity').textContent)
  })
}
document.addEventListener('visibilitychange', () => updateMotion())
reducedMotion.addEventListener('change', () => updateMotion())

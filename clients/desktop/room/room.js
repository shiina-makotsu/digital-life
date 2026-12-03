const bridge = window.roomDesktop
const element = (id) => document.getElementById(id)
const root = document.documentElement
const query = new URLSearchParams(location.search)
root.dataset.surface = query.get('surface') === 'pet' ? 'pet' : 'room'
const pet = startPetPlayer(element('pet-avatar'))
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
const activities = new Map(Object.entries({
  draft: '写草稿', boil_water: '烧水', prepare_noodles: '煮泡面', eat_noodles: '吃泡面',
  brew_tea: '泡茶', drink_tea: '喝茶', read: '看书', clean: '收拾房间', craft: '做手工',
  use_phone: '玩手机', use_computer: '用电脑', bathroom: '去洗手间',
  cook: '准备饭菜', order_food: '等外卖', eat_meal: '用餐',
}))
const past = { paused: '暂停', completed: '完成', failed: '失败', cancelled: '取消' }
const cooking = new Set(['boil_water', 'prepare_noodles', 'brew_tea', 'cook'])
const working = new Set(['draft', 'read', 'craft', 'use_computer'])
let projection
let sampledAt = performance.now()
let quietSince = sampledAt
let motionTimer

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
  const keepStill = document.hidden || reducedMotion.matches
  const connected = projection?.connection === 'connected' && snapshot?.runtime_status === 'running'
  const paused = keepStill || (!preferredClip && !connected)
  let clip = preferredClip || petClipFor(snapshot)
  previewLabel.hidden = !preferredClip
  if (preferredClip) {
    const label = `预览 · ${everydayMotions.get(preferredClip)}`
    if (previewLabel.textContent !== label) previewLabel.textContent = label
  }
  if (!preferredClip && !paused && canUseEverydayMotion(snapshot)) {
    const now = performance.now()
    const startDelay = 2400 - (now - quietSince)
    if (startDelay > 0) {
      motionTimer = setTimeout(updateMotion, startDelay)
    } else {
      const time = Date.parse(snapshot.world_time) + (now - sampledAt)
      const motion = everydayMotionAt(time)
      clip = motion.clip
      motionTimer = setTimeout(updateMotion, Math.ceil(motion.until))
    }
  }
  void pet.select(clip, { restart, still: Boolean(preferredClip && reducedMotion.matches) })
  root.dataset.paused = String(paused)
  pet.setPaused(Boolean(paused))
}

function show(value) {
  const wasQuiet = projection?.connection === 'connected' && canUseEverydayMotion(projection.snapshot)
  projection = value?.protocol_version === 1 ? value : null
  const status = projection?.connection || 'unconfigured'
  const snapshot = projection?.snapshot
  const now = performance.now()
  const age = Number.isFinite(projection?.sampled_at_ms) ? Math.max(0, Date.now() - projection.sampled_at_ms) : 0
  sampledAt = now - age
  if (!wasQuiet || !canUseEverydayMotion(snapshot) || status !== 'connected') quietSince = now
  root.dataset.phase = snapshot?.sleep_phase || 'unknown'
  const kind = snapshot?.activity?.status === 'running' ? snapshot.activity.kind : null
  root.dataset.place = snapshot && ['sleeping', 'forced_sleep'].includes(snapshot.sleep_phase)
    ? 'rest' : cooking.has(kind) ? 'counter' : working.has(kind) ? 'desk' : 'center'
  element('connection').textContent = labels[status] || labels.unconfigured
  element('runtime').textContent = snapshot ? runtimeLabels[snapshot.runtime_status] : ''
  element('world-time').textContent = snapshot ? `房间时间 ${worldTime(snapshot)}` : ''

  let activity = '等待角色状态'
  if (snapshot) {
    if (snapshot.sleep_phase === 'sleeping') activity = '在睡觉'
    else if (snapshot.sleep_phase === 'forced_sleep') activity = '强制休眠'
    else if (snapshot.activity) {
      const label = activities.get(snapshot.activity.kind) || `活动 · ${snapshot.activity.kind}`
      activity = past[snapshot.activity.status] ? `${label} · ${past[snapshot.activity.status]}` : label
    } else activity = '在房间休息'
  }
  element('activity').textContent = activity
  const notice = element('notice')
  notice.hidden = status === 'connected' || status === 'connecting'
  if (status === 'unconfigured') notice.textContent = '设置本机接入服务与只读令牌后，重新打开客户端。'
  if (status === 'disconnected') notice.textContent = snapshot
    ? `显示上次同步状态 · ${new Date(snapshot.observed_at).toLocaleTimeString('zh-CN')}`
    : '正在等待本机接入服务。'
  if (status === 'denied') notice.textContent = '请核对角色 ID 和访问令牌后，重新打开客户端。'
  updateMotion()
}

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
  show(null)
  element('pet-controls').hidden = true
}
document.addEventListener('visibilitychange', () => updateMotion())
reducedMotion.addEventListener('change', () => updateMotion())

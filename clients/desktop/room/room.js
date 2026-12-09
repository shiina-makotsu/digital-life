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
const desktopStage = startDesktopPropStage(element('pet-avatar'), pet.setStageActive)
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
const counterActivities = new Set(['boil_water', 'prepare_noodles', 'brew_tea', 'cook', 'grind_coffee', 'brew_coffee', 'drink_coffee'])
const working = new Set(['draft', 'read', 'write_diary', 'read_diary', 'craft', 'use_computer', 'game', 'maintain_server', 'assemble_model'])
let projection
let sampledAt = performance.now()
let quietSince = sampledAt
let nextStrollAt = 0
let motionTimer
let desktopFileClip
let desktopFileLeft
let desktopPose
let desktopReaction
let desktopNight

function updateMotion(restart = false) {
  clearTimeout(motionTimer)
  const snapshot = projection?.snapshot
  const preferredClip = root.dataset.surface === 'room' && everydayMotions.has(preview.value) ? preview.value : null
  const keepStill = staticFrame || document.hidden || reducedMotion.matches
  const connected = projection?.connection === 'connected' && snapshot?.runtime_status === 'running'
  const desktop = ['desktop', 'desktop-preview'].includes(root.dataset.surface)
  const localTime = new Date()
  const outfit = desktop ? desktopLocalOutfit(snapshot, localTime, projection?.outfit_mode, projection?.outfit_choices) : 'coat'
  const thermal = desktop ? desktopThermalState(outfit, snapshot?.desktop_temperature_c) : ''
  const gesture = desktopFileClip || desktopPose?.clip || desktopReaction?.clip
  const paused = keepStill || (!gesture && !preferredClip && !connected)
  const night = desktop ? desktopNightClip(desktopNight, performance.now(), paused, outfit) : null
  let sceneClip = sceneMotionClip()
  let clip = sceneClip || night?.clip || gesture
    || preferredClip || petClipFor(snapshot)
  if (desktop) {
    root.dataset.desktopOutfit = outfit
    root.dataset.desktopThermal = thermal
    root.dataset.worldPeriod = desktopLocalPeriod(localTime)
    const flipped = desktopFileClip ? desktopFileLeft : desktopPose?.left ?? desktopReaction?.left
    root.dataset.fileFacing = !night && flipped ? 'left' : 'right'
  }
  if (night?.wait) motionTimer = setTimeout(updateMotion, Math.ceil(night.wait))
  previewLabel.hidden = !preferredClip
  if (preferredClip) {
    const label = `预览 · ${everydayMotions.get(preferredClip)}`
    if (previewLabel.textContent !== label) previewLabel.textContent = label
  }
  if (!sceneClip && !gesture && !night && !preferredClip && !paused && canUseEverydayMotion(snapshot)) {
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
  const noodles = !desktop && !sceneClip && !gesture && !night && !preferredClip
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
  const stage = desktop && !gesture ? desktopPropRequest(snapshot,clip,outfit,desktopNight) : null
  const stageReady = desktopStage.sync(stage,{paused,interrupt:!desktop || Boolean(gesture),currentWorldTime})
  // The bed scene owns both the character and the bedding through the rise.
  if (desktop && !gesture && (stage || night)) clip = 'idle'
  if (desktop && clip === 'walk') clip = 'desktop_walk'
  if (desktop) clip = desktopDressedClip(clip, outfit)
  const lying = night?.clip.endsWith('_rest')
  const thermalMotion = !gesture && !sceneClip ? thermal : ''
  if (thermalMotion && !night) clip = `${outfit}_${thermal}`
  if (thermalMotion === 'cold' && lying) clip = `${outfit}_cold_rest`
  if (noodles) {
    const [base, accent] = noodlePackageStyle(noodles.product)
    root.style.setProperty('--noodle-pack-base', base)
    root.style.setProperty('--noodle-pack-accent', accent)
  }
  pet.setRoomLayout(root.dataset.bedroom === 'true')
  const props = noodles && !layered ? (ctx, cursor) => drawNoodleProps(ctx, noodles, {
    cursor,
    bedroom,
    progress: paused ? 0.7 : Math.max(0.08, Math.min(1, (currentWorldTime() - noodles.since) / 1600)),
  }) : !layered && clip === 'bed_desk_writing' ? drawDeskWriting : null
  pet.setProps(thermalMotion === 'hot' && (!night || lying) ? (ctx, cursor) => {
    props?.(ctx, cursor)
    drawDesktopSweat(ctx, cursor, lying)
  } : props, clip === 'underwear_cold_rest' ? (ctx, cursor) => ctx.translate(Math.sin(cursor*Math.PI/2)*1.4, 0)
    : sleepPose?.roll ? ctx => rotateSleepingSprite(ctx, sleepPose.roll) : null)
  const frame = pet.select(clip, { restart, frame: sceneMotionFrame(), still: keepStill })
  root.dataset.paused = String(paused)
  pet.setPaused(Boolean(paused))
  return stageReady ? Promise.all([frame,stageReady]) : frame
}

function show(value) {
  const wasQuiet = projection?.connection === 'connected' && canUseEverydayMotion(projection.snapshot)
  const previous = projection?.snapshot
  projection = value?.protocol_version === 1 ? value : null
  const status = projection?.connection || 'unconfigured'
  const snapshot = projection?.snapshot
  desktopNight = desktopNightTransition(desktopNight, previous, snapshot, performance.now())
  if (staticFrame || surface === 'wallpaper') {
    root.dataset.surface = snapshot?.environment === 'desktop' ? 'desktop-preview' : 'wallpaper'
  }
  if (snapshot?.scene?.bedroom && ['room', 'wallpaper'].includes(root.dataset.surface)) {
    if (!staticFrame && !reducedMotion.matches) pet.preload('walk')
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

if (consoleFrame) {
  const avatar = element('pet-avatar')
  let reported = false
  function reportFirstFrame() {
    if (reported || !projection?.snapshot || avatar.hidden || root.dataset.sceneLoading === 'true') return
    reported = true
    firstFrame.disconnect()
    requestAnimationFrame(() => window.parent.postMessage({type: 'life-scene-first-frame'}, location.origin))
  }
  const firstFrame = new MutationObserver(reportFirstFrame)
  firstFrame.observe(avatar, {attributes: true, attributeFilter: ['hidden']})
  firstFrame.observe(root, {attributes: true, attributeFilter: ['data-scene-loading']})
  window.addEventListener('message', (event) => {
    // 网页与原生壁纸走同一个绘制入口。网页只接受同源父页面送出的展示投影。
    if (event.origin !== location.origin || event.source !== window.parent || event.data?.type !== 'life-projection') return
    root.dataset.surface = event.data.display === 'desktop' ? 'desktop-preview' : 'wallpaper'
    void show(event.data.projection)
    reportFirstFrame()
  })
  window.parent.postMessage({type: 'life-scene-listening'}, location.origin)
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
  if (!staticFrame) show(null)
  element('pet-controls').hidden = true
}

if (surface === 'desktop' && bridge) {
  const canvas = element('pet-avatar')
  const bubble = element('desktop-bubble')
  const held = element('desktop-held-file')
  const fileIcon = held.querySelector('img')
  const placeholder = held.querySelector('span')
  const tap = element('desktop-file-tap')
  pet.preload('desktop_held', 'desktop_walk')
  let press
  let bubbleTimeout
  let reactionTimeout
  let clickTimeout
  let clickSequence = 0
  let lastHit
  let lastCursor
  let lastReactAt = -Infinity
  let lastStartledAt = -Infinity
  let reachNext = true
  function showBubble(text, persistent = false) {
    clearTimeout(bubbleTimeout)
    bubble.textContent = text
    bubble.hidden = !text
    if (!persistent && text) bubbleTimeout = setTimeout(() => { bubble.hidden = true }, 4800)
  }
  bridge.onFileMotion(({clip, label, carrying, clicking, left, persistent, icon, origin, snack}) => {
    const supported = ['walk', 'wave', 'pick_up', 'eating', 'adjust_coat', 'look_around']
    desktopFileClip = supported.includes(clip) || Object.hasOwn(desktopInteractionFrames, clip) ? clip : undefined
    desktopFileLeft = left
    const actualIcon = typeof icon === 'string' && icon.startsWith('data:image/png;base64,')
    if (actualIcon && fileIcon.getAttribute('src') !== icon) fileIcon.src = icon
    fileIcon.hidden = !actualIcon
    placeholder.hidden = actualIcon
    placeholder.textContent = snack ? '🍪' : '▤'
    held.dataset.clip = desktopFileClip || ''
    if (origin) {
      held.style.setProperty('--icon-start-x', origin.x + '%')
      held.style.setProperty('--icon-start-y', origin.y + '%')
    }
    held.hidden = !carrying
    tap.hidden = !clicking
    lastHit = undefined
    showBubble(label, Boolean(desktopFileClip) || persistent)
    updateMotion(true)
  })
  bridge.onPetMotion(({clip, left, speech = ''}) => {
    desktopPose = clip === 'desktop_walk' || Object.hasOwn(desktopInteractionFrames, clip) ? {clip, left} : undefined
    lastHit = undefined
    if (desktopPose) showBubble(speech)
    updateMotion(true)
  })
  const hit = (value) => {
    if (lastHit !== value) {
      lastHit = value
      void bridge.reportHit(value)
    }
  }
  function hitsAvatar(x, y) {
    const bounds = canvas.getBoundingClientRect()
    if (canvas.hidden || x < bounds.left || y < bounds.top || x >= bounds.right || y >= bounds.bottom) return false
    let column = Math.floor((x - bounds.left) * canvas.width / bounds.width)
    if (root.dataset.fileFacing === 'left') column = canvas.width - 1 - column
    const row = Math.floor((y - bounds.top) * canvas.height / bounds.height)
    try {
      if (desktopStage.active()) return desktopStage.hit(column,row)
      return canvas.getContext('2d').getImageData(column, row, 1, 1).data[3] > 40
    } catch {
      return false
    }
  }
  function react(clip, ms, speech = '', left = false) {
    if (desktopFileClip || desktopPose || press) return
    const outfit = desktopLocalOutfit(projection?.snapshot, new Date(), projection?.outfit_mode, projection?.outfit_choices)
    const night = desktopNightClip(desktopNight, performance.now(), false, outfit)
    if (night) {
      if (speech) showBubble(night.clip.endsWith('_rest') ? '唔……' : '你好。')
      return
    }
    if (speech) showBubble(speech)
    lastReactAt = performance.now()
    desktopReaction = {clip, left}
    clearTimeout(reactionTimeout)
    updateMotion(true)
    reactionTimeout = setTimeout(() => { desktopReaction = undefined; updateMotion(true) }, ms)
  }
  bridge.onPointer(({ x, y, near }) => {
    if (press) return
    const onCharacter = hitsAvatar(x, y)
    hit(onCharacter)
    if (!near) { lastCursor = undefined; return }
    const now = performance.now()
    const close = Math.abs(x / canvas.clientWidth - .5) < .43
      && y / canvas.clientHeight >= .08 && y / canvas.clientHeight <= .76
    const dx = x - (lastCursor?.x ?? x)
    const changed = close && (!lastCursor || Math.hypot(dx, y - lastCursor.y) > 4)
    const startled = onCharacter && Math.abs(dx) >= 19 && Math.sign(dx) === -Math.sign(lastCursor?.dx)
    lastCursor = {x, y, dx: dx || lastCursor?.dx || 0}
    if (!changed || clickTimeout) return
    if (startled && now - lastStartledAt >= 1700
      && (!desktopReaction || desktopReaction.clip.startsWith('desktop_look'))) {
      lastStartledAt = now
      const reaching = reachNext
      reachNext = !reachNext
      react(reaching ? 'desktop_reach_cursor' : 'desktop_startled', 530, '', x > canvas.clientWidth / 2)
      return
    }
    if (now - lastReactAt < 1500 || desktopReaction) return
    if (Math.abs(x / canvas.clientWidth - .5) > .07) {
      react(x < canvas.clientWidth / 2 ? 'desktop_look_left' : 'desktop_look_right', 580)
    }
  })
  const greet = () => react('wave', 1080, '你好呀。')
  bridge.onPetGreeting(greet)
  const view = document.querySelector('.view')
  view.addEventListener('contextmenu', (event) => {
    if (!hitsAvatar(event.clientX, event.clientY)) return
    event.preventDefault()
    clickSequence++
    clearTimeout(clickTimeout)
    clickTimeout = undefined
    void bridge.openPetMenu()
  })
  view.addEventListener('dblclick', async (event) => {
    if (!hitsAvatar(event.clientX, event.clientY)) return
    clickSequence++
    clearTimeout(clickTimeout)
    clickTimeout = undefined
    if (await bridge.chatAvailable()) void bridge.openChat()
    else showBubble('对话暂不可用。')
  })
  view.addEventListener('auxclick', (event) => {
    if (event.button === 1 && hitsAvatar(event.clientX, event.clientY)) react('desktop_startled', 530)
  })
  view.addEventListener('wheel', (event) => {
    if (!hitsAvatar(event.clientX, event.clientY)) return
    event.preventDefault()
    if (performance.now() - lastReactAt > 620) {
      react(event.deltaY < 0 || event.deltaX < 0 ? 'desktop_look_left' : 'desktop_look_right', 580)
    }
  }, {passive:false})
  view.addEventListener('pointerdown', (event) => {
    if (event.button !== 0 || press || !hitsAvatar(event.clientX, event.clientY)) return
    clearTimeout(clickTimeout)
    clickTimeout = undefined
    const x = event.clientX
    const y = event.clientY
    const head = Math.abs(x / canvas.clientWidth - .5) <= .108 && y / canvas.clientHeight < .38
    press = { id:event.pointerId, head, sequence:++clickSequence, started:bridge.beginPetDrag({x, y}) }
    view.setPointerCapture(event.pointerId)
  })
  async function finishPress(event, commit) {
    if (!press || event.pointerId !== press.id) return
    const {started, head, sequence} = press
    press = null
    lastHit = undefined
    if (await started && await bridge.endPetDrag(commit) === false && sequence === clickSequence) {
      clickTimeout = setTimeout(() => {
        clickTimeout = undefined
        if (head) react('desktop_petted', 720, '嗯？')
        else greet()
      }, 250)
    }
  }
  view.addEventListener('pointerup', event => void finishPress(event, true))
  view.addEventListener('pointercancel', event => void finishPress(event, false))
  view.addEventListener('lostpointercapture', event => void finishPress(event, false))
}
document.addEventListener('visibilitychange', () => updateMotion())
reducedMotion.addEventListener('change', () => updateMotion())
if (surface === 'desktop' || consoleFrame || surface === 'wallpaper') {
  setInterval(() => {
    const now = new Date()
    if (!document.hidden && ['desktop','desktop-preview'].includes(root.dataset.surface)
      && (root.dataset.worldPeriod !== desktopLocalPeriod(now)
        || root.dataset.desktopOutfit !== desktopLocalOutfit(
          projection?.snapshot, now, projection?.outfit_mode, projection?.outfit_choices))) updateMotion()
  }, 4000)
}

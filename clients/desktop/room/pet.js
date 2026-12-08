const firstEditionPet = 'Makotsu'

const desktopNightFrames = 64
const desktopNightStep = 80
const desktopWardrobeGroups = {
  coat: ['coat', 'coat-elegant', 'coat-punk', 'coat-knit', 'coat-mesh'],
  underwear: ['underwear', 'underwear-bow', 'underwear-cross', 'underwear-bone', 'underwear-veil'],
  pajamas: ['pajamas', 'pajamas-robe', 'pajamas-shorts', 'pajamas-slip', 'pajamas-shirt'],
}
const desktopFrameClips = new Map([
  ['desktop_walk', {asset:'pet-walk.webp', grid:[8, 3], frames:22, stepMs:40, originalSize:[256, 256]}],
])
const desktopInteractionFrames = {
  desktop_look_left: [0, 580],
  desktop_look_right: [1, 580],
  desktop_petted: [2, 550, 170],
  desktop_startled: [3, 190, 340],
  desktop_held: [4, 135, 600],
  desktop_fall: [6, 350],
  desktop_land: [7, 290],
  desktop_peek: [1, 500],
  desktop_reach_cursor: [8, 480],
  desktop_icon_take: [8, 245, 275],
  desktop_icon_bite: [10, 270],
  desktop_icon_done: [11, 410],
}
for (const [clip, [first, ...frameDurations]] of Object.entries(desktopInteractionFrames)) {
  desktopFrameClips.set(clip, {asset:'pet-interactions.webp', grid:[4, 3], originalSize:[256, 256],
    first, frameDurations, once:true})
}
for (const outfit of Object.values(desktopWardrobeGroups).flat().filter(value => value !== 'coat')) {
  const base = {asset:`pet-nightwear-${outfit}.webp`, grid:[8, 10], originalSize:[256, 256]}
  desktopFrameClips.set(`${outfit}_idle`, {...base, first:0, frames:4, frameDurations:[1300, 120, 120, 600]})
  desktopFrameClips.set(`${outfit}_rest`, {...base, first:4, frames:12, stepMs:320})
  const rise = {...base, first:16, frames:desktopNightFrames, stepMs:desktopNightStep, once:true}
  desktopFrameClips.set(`${outfit}_rise`, rise)
  desktopFrameClips.set(`${outfit}_lie_down`, {...rise, reverse:true})
  const actions = {asset:`pet-night-actions-${outfit}.webp`, grid:[8, 6], originalSize:[256, 256]}
  for (const [clip, [first, ...frameDurations]] of Object.entries(desktopInteractionFrames)) {
    desktopFrameClips.set(`${outfit}_${clip}`, {...actions, first, frameDurations, once:true})
  }
  desktopFrameClips.set(`${outfit}_wave`, {...actions, first:12, frameDurations:[170, 250, 380, 260], once:true})
  if (desktopWardrobeGroups.pajamas.includes(outfit)) {
    desktopFrameClips.set(`${outfit}_hot`, {...actions, first:16, frameDurations:[480, 410, 430, 720]})
  }
  if (desktopWardrobeGroups.underwear.includes(outfit)) {
    desktopFrameClips.set(`${outfit}_cold`, {...actions, first:16, frameDurations:[110, 95, 150, 490]})
    desktopFrameClips.set(`${outfit}_cold_rest`, {...base, first:4, frames:12, stepMs:150})
  }
  desktopFrameClips.set(`${outfit}_desktop_walk`, {...actions, first:20, frames:22, stepMs:40})
}

function desktopLocalPeriod(now = new Date()) {
  const hour = now.getHours()
  return hour >= 7 && hour < 19 ? 'day' : 'night'
}

function desktopLocalOutfit(snapshot, now = new Date(), mode = 'auto', choices = {}) {
  if (Object.values(desktopWardrobeGroups).some(group => group.includes(mode))) return mode
  const asleep = ['sleeping','forced_sleep'].includes(snapshot?.sleep_phase)
  const family = desktopLocalPeriod(now) === 'day' && !asleep ? 'coat'
    : snapshot?.sleep_outfit === 'underwear' ? 'underwear' : 'pajamas'
  return desktopWardrobeGroups[family].includes(choices?.[family]) ? choices[family] : family
}

function desktopThermalState(outfit, temperature) {
  if (!Number.isFinite(temperature)) return ''
  if (desktopWardrobeGroups.pajamas.includes(outfit) && temperature >= 24) return 'hot'
  if (desktopWardrobeGroups.underwear.includes(outfit) && temperature <= 18) return 'cold'
  return ''
}

function drawDesktopSweat(ctx, frame, lying) {
  const x = lying ? 72 : 146
  const y = (lying ? 138 : 66) + (frame % 4) * 2.5
  ctx.save()
  ctx.globalAlpha = .85 - (frame % 4) * .12
  ctx.fillStyle = '#a5d5eb'
  ctx.strokeStyle = '#557c9e'
  ctx.lineWidth = .65
  ctx.beginPath()
  ctx.moveTo(x, y - 4)
  ctx.bezierCurveTo(x + 2, y - 1, x + 4, y + 1, x + 2, y + 4)
  ctx.bezierCurveTo(x - 2, y + 6, x - 3, y + 1, x, y - 4)
  ctx.fill()
  ctx.stroke()
  ctx.restore()
}

function desktopDressedClip(clip, outfit) {
  if (outfit === 'coat') return clip
  const uses = {pick_up:'desktop_icon_take', eating:'desktop_icon_bite', look_around:'desktop_look_right'}
  const dressed = `${outfit}_${uses[clip] || clip}`
  return desktopFrameClips.has(dressed) ? dressed : `${outfit}_idle`
}

function desktopNightTransition(night, previous, current, now) {
  if (current?.environment !== 'desktop') return null
  const sleeping = ['sleeping', 'forced_sleep'].includes(current.sleep_phase)
  const wasSleeping = previous?.environment === 'desktop' && ['sleeping', 'forced_sleep'].includes(previous.sleep_phase)
  if (sleeping) {
    if (wasSleeping && night && night.phase !== 'rise') return night
    const outfit = current.sleep_outfit === 'underwear' ? 'underwear' : 'pajamas'
    return {outfit, phase:previous?.sleep_phase === 'awake' ? 'lie_down' : 'rest', at:now}
  }
  if (wasSleeping && current.sleep_phase === 'awake' && night) return {...night, phase:'rise', at:now}
  return night?.phase === 'rise' ? night : null
}

function desktopNightClip(night, now, still, outfit = night?.outfit) {
  if (!night || outfit === 'coat') return null
  const { phase } = night
  const age = now - night.at
  const movement = desktopNightFrames * desktopNightStep
  const hold = 1300
  if (phase === 'rise') {
    if (still || age >= movement + hold) return null
    return age < movement ? {clip:`${outfit}_rise`, wait:movement-age}
      : {clip:`${outfit}_idle`, wait:movement+hold-age}
  }
  if (phase === 'rest' || still || age >= hold + movement) return {clip:`${outfit}_rest`}
  return age < hold ? {clip:`${outfit}_idle`, wait:hold-age}
    : {clip:`${outfit}_lie_down`, wait:hold+movement-age}
}

const activityClips = new Map([
  ['read', 'reading'], ['draft', 'writing'], ['craft', 'crafting'], ['use_computer', 'computer'],
  ['read_diary', 'reading'], ['write_diary', 'writing'],
  ['brew_tea', 'pouring'], ['boil_water', 'pouring'], ['cook', 'cooking'], ['prepare_noodles', 'cooking'],
  ['grind_coffee', 'cooking'], ['brew_coffee', 'pouring'], ['drink_coffee', 'drinking'],
  ['drink_tea', 'drinking'], ['drink_water', 'drinking'], ['eat_noodles', 'eating'], ['eat_meal', 'eating'],
  ['drink_milk', 'drinking'], ['wipe_down', 'wash_dry'], ['care_rest', 'side_lying'],
  ['take_remedy', 'drinking'], ['consult_clinic', 'phone'],
  ['use_phone', 'phone'], ['clean', 'cleaning'], ['order_food', 'delivery'], ['bathroom', 'walk'], ['walk', 'walk'],
  ['assemble_model', 'crafting'], ['maintain_server', 'computer'], ['game', 'computer'],
  ['feed_cat', 'squat_down'], ['play_with_cat', 'crouched_rest'],
  ['clean_litter', 'crouched_rest'],
  ['wash_up', 'wash_brush'], ['stretch', 'stretch'], ['short_rest', 'side_lying'],
])
const atlasRows = {
  desk: ['reading', 'writing', 'crafting', 'computer'],
  kitchen: ['pouring', 'cooking', 'drinking'],
  rest: ['sleeping', 'phone', 'cleaning', 'delivery'],
}

const bedroomDeskClips = {
  use_computer: 'bed_desk_computer', game: 'bed_desk_computer',
  draft: 'bed_desk_writing', maintain_server: 'bed_desk_computer',
  write_diary: 'bed_desk_writing', read_diary: 'bed_desk_reading',
  eat_meal: 'bed_desk_eating', eat_noodles: 'bed_desk_eating',
  drink_water: 'bed_desk_drinking', drink_tea: 'bed_desk_drinking', drink_coffee: 'bed_desk_drinking',
  drink_milk: 'bed_desk_drinking', take_remedy: 'bed_desk_drinking',
  read: 'bed_desk_reading',
}

const petClips = new Map([
  ['idle', {
    asset: 'makotsu_idle_front.png', grid: [4, 2], first: 0, frames: 8,
    frameDurations: [1600, 500, 500, 700, 65, 85, 70, 580], fill: 0.66, anchor: 0.977,
  }],
  ['walk', {
    asset: 'makotsu_walk.png', grid: [4, 3], first: 0, frames: 8,
    stepMs: 110, fill: 1, anchor: 210.5 / 256,
  }],
  ['bed_sleep', {
    asset: 'bedroom-poses.webp', grid: [4, 2], first: 0, frames: 4,
    frameDurations: [1100, 850, 800, 1050], fill: 0.91, anchor: 0.804,
  }],
  ['bed_phone', {
    asset: 'bedroom-poses.webp', grid: [4, 2], first: 4, frames: 4,
    frameDurations: [1150, 620, 830, 870], fill: 0.91, anchor: 0.85,
  }],
])
for (const [asset, poses] of [
  ['bed-rise.webp', [['bed_raise', 0.79], ['bed_sitting', 0.96], ['bed_pushing', 0.945], ['bed_upright', 0.946]]],
  ['washroom.webp', [['wash_brush', 0.963], ['wash_rinse', 0.963], ['wash_face', 0.965], ['wash_dry', 0.965]]],
]) {
  poses.forEach(([name, anchor], index) => {
    petClips.set(name, { asset, grid: [2, 2], first: index, frames: 1, fill: 0.84, anchor, once: true, frameDurations: [420] })
  })
}

// 朝左坐进场景已有的椅子。髋部对齐座面，手边的键鼠直接使用卧室背景。
for (const [row, name] of ['computer', 'eating', 'drinking', 'reading'].entries()) {
  petClips.set(`bed_desk_${name}`, {
    asset: 'bedroom-desk.webp', grid: [4, 4], first: row * 4, frames: 4,
    frameDurations: [980, 670, 420, 710], fill: 0.8, anchor: 0.78,
  })
}
petClips.set('bed_desk_writing', {
  ...petClips.get('bed_desk_computer'), frameDurations: [520, 380, 420, 620],
})
// 通用用餐和卧室用餐共用空手帧。各显示环境保留自己的落点和大小。
petClips.set('eating', { ...petClips.get('bed_desk_eating'), fill: 0.69, anchor: 0.965 })
for (const [sheet, names] of Object.entries(atlasRows)) {
  names.forEach((name, row) => petClips.set(name, {
    asset: `${sheet}.png`, grid: [4, 4], first: row * 4, frames: 4,
    stepMs: name === 'sleeping' ? 380 : 190, fill: name === 'sleeping' ? 0.66 : 0.75, anchor: 0.96,
  }))
}

// Rows with different silhouettes use the actual sheet gutters and a shared floor anchor.
const everydayAtlases = [
  { asset: 'postures.png', edges: [0, 357, 805, 1086], rows: [
    ['crouched_rest', '蹲坐', 0.52, 0.96], ['chair_rest', '坐椅子', 0.62, 0.92], ['prone_rest', '趴着', 0.75, 0.88],
  ] },
  { asset: 'relaxed-postures.png', edges: [0, 313, 640, 849, 1254], rows: [
    ['cross_legged', '盘腿坐', 0.54, 0.96], ['side_seated', '侧坐', 0.56, 0.92],
    ['side_lying', '侧躺', 0.72, 0.93], ['leaning', '斜倚休息', 0.66, 0.995],
  ] },
  { asset: 'fidgets.png', edges: [0, 313, 627, 940, 1254], once: true, rows: [
    ['stretch', '伸懒腰', 0.66, 0.988], ['yawn', '打哈欠', 0.66, 0.99],
    ['rub_eye', '揉眼', 0.66, 0.988], ['brush_hair', '拨头发', 0.66, 0.994],
  ] },
  { asset: 'gestures.png', edges: [0, 313, 627, 940, 1254], once: true, rows: [
    ['nod', '点头', 0.66, 0.974], ['shake_head', '摇头', 0.66, 0.976],
    ['think', '歪头托腮', 0.66, 0.98], ['wave', '挥手', 0.66, 0.99],
  ] },
  { asset: 'movement.png', edges: [0, 318, 624, 939, 1254], once: true, rows: [
    ['sit_down', '坐下', 0.66, 0.99], ['squat_down', '蹲下', 0.66, 0.95],
    ['pick_up', '弯腰捡东西', 0.66, 0.985], ['adjust_coat', '整理袖口和衣服', 0.66, 0.98],
  ] },
]

const poseFrameDurations = [2050, 760, 110, 850]
const gestureFrameDurations = [170, 255, 385, 270]
const turnFrameDurations = [200, 180, 180, 270]
const everydayMotions = new Map()
for (const { asset, edges, once = false, rows } of everydayAtlases) {
  rows.forEach(([key, label, fill, anchor], row) => {
    const frameDurations = ['sit_down', 'squat_down'].includes(key) ? turnFrameDurations
      : once ? gestureFrameDurations : poseFrameDurations
    petClips.set(key, {
      asset, grid: [4, rows.length], first: row * 4, frames: 4, edges,
      frameDurations, fill, anchor, once, stillFrame: once ? 2 : 0,
    })
    everydayMotions.set(key, label)
  })
}
for (const [key, label, forward] of [
  ['rise_from_chair', '从椅子起身', 'sit_down'], ['rise_from_squat', '从蹲姿起身', 'squat_down'],
]) {
  const clip = petClips.get(forward)
  petClips.set(key, { ...clip, reverse: true, frameDurations: [...clip.frameDurations].reverse() })
  everydayMotions.set(key, label)
}
petClips.set('look_around', { ...petClips.get('shake_head'), frameDurations: [160, 560, 570, 230] })
everydayMotions.set('look_around', '左看看右看看')

const quietInterval = 26000
const quietStillTime = 10500
const quietMotions = [
  ['sit_down', 'chair_rest', 'rise_from_chair'], ['stretch'],
  ['squat_down', 'crouched_rest', 'rise_from_squat'], ['brush_hair'],
  ['prone_rest'], ['yawn'], ['cross_legged'], ['think'], ['side_seated'], ['look_around'],
  ['adjust_coat'], ['side_lying'], ['rub_eye'], ['leaning'],
]

function everydayMotionAt(worldTimeMs) {
  const slot = Math.floor(worldTimeMs / quietInterval)
  const motionIndex = (slot % quietMotions.length + quietMotions.length) % quietMotions.length
  let offset = worldTimeMs - slot * quietInterval
  if (offset < quietStillTime) return { clip: 'idle', until: quietStillTime - offset }
  offset -= quietStillTime
  for (const clip of quietMotions[motionIndex]) {
    const animation = petClips.get(clip)
    const durations = smoothPetClips[clip]?.frameDurations || animation.frameDurations
    const duration = animation.once ? durations.reduce((total, ms) => total + ms, 0) : 9400
    if (offset < duration) return { clip, until: duration - offset }
    offset -= duration
  }
  return { clip: 'idle', until: (slot + 1) * quietInterval - worldTimeMs }
}

function petClipFor(snapshot) {
  const bedroom = snapshot?.scene?.bedroom
  if (['bed_sleep', 'bed_phone'].includes(bedroom?.pose)) return bedroom.pose
  if (['sleeping', 'forced_sleep'].includes(snapshot?.sleep_phase)) return 'sleeping'
  if (snapshot?.activity?.status === 'running') {
    const kind = snapshot.activity.kind
    if (bedroom?.anchor === 'desk' && Object.hasOwn(bedroomDeskClips, kind)) return bedroomDeskClips[kind]
    return activityClips.get(kind) || 'idle'
  }
  return 'idle'
}

function drawDeskWriting(ctx, cursor) {
  const tip = [53 + 3 * (cursor % 3), 151 - (cursor % 2)]
  ctx.save()
  ctx.lineCap = 'round'
  ctx.strokeStyle = '#514055'
  ctx.lineWidth = 1
  for (const y of [148, 151, 154]) {
    ctx.beginPath()
    ctx.moveTo(49, y)
    ctx.lineTo(62, y - 1)
    ctx.stroke()
  }
  ctx.beginPath()
  ctx.moveTo(...tip)
  ctx.lineTo(77 + cursor % 2, 169)
  ctx.strokeStyle = '#4e335a'
  ctx.lineWidth = 3
  ctx.stroke()
  ctx.restore()
}

const sleepBreathing = [
  { name: 'rest', duration: 16000 },
  { name: 'turn', duration: 2600 },
  { name: 'wrapped', duration: 52000 },
  { name: 'toss', duration: 4300 },
  { name: 'rest', duration: 150000 },
]
const sleepMotionDuration = sleepBreathing.reduce((total, phase) => total + phase.duration, 0)

function sleepMotionAt(elapsed, still = false) {
  if (still || !Number.isFinite(elapsed)) return { name: 'rest', roll: 0, pull: 0 }
  const time = Math.max(0, elapsed)
  const direction = Math.floor(time / sleepMotionDuration) % 2 === 0 ? 1 : -1
  let offset = time % sleepMotionDuration
  for (const { name, duration } of sleepBreathing) {
    if (offset >= duration) {
      offset -= duration
      continue
    }
    const progress = offset / duration
    const moving = name === 'turn' || name === 'toss'
    const settled = (1 - Math.cos(progress * Math.PI)) / 2
    const roll = name === 'rest' ? 0 : name === 'wrapped' ? 1
      : name === 'turn' ? settled : 1 - settled + Math.sin(progress * Math.PI * 4) * Math.sin(progress * Math.PI)
    return {
      name,
      roll: direction * roll,
      pull: name === 'rest' ? 0 : name === 'wrapped' ? 1 : name === 'turn' ? settled : 1 - settled,
      until: moving ? Math.min(1000 / 24, duration - offset) : duration - offset,
    }
  }
}

function rotateSleepingSprite(ctx, roll) {
  ctx.translate(67 + roll * 5, 166 - Math.abs(roll) * 3)
  ctx.rotate(roll * 0.16)
  ctx.translate(-67, -166)
}

function canUseEverydayMotion(snapshot) {
  return snapshot?.sleep_phase === 'awake' && snapshot.activity?.status !== 'running'
}

function petFrameEnds(durations) {
  let elapsed = 0
  return durations.map(duration => elapsed += duration)
}

function petFrameAt(ends, elapsed, once) {
  const total = ends.at(-1)
  const time = once ? elapsed : elapsed % total
  const next = ends.findIndex(end => time < end)
  return next === -1 ? ends.length - 1 : next
}

function startPetPlayer(canvas, spriteUrl = (name) => `assets/makotsu/${name}`) {
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  const images = new Map()
  let selected
  let current
  let cursor = 0
  let timer
  let paint
  let startedAt
  let pausedAt
  let paused = true
  let props
  let transform
  let roomLayout = false
  let walkFoot
  let stageActive = false

  function load(name) {
    let image = images.get(name)
    if (image) images.delete(name)
    else {
      image = (async () => {
        const sprite = new Image()
        sprite.src = await spriteUrl(name)
        await sprite.decode()
        return sprite
      })().catch(() => null)
    }
    images.set(name, image)
    if (images.size > 7) images.delete(images.keys().next().value)
    return image
  }

  function draw() {
    if (stageActive) return
    const { sprite, clip, name, base } = current
    const [columns, rows] = clip.grid
    const frames = current.ends.length
    const index = (clip.first || 0) + (clip.reverse ? frames - cursor - 1 : cursor)
    const column = index % columns
    const row = Math.floor(index / columns)
    const x = Math.round(column * sprite.naturalWidth / columns)
    const y = clip.edges?.[row] ?? Math.round(row * sprite.naturalHeight / rows)
    const width = Math.round((column + 1) * sprite.naturalWidth / columns) - x
    const height = (clip.edges?.[row + 1] ?? Math.round((row + 1) * sprite.naturalHeight / rows)) - y
    if (clip === roomWalkClip && roomLayout) {
      ctx.clearRect(0, 0, canvas.width, canvas.height)
      const foot = { x:128+(walkFoot?.x||0), y:210.5+(walkFoot?.y||0) }
      paintRoomWalkFrame(ctx,sprite,roomWalkPlacement(cursor,foot,roomActorHeight/roomPoseRig.walk.stature))
      canvas.dataset.frame = String(cursor)
      return
    }
    const [keyWidth, keyHeight] = clip.originalSize || [width, height]
    const scale = (base.fill ?? 1) * Math.min(canvas.width / keyWidth, canvas.height / keyHeight)
    const drawnW = keyWidth * scale
    const drawnH = keyHeight * scale
    const left = (canvas.width - drawnW) / 2
    const top = 210.5 - (base.anchor ?? 210.5 / 256) * drawnH
    const pose = clip.poses?.[cursor] ?? cursor
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    ctx.save()
    if (roomLayout && !clip.roomPlacement) {
      const placement = roomPosePlacement(clip.roomPose ?? name, pose, keyWidth, keyHeight, base)
      ctx.translate(placement.x, placement.y)
      ctx.scale(placement.scale / scale, placement.scale / scale)
      ctx.translate(-left, -top)
    }
    ctx.save()
    if (transform) transform(ctx, pose)
    if (clip.originalSize) {
      ctx.drawImage(sprite, x, y, width, height, 0, 0, canvas.width, canvas.height)
    } else {
      ctx.drawImage(sprite, x, y, width, height, left, top, drawnW, drawnH)
    }
    ctx.restore()
    if (props) props(ctx, pose)
    ctx.restore()
    canvas.dataset.frame = String(cursor)
  }

  function stop() {
    clearTimeout(timer)
    cancelAnimationFrame(paint)
    timer = undefined
    paint = undefined
  }

  function schedule() {
    if (stageActive || paused || !current || current.still || current.controlled || timer !== undefined || paint !== undefined) return
    const { clip, ends } = current
    if (clip.once && cursor === ends.length - 1) return
    const elapsed = Math.max(0, performance.now() - startedAt)
    const local = clip.once ? elapsed : elapsed % ends.at(-1)
    const delay = Math.max(0, ends[cursor] - local - 12)
    timer = setTimeout(() => {
      timer = undefined
      paint = requestAnimationFrame(now => {
        paint = undefined
        const next = petFrameAt(ends, Math.max(0, now - startedAt), clip.once)
        if (next !== cursor) {
          cursor = next
          draw()
        }
        schedule()
      })
    }, delay)
  }

  function setFrame(frame, foot) {
    if (!current?.controlled) return
    const next = Math.min(frame, current.ends.length - 1)
    if (next < 0 || (cursor === next && !foot)) return
    cursor = next
    walkFoot = foot
    draw()
  }

  async function select(name, { restart = false, still = false, frame } = {}) {
    if (!ctx) return
    const controlled = Number.isInteger(frame)
    if (!restart && selected?.name === name && selected.still === still && selected.controlled === controlled) {
      if (controlled) setFrame(frame)
      return
    }
    const selection = { name, still, controlled }
    selected = selection
    stop()
    let active = petClips.has(name) || desktopFrameClips.has(name) ? name : 'idle'
    let base = active === 'walk' && roomLayout && controlled ? roomWalkClip
      : petClips.get(active) || desktopFrameClips.get(active)
    let clip = base === roomWalkClip || still ? base : smoothPetClips[active] || base
    let sprite = await load(clip.asset)
    if (!sprite && clip !== base) {
      clip = base
      sprite = await load(clip.asset)
    }
    if (!sprite && active !== 'idle') {
      active = 'idle'
      clip = base = petClips.get(active)
      sprite = await load(clip.asset)
    }
    if (selected !== selection) return
    stop()
    if (!sprite) return
    const durations = clip.frameDurations || Array(clip.frames).fill(clip.stepMs)
    const ends = petFrameEnds(durations)
    current = { sprite, clip, base, ends, still, name: active, controlled: controlled && active === name }
    walkFoot = undefined
    cursor = current.controlled ? Math.min(frame, ends.length - 1) : still ? clip.stillFrame ?? 0 : 0
    startedAt = performance.now()
    pausedAt = startedAt
    draw()
    if (!stageActive) canvas.dataset.clip = active
    canvas.hidden = false
    canvas.previousElementSibling.hidden = true
    schedule()
  }

  function setPaused(value) {
    if (paused === value) return
    paused = value
    if (paused) {
      pausedAt = performance.now()
      stop()
    } else {
      startedAt += performance.now() - pausedAt
      schedule()
    }
  }

  function setProps(drawProps, spriteTransform) {
    props = drawProps
    transform = spriteTransform
    if (current) draw()
  }

  function setRoomLayout(value) {
    roomLayout = value
  }

  function setStageActive(value) {
    if (stageActive === value) return
    stageActive = value
    stop()
    if (!value && current) {
      draw()
      canvas.dataset.clip = current.name
      schedule()
    }
  }

  function preload(...names) {
    for (const name of names) {
      const clip = smoothPetClips[name] || petClips.get(name) || desktopFrameClips.get(name)
      if (clip) void load(clip.asset)
    }
  }

  return { select, setFrame, setPaused, setProps, setRoomLayout, setStageActive, preload }
}

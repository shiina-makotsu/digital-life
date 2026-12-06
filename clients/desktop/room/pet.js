const firstEditionPet = 'Makotsu'

const activityClips = new Map([
  ['read', 'reading'], ['draft', 'writing'], ['craft', 'crafting'], ['use_computer', 'computer'],
  ['brew_tea', 'pouring'], ['boil_water', 'pouring'], ['cook', 'cooking'], ['prepare_noodles', 'cooking'],
  ['grind_coffee', 'cooking'], ['brew_coffee', 'pouring'], ['drink_coffee', 'drinking'],
  ['drink_tea', 'drinking'], ['drink_water', 'drinking'], ['eat_noodles', 'eating'], ['eat_meal', 'eating'],
  ['use_phone', 'phone'], ['clean', 'cleaning'], ['order_food', 'delivery'], ['bathroom', 'walk'], ['walk', 'walk'],
  ['assemble_model', 'crafting'], ['maintain_server', 'computer'], ['game', 'computer'],
  ['feed_cat', 'squat_down'], ['play_with_cat', 'crouched_rest'],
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
  eat_meal: 'bed_desk_eating', eat_noodles: 'bed_desk_eating',
  drink_water: 'bed_desk_drinking', drink_tea: 'bed_desk_drinking', drink_coffee: 'bed_desk_drinking',
  read: 'bed_desk_reading',
}

const petClips = new Map([
  ['idle', {
    asset: 'makotsu_idle_front.png', grid: [4, 2], first: 0, frames: 8,
    frameDurations: [1600, 500, 500, 700, 65, 85, 70, 580], fill: 0.66, anchor: 0.977,
  }],
  ['walk', {
    asset: 'makotsu_walk.png', grid: [4, 3], first: 0, frames: 12,
    stepMs: 90, fill: 1, anchor: 210.5 / 256,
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
    const duration = animation.once ? animation.frameDurations.reduce((total, ms) => total + ms, 0) : 9400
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
      until: moving ? Math.min(65, duration - offset) : duration - offset,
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

function startPetPlayer(canvas, spriteUrl = (name) => `assets/makotsu/${name}`) {
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  const images = new Map()
  let selected
  let current
  let cursor = 0
  let timer
  let paused = true
  let props
  let transform
  let roomLayout = false

  function load(name) {
    if (!images.has(name)) {
      images.set(name, (async () => {
        const sprite = new Image()
        sprite.src = await spriteUrl(name)
        await sprite.decode()
        return sprite
      })().catch(() => null))
    }
    return images.get(name)
  }

  function draw() {
    const { sprite, clip, name } = current
    const [columns, rows] = clip.grid
    const index = clip.first + (clip.reverse ? clip.frames - cursor - 1 : cursor)
    const column = index % columns
    const row = Math.floor(index / columns)
    const x = Math.round(column * sprite.naturalWidth / columns)
    const y = clip.edges?.[row] ?? Math.round(row * sprite.naturalHeight / rows)
    const width = Math.round((column + 1) * sprite.naturalWidth / columns) - x
    const height = (clip.edges?.[row + 1] ?? Math.round((row + 1) * sprite.naturalHeight / rows)) - y
    const scale = clip.fill * Math.min(canvas.width / width, canvas.height / height)
    const drawnW = width * scale
    const drawnH = height * scale
    const left = (canvas.width - drawnW) / 2
    const top = 210.5 - clip.anchor * drawnH
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    ctx.save()
    if (roomLayout) {
      const placement = roomPosePlacement(name, cursor, width, height, clip)
      ctx.translate(placement.x, placement.y)
      ctx.scale(placement.scale / scale, placement.scale / scale)
      ctx.translate(-left, -top)
    }
    ctx.save()
    if (transform) transform(ctx)
    ctx.drawImage(sprite, x, y, width, height, left, top, drawnW, drawnH)
    ctx.restore()
    if (props) props(ctx, cursor)
    ctx.restore()
    canvas.dataset.frame = String(cursor)
  }

  function stop() {
    clearTimeout(timer)
    timer = undefined
  }

  function schedule() {
    if (paused || !current || current.controlled || timer !== undefined) return
    if (current.clip.once && cursor === current.clip.frames - 1) return
    timer = setTimeout(() => {
      timer = undefined
      cursor = (cursor + 1) % current.clip.frames
      draw()
      schedule()
    }, current.clip.frameDurations?.[cursor] ?? current.clip.stepMs)
  }

  function setFrame(frame) {
    if (!current?.controlled || cursor === frame || frame < 0 || frame >= current.clip.frames) return
    cursor = frame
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
    let active = petClips.has(name) ? name : 'idle'
    let clip = petClips.get(active)
    let sprite = await load(clip.asset)
    if (!sprite && active !== 'idle') {
      active = 'idle'
      clip = petClips.get(active)
      sprite = await load(clip.asset)
    }
    if (selected !== selection) return
    stop()
    if (!sprite) return
    current = { sprite, clip, name: active, controlled: controlled && active === name }
    cursor = current.controlled ? Math.min(frame, clip.frames - 1) : still ? clip.stillFrame ?? 0 : 0
    draw()
    canvas.dataset.clip = active
    canvas.hidden = false
    canvas.previousElementSibling.hidden = true
    schedule()
  }

  function setPaused(value) {
    if (paused === value) return
    paused = value
    if (paused) stop()
    else schedule()
  }

  function setProps(drawProps, spriteTransform) {
    props = drawProps
    transform = spriteTransform
    if (current) draw()
  }

  function setRoomLayout(value) {
    roomLayout = value
  }

  function preload(...names) {
    for (const name of names) void load(petClips.get(name).asset)
  }

  return { select, setFrame, setPaused, setProps, setRoomLayout, preload }
}

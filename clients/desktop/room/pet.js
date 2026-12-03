const firstEditionPet = 'Makotsu'

const activityClips = new Map([
  ['read', 'reading'], ['draft', 'writing'], ['craft', 'crafting'], ['use_computer', 'computer'],
  ['brew_tea', 'pouring'], ['boil_water', 'pouring'], ['cook', 'cooking'], ['prepare_noodles', 'cooking'],
  ['drink_tea', 'drinking'], ['eat_noodles', 'eating'], ['eat_meal', 'eating'],
  ['use_phone', 'phone'], ['clean', 'cleaning'], ['order_food', 'delivery'], ['bathroom', 'walk'],
])

const atlasRows = {
  desk: ['reading', 'writing', 'crafting', 'computer'],
  kitchen: ['pouring', 'cooking', 'drinking', 'eating'],
  rest: ['sleeping', 'phone', 'cleaning', 'delivery'],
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
])
for (const [sheet, names] of Object.entries(atlasRows)) {
  names.forEach((name, row) => petClips.set(name, {
    asset: `${sheet}.png`, grid: [4, 4], first: row * 4, frames: 4,
    stepMs: name === 'sleeping' ? 380 : 190, fill: name === 'sleeping' ? 0.66 : 0.75, anchor: 0.96,
  }))
}

function petClipFor(snapshot) {
  if (['sleeping', 'forced_sleep'].includes(snapshot?.sleep_phase)) return 'sleeping'
  if (snapshot?.activity?.status === 'running') return activityClips.get(snapshot.activity.kind) || 'idle'
  return 'idle'
}

function startPetPlayer(canvas) {
  const ctx = canvas.getContext('2d')
  const images = new Map()
  let selected
  let current
  let cursor = 0
  let timer
  let paused = true

  function load(name) {
    if (!images.has(name)) {
      const sprite = new Image()
      sprite.src = `assets/makotsu/${name}`
      images.set(name, sprite.decode().then(() => sprite).catch(() => null))
    }
    return images.get(name)
  }

  function draw() {
    const { sprite, clip } = current
    const [columns, rows] = clip.grid
    const index = clip.first + cursor
    const column = index % columns
    const row = Math.floor(index / columns)
    const x = Math.round(column * sprite.naturalWidth / columns)
    const y = Math.round(row * sprite.naturalHeight / rows)
    const width = Math.round((column + 1) * sprite.naturalWidth / columns) - x
    const height = Math.round((row + 1) * sprite.naturalHeight / rows) - y
    const scale = clip.fill * Math.min(canvas.width / width, canvas.height / height)
    const drawnW = width * scale
    const drawnH = height * scale
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    ctx.drawImage(sprite, x, y, width, height,
      (canvas.width - drawnW) / 2, 210.5 - clip.anchor * drawnH, drawnW, drawnH)
    canvas.dataset.frame = String(cursor)
  }

  function stop() {
    clearTimeout(timer)
    timer = undefined
  }

  function schedule() {
    if (paused || !current || timer !== undefined) return
    timer = setTimeout(() => {
      timer = undefined
      cursor = (cursor + 1) % current.clip.frames
      draw()
      schedule()
    }, current.clip.frameDurations?.[cursor] ?? current.clip.stepMs)
  }

  async function select(name) {
    if (!ctx || selected === name) return
    selected = name
    stop()
    let active = petClips.has(name) ? name : 'idle'
    let clip = petClips.get(active)
    let sprite = await load(clip.asset)
    if (!sprite && active !== 'idle') {
      active = 'idle'
      clip = petClips.get(active)
      sprite = await load(clip.asset)
    }
    if (selected !== name) return
    stop()
    if (!sprite) return
    current = { sprite, clip }
    cursor = 0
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

  return { select, setPaused }
}

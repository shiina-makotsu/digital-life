/* 内置房间的各个机位有自己的画面与家具落点，导入场景沿用用户设置的落点。 */
const sceneImage = document.getElementById('scene-image')
const sceneAvatar = document.getElementById('pet-avatar')
const sceneView = document.querySelector('.view')
const sceneRoot = document.documentElement
const sceneViewport = document.getElementById('scene-viewport')
const sceneMonitors = document.getElementById('scene-monitors')
const sceneScreen = document.getElementById('scene-screen')
const bedContact = document.getElementById('bed-contact')
const footContact = document.getElementById('foot-contact')
const roomSet = startRoomSet(document.getElementById('room-set'))
const overview = document.getElementById('scene-overview')
const overviewImage = document.getElementById('scene-overview-image')
const overviewMonitors = document.getElementById('scene-overview-monitors')
const overviewMarker = document.getElementById('scene-overview-marker')
const overviewLabel = document.getElementById('scene-camera-label')
const bedroomDimensions = objectSceneSize
const bedroomPeriods = new Set(['dawn', 'day', 'dusk', 'night'])
const bedPoses = new Map([
  ['bed_sleep', {
    full: { x: 75.8, y: 53.5, angle: 14 },
    bed: { x: 43, y: 60.7, angle: 3 },
  }],
  ['bed_phone', {
    full: { x: 75.8, y: 53.2, angle: 11 },
    bed: { x: 44, y: 62, angle: 2 },
  }],
])
const cameraSpots = {
  desk: { x: 53.5, y: 86.5 },
  washroom: { x: bathroomMounts.station.x / bedroomDimensions.width * 100,
    y: bathroomMounts.station.y / bedroomDimensions.height * 100 },
}
let quiltOpen = 0
let layeredClock = 0
let seatRequested = false
let sceneLayout = null
let sceneImageReady
let requestedImage
let sceneMovement
let preferOverview = false
let quiltMotion = null
const bedroomImages = new Map()

function activeCamera() {
  if (!sceneLayout?.bedroom) return 'full'
  if (sceneMovement?.camera) return sceneMovement.camera
  if (seatRequested && !sceneMovement) return 'desk'
  if (sceneMovement) return 'full'
  const camera = sceneLayout.bathroom ? 'washroom' : sceneLayout.bedroom.camera
  return preferOverview && camera !== 'washroom' ? 'full' : camera
}

function imageBounds() {
  const { width: viewWidth, height: viewHeight } = sceneView.getBoundingClientRect()
  const { dimensions } = sceneLayout
  const ratio = dimensions.width / dimensions.height
  const width = Math.min(viewWidth, viewHeight * ratio)
  const height = width / ratio
  return { width, height, left: (viewWidth - width) / 2, top: (viewHeight - height) / 2 }
}

function point(anchor, bounds) {
  return {
    left: bounds.left + bounds.width * anchor.x / 100 + 'px',
    top: bounds.top + bounds.height * anchor.y / 100 + 'px',
  }
}

function bedroomSpot(layout) {
  if (layout === sceneLayout && seatRequested) return 'desk'
  if (usesBathroom(layout)) return 'door'
  if (layout.bedroom.camera === 'desk' && layout.anchor === 'counter') return 'desk'
  return layout.anchor
}

function usesBathroom(layout) {
  return layout.bathroom || layout.bedroom.camera === 'washroom'
}

function setRoomSeat(value, onMotion, onActorFrame) {
  if (!sceneLayout?.bedroom || !sceneLayout.animate || seatRequested === value) return
  const previous = { ...sceneLayout, anchor: seatRequested ? 'desk' : sceneLayout.anchor }
  seatRequested = value
  if (sceneMovement) return
  if (bedroomSpot(previous) !== bedroomSpot(sceneLayout)) void travelBedroom(previous, onMotion, onActorFrame)
  else void updateSceneCamera()
}

function sceneMotionClip() {
  return sceneMovement?.clip
}

function sceneMotionFrame() {
  return sceneMovement?.actorFrame
}

function currentBedPose(camera) {
  if (sceneMovement) return null
  return sceneLayout?.bedPose?.[camera]
}

function publishRoomSet({ restart = false } = {}) {
  if (!sceneLayout?.bedroom) return roomSet.show(null)
  const camera = activeCamera()
  const now = performance.now()
  const activity = sceneLayout.snapshot?.activity
  const activityAge = Number.isFinite(activity?.started_at)
    ? Math.max(0, Date.parse(sceneLayout.snapshot.world_time) - activity.started_at)
    : 0
  roomSet.show({
    camera, snapshot: sceneLayout.snapshot, activityAge: restart ? 0 : activityAge,
    motion: sceneMovement, bedPose: currentBedPose(camera), quilt: quiltMotion, quiltOpen,
    sleepOutfit: sceneLayout.sleepOutfit,
    anchor: roomSceneAnchor(camera),
    paused: !sceneLayout.animate, loaded: sceneRoot.dataset.sceneLoading !== 'true' && !sceneImage.hidden,
    sampledAt: layeredClock || now, restart, previewSeat: seatRequested,
  })
}

function drawBedCover(motion = quiltMotion) {
  quiltMotion = motion
  publishRoomSet()
}

function updateDeskScreen(bedroom, activity) {
  const powered = Boolean(bedroom?.computer_on)
  sceneMonitors.hidden = overviewMonitors.hidden = sceneScreen.hidden = !powered
  if (!powered) return
  const game = activity?.game
  const title = document.createElement('strong')
  title.textContent = game ? '内置游戏' : activity?.kind === 'maintain_server' ? '服务器管理' : '项目笔记'
  if (!game) {
    const lines = document.createElement('small')
    lines.textContent = activity?.kind === 'maintain_server' ? '运行状态' : '项目资料'
    sceneScreen.replaceChildren(title, lines)
    return
  }
  const lanes = document.createElement('ol')
  for (let index = 0; index < 3; index++) {
    const lane = document.createElement('li')
    lane.dataset.mark = index === game.lane ? 'player' : index === game.blocked_lane ? 'blocked' : ''
    lanes.append(lane)
  }
  const frame = document.createElement('small')
  frame.textContent = String(game.frame)
  sceneScreen.replaceChildren(title, lanes, frame)
}

function placeActor(anchor, bounds) {
  Object.assign(sceneAvatar.style, point(anchor, bounds))
  sceneAvatar.style.setProperty('--bed-angle', `${anchor.angle || 0}deg`)
  const grounded = activeCamera() === 'washroom' || sceneMovement?.clip === 'walk'
    || ['bed_pushing', 'bed_upright'].includes(sceneMovement?.clip)
  footContact.hidden = !grounded
  if (grounded) {
    footContact.style.left = anchor.x + '%'
    footContact.style.top = anchor.y + '%'
  }
}

function roomSceneAnchor(camera) {
  const { anchors, bedroom } = sceneLayout
  const fullAnchor = anchors[sceneLayout.anchor] || anchors.center
  return sceneMovement?.point || cameraSpots[camera] || (sceneLayout.bathroom ? bedroomFloor.door
    : bedroom && sceneLayout.anchor === 'desk'
      ? { x: fullAnchor.x, y: fullAnchor.y + (bedroom.computer_on ? -7 : 1) }
      : fullAnchor)
}

function placeSceneAvatar() {
  if (!sceneLayout) return
  const camera = activeCamera()
  const bounds = imageBounds()
  const { anchors, sprite_scale: scale, bedroom } = sceneLayout
  const viewport = {
    width: bounds.width + 'px', height: bounds.height + 'px',
    left: bounds.left + 'px', top: bounds.top + 'px',
  }
  Object.assign(sceneViewport.style, viewport)
  const bedPose = currentBedPose(camera)
  const fullAnchor = anchors[sceneLayout.anchor] || anchors.center
  const anchor = bedPose || roomSceneAnchor(camera)
  placeActor(anchor, bounds)
  const width = bedroom ? roomAvatarWidth(bounds.height) : Math.min(bounds.width * scale / 100, bounds.height * 0.9)
  sceneAvatar.style.width = (bedroom ? roomAvatarWidth(bounds.height, camera,
    anchor.y * bedroomDimensions.height / 100 + (bedPose ? 185 : 0),
    anchor.x * bedroomDimensions.width / 100) : width) + 'px'
  sceneRoot.dataset.bedPose = String(Boolean(bedPose))
  sceneRoot.dataset.sceneMotion = sceneMovement?.clip || ''
  sceneRoot.dataset.camera = camera
  bedContact.hidden = !bedPose
  overview.hidden = !bedroom || camera === 'washroom' || (camera === 'full' && !preferOverview)
  overviewLabel.textContent = preferOverview ? '跟随角色' : '全景'
  overview.setAttribute('aria-pressed', String(preferOverview))
  const marker = sceneMovement?.point || sceneLayout.bedPose?.full || fullAnchor
  overviewMarker.style.left = marker.x + '%'
  overviewMarker.style.top = marker.y + '%'
}

function preloadImage(url, builtin) {
  if (builtin && bedroomImages.has(url)) return bedroomImages.get(url)
  const image = new Image()
  image.src = url
  const loaded = image.decode().catch(error => {
    if (builtin) bedroomImages.delete(url)
    throw error
  })
  if (builtin) bedroomImages.set(url, loaded)
  return loaded
}

function updateSceneCamera() {
  if (!sceneLayout) return Promise.resolve(false)
  const camera = activeCamera()
  const { bedroom, lighting, imageUrl, name } = sceneLayout
  const full = 'assets/objects/full-plate.webp'
  const url = bedroom ? `assets/objects/${roomPlates[camera]}.webp` : imageUrl
  document.getElementById('room-title').textContent = camera === 'washroom' ? 'Makotsu 的盥洗间' : name
  sceneView.style.setProperty('--scene-brightness', String(bedroom ? bedroom.brightness / 100 : 1))
  sceneRoot.dataset.bedroomLight = lighting
  if (bedroom) {
    if (overviewImage.getAttribute('src') !== full) overviewImage.src = full
    void preloadImage(full, true).catch(() => {})
  }
  placeSceneAvatar()
  if (!url) return Promise.resolve(false)
  if (requestedImage !== url || !sceneImageReady) {
    requestedImage = url
    sceneRoot.dataset.sceneLoading = 'true'
    publishRoomSet()
    const layers = bedroom ? roomSet.ready(camera) : Promise.resolve()
    sceneImageReady = Promise.all([preloadImage(url, Boolean(bedroom)), layers]).then(async () => {
      if (requestedImage !== url) return false
      sceneImage.src = url
      await sceneImage.decode()
      if (requestedImage !== url) return false
      sceneImage.hidden = false
      sceneRoot.dataset.sceneLoading = 'false'
      drawBedCover()
      return true
    }).catch(() => {
      if (requestedImage === url) sceneImageReady = undefined
      return false
    })
  }
  drawBedCover()
  return sceneImageReady
}

new ResizeObserver(placeSceneAvatar).observe(sceneView)
overview.addEventListener('click', () => {
  preferOverview = !preferOverview
  void updateSceneCamera()
})

function stopSceneMovement() {
  const previous = sceneMovement
  sceneMovement = undefined
  previous?.animation?.cancel()
}

function completeSceneMovement(motion) {
  if (sceneMovement !== motion) return
  sceneMovement = undefined
  void updateSceneCamera().then(() => publishRoomSet({ restart: true }))
  motion.onMotion()
}

function animateScene(motion, duration, draw) {
  return new Promise(resolve => {
    let previousTick
    let elapsed = 0
    let request
    function tick(now) {
      // A stalled render may skip drawings within a pose. Keep a delayed
      // character from jumping past a support point or changing rooms.
      elapsed += Math.min(now - (previousTick ?? now), roomStepDuration / 4)
      previousTick = now
      if (elapsed >= duration) {
        motion.animation = null
        resolve()
      } else {
        draw(elapsed)
        request = requestAnimationFrame(tick)
      }
    }
    motion.animation = { cancel: () => { cancelAnimationFrame(request); resolve() } }
    request = requestAnimationFrame(tick)
  })
}

async function walkPoints(motion, points) {
  const plan = planRoomWalk(motion.point, points, bedroomDimensions.height / bedroomDimensions.width, activeCamera())
  if (!plan.steps) return
  motion.clip = 'walk'
  motion.puppet = null
  const firstStep = motion.steps || 0
  const direction = motion.direction || 1
  const first = sampleRoomWalk(plan, 0, direction, firstStep)
  motion.actorFrame = first.frame
  motion.walk = roomWalkActor(first)
  motion.displayedStep = first.step
  motion.point = first.point
  motion.direction = first.direction
  sceneAvatar.style.setProperty('--walk-facing', String(first.direction))
  await updateSceneCamera()
  if (sceneMovement !== motion) return
  await motion.onMotion()
  if (sceneMovement !== motion) return
  await animateScene(motion, plan.steps * roomStepDuration, elapsed => {
    const sample = sampleRoomWalk(plan, elapsed, direction, firstStep)
    motion.point = sample.point
    motion.direction = sample.direction
    motion.displayedStep = sample.step
    motion.actorFrame = sample.frame
    motion.walk = roomWalkActor(sample)
    sceneAvatar.style.setProperty('--walk-facing', String(sample.direction))
    const bounds = imageBounds()
    placeActor(sample.point, bounds)
    const width = roomAvatarWidth(bounds.height,activeCamera(),sample.point.y*bedroomDimensions.height/100,
      sample.point.x*bedroomDimensions.width/100)
    sceneAvatar.style.width = width + 'px'
    const units = 256 / width
    const foot = {
      x: (sample.support.x - sample.point.x) * bounds.width * units * sample.direction / 100,
      y: (sample.support.y - sample.point.y) * bounds.height * units / 100,
    }
    motion.onActorFrame(sample.frame, foot)
    publishRoomSet()
  })
  if (sceneMovement !== motion) return
  motion.walk = roomWalkActor(sampleRoomWalk(plan,plan.steps*roomStepDuration,direction,firstStep))
  motion.point = plan.end
  motion.steps = firstStep + plan.steps
}

const bathThreshold = { x: 99.1, y: 97.2 }
const bathDoorSpot = { x: 86.2, y: 93.6 }
const bedroomThreshold = { x: 25, y: 102.7 }

async function driveBathroomDoor(motion, opening) {
  if (sceneMovement !== motion) return
  motion.camera = 'washroom'
  motion.clip = 'idle'
  motion.actorFrame = undefined
  const foot = objectPoint(motion.point.x * bedroomDimensions.width / 100,
    motion.point.y * bedroomDimensions.height / 100)
  const feet=motion.walk?.walk.feet.map(({ground})=>ground)
  const pose = p => {
    motion.puppet = bathroomDoorAction(foot,opening,p,feet)
    motion.door = motion.puppet.door
    publishRoomSet()
  }
  pose(0)
  await updateSceneCamera()
  if (sceneMovement !== motion) return
  await motion.onMotion()
  if (sceneMovement !== motion) return
  await animateScene(motion,1280,elapsed=>pose(elapsed/1280))
  if (sceneMovement === motion) pose(1)
}

async function passRoomDoor(motion, entering) {
  // The hallway is off camera in the bedroom. Only the bathroom angle sees its door.
  if (!entering) {
    await driveBathroomDoor(motion,true)
    if (sceneMovement !== motion) return
    motion.threshold = true
  }
  await walkPoints(motion,[entering ? bedroomThreshold : bathThreshold])
  if (sceneMovement !== motion) return
  motion.camera = entering ? 'washroom' : 'full'
  motion.direction = entering ? -1 : 1
  motion.point = entering ? bathThreshold : bedroomThreshold
  motion.threshold = entering
  motion.door = entering ? {open:1,latch:0} : null
  await walkPoints(motion,[entering ? bathDoorSpot : bedroomFloor.door])
  if (sceneMovement !== motion) return
  motion.threshold = false
  if (entering) {
    await driveBathroomDoor(motion,false)
    if (sceneMovement !== motion) return
    await walkPoints(motion,[{x:78,y:93.3},{x:62,y:92},cameraSpots.washroom])
  }
  motion.camera = entering ? 'washroom' : null
}

async function travelBedroom(previous, onMotion, onActorFrame, origin) {
  let spot = bedroomSpot(previous)
  const motion = { clip: 'walk', point: origin || bedroomFloor[spot], onMotion, onActorFrame,
    outfit:previous.bedPose ? previous.sleepOutfit : 'coat' }
  const previousObjectPoint = roomSet.actorPoint
  sceneMovement = motion
  if (usesBathroom(previous) && !usesBathroom(sceneLayout)) {
    motion.camera = 'washroom'
    motion.point = previousObjectPoint ? {
      x: previousObjectPoint.x/bedroomDimensions.width*100, y: previousObjectPoint.y/bedroomDimensions.height*100,
    } : cameraSpots.washroom
    await walkPoints(motion,[{x:77,y:92},bathDoorSpot])
    if (sceneMovement !== motion) return
    await passRoomDoor(motion,false)
    if (sceneMovement !== motion) return
  }
  if (previous.bedPose && !sceneLayout.bedPose && !usesBathroom(previous)) {
    const slept = previous.bedroom.pose !== 'bed_phone'
    const bedding = quiltMotion
    motion.camera = 'bed'
    motion.clip = 'bed_raise'
    motion.puppet = bedExitAction(0,motion.outfit,slept,bedding)
    await updateSceneCamera()
    if (sceneMovement !== motion) return
    await onMotion()
    if (sceneMovement !== motion) return
    await animateScene(motion, bedExitDuration, elapsed => {
      motion.puppet = bedExitAction(elapsed,motion.outfit,slept,bedding)
      publishRoomSet()
    })
    if (sceneMovement !== motion) return
    quiltOpen = 1
    motion.puppet = null
    motion.camera = null
  }
  if (origin) await walkPoints(motion, [bedroomFloor[spot]])
  while (sceneMovement === motion) {
    const outfit = sceneLayout.bedPose ? sceneLayout.sleepOutfit : 'coat'
    const destination = bedroomSpot(sceneLayout)
    if (motion.outfit !== outfit) {
      await walkPoints(motion,bedroomPath(spot,'wardrobe'))
      if (sceneMovement !== motion) return
      spot = 'wardrobe'
      const before = motion.outfit
      motion.clip = 'wardrobe'
      motion.actorFrame = undefined
      motion.puppet = dressingAction(0,before,outfit)
      await onMotion()
      if (sceneMovement !== motion) return
      await animateScene(motion,wardrobeDuration(before,outfit),elapsed=>{
        motion.puppet = dressingAction(elapsed,before,outfit)
        publishRoomSet()
      })
      if (sceneMovement !== motion) return
      motion.outfit = outfit
      motion.puppet = null
      continue
    }
    if (spot === destination) break
    await walkPoints(motion, bedroomPath(spot, destination))
    spot = destination
  }
  if (sceneMovement === motion && !usesBathroom(previous) && usesBathroom(sceneLayout)) {
    await passRoomDoor(motion,true)
  }
  if (sceneMovement === motion && !previous.bedPose && sceneLayout.bedPose) {
    const sleeping = sceneLayout.bedroom.pose === 'bed_sleep'
    motion.camera = 'bed'
    motion.clip = 'bed_lower'
    motion.actorFrame = undefined
    motion.puppet = bedExitAction(bedExitDuration,motion.outfit,sleeping)
    await updateSceneCamera()
    if (sceneMovement !== motion) return
    await onMotion()
    if (sceneMovement !== motion) return
    await animateScene(motion,bedExitDuration,elapsed=>{
      motion.puppet = bedExitAction(bedExitDuration-elapsed,motion.outfit,sleeping)
      publishRoomSet()
    })
  }
  completeSceneMovement(motion)
}

function strollBedroom(onMotion, onActorFrame) {
  if (!sceneLayout?.bedroom || sceneMovement || activeCamera() !== 'full'
    || bedroomSpot(sceneLayout) !== 'center') return false
  const motion = { clip: 'walk', point: bedroomFloor.center, onMotion, onActorFrame, ambient: true }
  sceneMovement = motion
  void walkPoints(motion, [
    { x: 43.5, y: 69 }, bedroomFloor.window, { x: 62, y: 72 }, { x: 59, y: 79 }, bedroomFloor.center,
  ]).then(() => completeSceneMovement(motion))
  return true
}

function drawScene(value, { animate = false, onMotion = () => {}, onActorFrame = () => {} } = {}) {
  const snapshot = value?.snapshot
  const scene = snapshot?.scene
  const visible = ['room', 'wallpaper'].includes(sceneRoot.dataset.surface)
  const bedroom = visible && scene?.scene_id === 'room' && scene.asset === null
    ? scene.bedroom || {
      period: snapshot?.world_period === 'night' ? 'night' : 'day',
      brightness: 100, lamp_on: false, computer_on: false, anchor: 'center', camera: 'full',
    } : null
  const skin = !visible || scene === null ? 'none' : scene?.asset || bedroom ? 'image'
    : scene?.scene_id === 'corridor' ? 'corridor' : 'room'
  sceneRoot.dataset.skin = skin
  sceneRoot.dataset.bedroom = String(Boolean(bedroom))
  if (skin !== 'image') {
    stopSceneMovement()
    sceneLayout = null
    preferOverview = false
    sceneViewport.hidden = bedContact.hidden = overview.hidden = true
    roomSet.show(null)
    seatRequested = false
    footContact.hidden = true
    for (const key of ['bedPose', 'sceneMotion', 'sceneLoading', 'camera']) delete sceneRoot.dataset[key]
    sceneView.style.removeProperty('--scene-brightness')
    sceneImage.hidden = true
    sceneImage.removeAttribute('src')
    overviewImage.removeAttribute('src')
    requestedImage = sceneImageReady = undefined
    for (const property of ['left', 'top', 'width']) sceneAvatar.style.removeProperty(property)
    if (visible) document.getElementById('room-title').textContent = scene?.name || '角色活动'
    return Promise.resolve(true)
  }

  const previous = sceneLayout
  layeredClock = performance.now()
  const digest = scene.asset?.digest
  const inline = value.scene_image || ''
  const period = bedroom && bedroomPeriods.has(bedroom.period) ? bedroom.period : 'day'
  const lighting = period === 'night' && bedroom?.lamp_on ? 'night-lamp' : period
  const imageUrl = /^data:image\/(?:webp|png|jpeg);base64,/.test(inline) ? inline
    : location.origin !== 'null' && /^[a-f0-9]{64}$/.test(digest)
      ? '/v1/characters/' + encodeURIComponent(snapshot.character_id) + '/life/scene-assets/' + digest : ''
  const bathroom = Boolean(bedroom && snapshot.activity?.kind === 'bathroom' && snapshot.activity.status === 'running')
  sceneLayout = {
    ...scene, bedroom, dimensions: bedroom ? bedroomDimensions : scene.asset, lighting, imageUrl, bathroom, snapshot, animate,
    anchor: bedroom?.anchor || sceneRoot.dataset.place || 'center',
    bedPose: !bathroom && bedroom?.anchor === 'rest' ? bedPoses.get(bedroom.pose) : null,
  }
  sceneLayout.sleepOutfit = sceneLayout.bedPose && previous?.bedPose
    ? previous.sleepOutfit : bedroom?.sleep_outfit || 'pajamas'
  const sameBedroom = bedroom && previous?.bedroom && previous.revision === scene.revision
  if (bedroom?.pose === 'bed_sleep') quiltOpen = 0
  if (!sameBedroom || !animate) {
    stopSceneMovement()
    seatRequested = false
  }
  if (animate && sameBedroom) {
    const changedSpot = bedroomSpot(previous) !== bedroomSpot(sceneLayout)
      || usesBathroom(previous) !== usesBathroom(sceneLayout)
      || Boolean(previous.bedPose) !== Boolean(sceneLayout.bedPose)
    const interrupted = sceneMovement?.ambient && (changedSpot || snapshot?.activity?.status === 'running')
    const origin = interrupted ? sceneMovement.point : undefined
    if (interrupted) stopSceneMovement()
    if (!sceneMovement && (changedSpot || interrupted)) void travelBedroom(previous, onMotion, onActorFrame, origin)
  }
  sceneViewport.hidden = false
  updateDeskScreen(bedroom, snapshot.activity)
  return updateSceneCamera()
}

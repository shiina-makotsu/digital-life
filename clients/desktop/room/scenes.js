/* 内置房间的各个机位有自己的画面与家具落点，导入场景沿用用户设置的落点。 */
const sceneImage = document.getElementById('scene-image')
const sceneAvatar = document.getElementById('pet-avatar')
const sceneView = document.querySelector('.view')
const sceneRoot = document.documentElement
const sceneViewport = document.getElementById('scene-viewport')
const scenePlane = document.getElementById('scene-plane')
const sceneMonitors = document.getElementById('scene-monitors')
const sceneScreen = document.getElementById('scene-screen')
const bedroomFixtures = document.getElementById('bedroom-fixtures')
const bedContact = document.getElementById('bed-contact')
const bedCoverViewport = document.getElementById('bed-cover-viewport')
const bedCover = document.getElementById('bed-cover')
const bedFabric = bedCover.getContext('2d')
const washWater = document.getElementById('wash-water')
const overview = document.getElementById('scene-overview')
const overviewImage = document.getElementById('scene-overview-image')
const overviewMonitors = document.getElementById('scene-overview-monitors')
const overviewMarker = document.getElementById('scene-overview-marker')
const overviewLabel = document.getElementById('scene-camera-label')
const bedroomDimensions = { width: 1672, height: 941 }
const bedroomPeriods = new Set(['dawn', 'day', 'dusk', 'night'])
const cameraImages = { bed: 'bedside', desk: 'desk', washroom: 'washroom' }
const bedPoses = new Map([
  ['bed_sleep', {
    full: { x: 74.5, y: 50.8, scale: 15.2, angle: 14 },
    bed: { x: 43, y: 62.2, scale: 30, angle: 3 },
  }],
  ['bed_phone', {
    full: { x: 74.9, y: 50.2, scale: 14, angle: 11 },
    bed: { x: 44, y: 63, scale: 28, angle: 2 },
  }],
])
const cameraSpots = {
  desk: { x: 60.8, y: 70.3, scale: 37 },
  washroom: { x: 46.5, y: 91, scale: 35 },
}
// 每个折边控制点依次记录图上的横坐标、折边高度、隆起和卷被幅度。
const quilts = {
  full: {
    x: 1148, y: 408, bottom: 582,
    ridge: [
      [1148, 483, 0, 0], [1164, 467, 0, 0], [1190, 460, 4, 0],
      [1211, 458, 8, 3], [1230, 457, 15, 10], [1251, 455, 27, 13],
      [1277, 453, 27, 12], [1300, 451, 22, 9], [1325, 449, 15, 5],
      [1354, 447, 5, 2], [1380, 447, 0, 0], [1489, 445, 0, 0],
    ],
  },
  bed: {
    x: 435, y: 426, bottom: 725,
    ridge: [
      [435, 635, 0, 0], [485, 601, 0, 0], [550, 575, 0, 0],
      [617, 563, 15, 4], [690, 547, 48, 24], [775, 536, 55, 28],
      [870, 530, 48, 20], [960, 526, 30, 10], [1045, 523, 14, 3],
      [1130, 521, 3, 0], [1215, 520, 0, 0], [1335, 520, 0, 0],
    ],
  },
}
let sceneLayout = null
let sceneImageReady
let requestedImage
let sceneMovement
let preferOverview = false
let quiltMotion = null
const bedroomImages = new Map()

function activeCamera() {
  if (!sceneLayout?.bedroom) return 'full'
  if (sceneMovement?.frame) return preferOverview ? 'full' : 'bed'
  if (sceneMovement) return 'full'
  const camera = sceneLayout.bedroom.camera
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
  return layout.bathroom || layout.bedroom.camera === 'washroom' ? 'door' : layout.anchor
}

function sceneCaption() {
  return sceneMovement?.frame?.label
    || (sceneMovement && sceneLayout?.bedroom?.camera === 'washroom' ? '走向洗漱台' : '')
}

function sceneMotionClip() {
  return sceneMovement?.clip
}

function currentBedPose(camera) {
  if (sceneMovement?.frame) return sceneMovement.frame[camera]
  if (sceneMovement) return null
  return sceneLayout?.bedPose?.[camera]
}

function drawBedCover(motion = quiltMotion) {
  quiltMotion = motion
  const camera = activeCamera()
  const quilt = quilts[camera]
  const cover = sceneMovement?.frame ? sceneMovement.frame.cover : motion
  bedCoverViewport.hidden = !cover || !currentBedPose(camera) || !quilt || sceneImage.hidden
    || sceneRoot.dataset.sceneLoading === 'true'
  if (bedCoverViewport.hidden || !bedFabric) return
  bedFabric.clearRect(0, 0, bedCover.width, bedCover.height)
  const { ridge } = quilt
  for (let i = 1; i < ridge.length; i++) {
    const [left, top, lift, gather] = ridge[i - 1]
    const [right, nextTop, nextLift, nextGather] = ridge[i]
    for (let x = left; x < right; x += 2) {
      const stripe = Math.min(2, right - x)
      const t = (x - left) / (right - left)
      const source = Math.round(top + (nextTop - top) * t)
      const fold = (lift + (nextLift - lift) * t) * (cover.lift ?? 1)
        + (gather + (nextGather - gather) * t) * cover.pull
      const ripple = Math.sin((x - quilt.x) / 27) * cover.roll * fold * 0.08
      const dest = Math.round(source - fold - ripple)
      const height = quilt.bottom - source
      // 使用当前机位的被面，底边与原图上的织物连在一起。
      bedFabric.drawImage(sceneImage, x, source, stripe, height,
        x - quilt.x, dest - quilt.y, stripe, quilt.bottom - dest)
      if (fold > 0) {
        bedFabric.fillStyle = `rgb(32 20 40 / ${Math.min(fold / 180, 0.21)})`
        bedFabric.fillRect(x - quilt.x, dest - quilt.y, stripe, 2)
      }
    }
  }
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
  Object.assign(bedCoverViewport.style, viewport)
  const bedPose = currentBedPose(camera)
  const fullAnchor = anchors[sceneLayout.anchor] || anchors.center
  const deskOffset = bedroom?.computer_on ? -5.6 : 3.6
  const anchor = bedPose || sceneMovement?.point || cameraSpots[camera]
    || (sceneLayout.bathroom ? bedroomFloor.door
      : bedroom && sceneLayout.anchor === 'desk' ? { x: fullAnchor.x, y: fullAnchor.y + deskOffset } : fullAnchor)
  const avatarScale = anchor.scale || (sceneMovement ? 19 + (anchor.y - 74) * 0.15 : scale)
  Object.assign(sceneAvatar.style, point(anchor, bounds), {
    width: Math.min(bounds.width * avatarScale / 100, bounds.height * 0.9) + 'px',
  })
  sceneAvatar.style.setProperty('--bed-angle', `${bedPose?.angle || 0}deg`)
  sceneRoot.dataset.bedPose = String(Boolean(bedPose))
  sceneRoot.dataset.sceneMotion = sceneMovement?.clip || ''
  sceneRoot.dataset.camera = camera
  bedContact.hidden = !bedPose || Boolean(sceneMovement?.frame && !sceneMovement.frame.cover)
  const quilt = quilts[camera]
  if (quilt) {
    const width = quilt.ridge.at(-1)[0] - quilt.x
    const height = quilt.bottom - quilt.y
    if (bedCover.width !== width) bedCover.width = width
    if (bedCover.height !== height) bedCover.height = height
    Object.assign(bedCover.style, {
      left: quilt.x / bedroomDimensions.width * bounds.width + 'px',
      top: quilt.y / bedroomDimensions.height * bounds.height + 'px',
      width: width / bedroomDimensions.width * bounds.width + 'px',
      height: height / bedroomDimensions.height * bounds.height + 'px',
    })
  }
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
  const full = `assets/bedroom/${lighting}.webp`
  const image = cameraImages[camera]
  const url = bedroom ? image ? `assets/bedroom/${image}.webp` : full : imageUrl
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
    sceneImageReady = preloadImage(url, Boolean(bedroom)).then(async () => {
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

function setWashWater(water) {
  washWater.hidden = !water || activeCamera() !== 'washroom'
}

function stopSceneMovement() {
  const previous = sceneMovement
  sceneMovement = undefined
  previous?.animation?.cancel()
}

function movingFloorPoint() {
  const bounds = imageBounds()
  const style = getComputedStyle(sceneAvatar)
  return { x: (parseFloat(style.left) - bounds.left) / bounds.width * 100,
    y: (parseFloat(style.top) - bounds.top) / bounds.height * 100 }
}

function completeSceneMovement(motion) {
  if (sceneMovement !== motion) return
  sceneMovement = undefined
  void updateSceneCamera()
  motion.onMotion()
}

async function walkPoints(motion, points) {
  motion.clip = 'walk'
  motion.frame = null
  await updateSceneCamera()
  if (sceneMovement !== motion) return
  motion.onMotion()
  for (const destination of points) {
    if (sceneMovement !== motion) return
    const bounds = imageBounds()
    const start = motion.point
    const end = point(destination, bounds)
    if (Math.abs(destination.x - start.x) > 0.2) {
      sceneAvatar.style.setProperty('--walk-facing', destination.x < start.x ? '-1' : '1')
    }
    const runner = sceneAvatar.animate([point(start, bounds), end], {
      duration: roomWalkDuration(start, destination), easing: 'linear', fill: 'both',
    })
    motion.animation = runner
    try { await runner.finished } catch { return }
    if (sceneMovement !== motion) return
    motion.point = destination
    placeSceneAvatar()
    runner.cancel()
    motion.animation = null
  }
}

async function travelBedroom(previous, onMotion, origin) {
  let spot = bedroomSpot(previous)
  const motion = { clip: 'walk', point: origin || bedroomFloor[spot], onMotion }
  sceneMovement = motion
  if (previous.bedPose) {
    const frames = previous.bedroom.pose === 'bed_phone' ? bedExitFrames.slice(1) : bedExitFrames
    for (const frame of frames) {
      if (sceneMovement !== motion) return
      motion.frame = frame
      motion.clip = frame.clip
      await updateSceneCamera()
      if (sceneMovement !== motion) return
      onMotion()
      await new Promise(resolve => setTimeout(resolve, frame.hold))
    }
  }
  if (origin) await walkPoints(motion, [bedroomFloor[spot]])
  while (sceneMovement === motion && spot !== bedroomSpot(sceneLayout)) {
    const destination = bedroomSpot(sceneLayout)
    await walkPoints(motion, bedroomPath(spot, destination))
    spot = destination
  }
  completeSceneMovement(motion)
}

function strollBedroom(onMotion) {
  if (!sceneLayout?.bedroom || sceneMovement || activeCamera() !== 'full'
    || bedroomSpot(sceneLayout) !== 'center') return false
  const motion = { clip: 'walk', point: bedroomFloor.center, onMotion, ambient: true }
  sceneMovement = motion
  void walkPoints(motion, [
    bedroomFloor.window, { x: 62, y: 72 }, { x: 59, y: 79 }, bedroomFloor.center,
  ]).then(() => completeSceneMovement(motion))
  return true
}

function drawScene(value, { animate = false, onMotion = () => {} } = {}) {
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
    sceneViewport.hidden = bedCoverViewport.hidden = bedContact.hidden = washWater.hidden = overview.hidden = true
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
  const digest = scene.asset?.digest
  const inline = value.scene_image || ''
  const period = bedroom && bedroomPeriods.has(bedroom.period) ? bedroom.period : 'day'
  const lighting = period === 'night' && bedroom?.lamp_on ? 'night-lamp' : period
  const imageUrl = /^data:image\/(?:webp|png|jpeg);base64,/.test(inline) ? inline
    : location.origin !== 'null' && /^[a-f0-9]{64}$/.test(digest)
      ? '/v1/characters/' + encodeURIComponent(snapshot.character_id) + '/life/scene-assets/' + digest : ''
  const bathroom = Boolean(bedroom && snapshot.activity?.kind === 'bathroom' && snapshot.activity.status === 'running')
  sceneLayout = {
    ...scene, bedroom, dimensions: bedroom ? bedroomDimensions : scene.asset, lighting, imageUrl, bathroom,
    anchor: bedroom?.anchor || sceneRoot.dataset.place || 'center',
    bedPose: !bathroom && bedroom?.anchor === 'rest' ? bedPoses.get(bedroom.pose) : null,
  }
  const sameBedroom = bedroom && previous?.bedroom && previous.revision === scene.revision
  if (!sameBedroom || !animate) stopSceneMovement()
  if (animate && sameBedroom) {
    const changedSpot = bedroomSpot(previous) !== bedroomSpot(sceneLayout)
    const interrupted = sceneMovement?.ambient && (changedSpot || snapshot?.activity?.status === 'running')
    const origin = interrupted ? movingFloorPoint() : undefined
    if (interrupted) stopSceneMovement()
    if (!sceneMovement && (changedSpot || interrupted)) void travelBedroom(previous, onMotion, origin)
  }
  sceneViewport.hidden = false
  bedroomFixtures.hidden = !bedroom
  updateDeskScreen(bedroom, snapshot.activity)
  return updateSceneCamera()
}

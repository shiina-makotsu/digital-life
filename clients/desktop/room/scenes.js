/* 房间、走廊和导入图片都是可换的布景。角色画布和姿态使用共同的生活投影。 */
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
const overview = document.getElementById('scene-overview')
const overviewImage = document.getElementById('scene-overview-image')
const overviewMonitors = document.getElementById('scene-overview-monitors')
const overviewMarker = document.getElementById('scene-overview-marker')
const overviewLabel = document.getElementById('scene-camera-label')
const bedroomDimensions = { width: 1672, height: 941 }
const cameras = {
  full: { x: 0, y: 0, size: 1 },
  bed: { x: 0.49, y: 0.235, size: 0.51 },
  desk: { x: 0.04, y: 0.24, size: 0.57 },
}
const bedroomPeriods = new Set(['dawn', 'day', 'dusk', 'night'])
const bedroomDoor = { x: 6, y: 92 }
const bedside = { x: 69, y: 68 }
const bedPoses = new Map([
  ['bed_sleep', { x: 74.5, y: 50.8, scale: 15.2, angle: 14 }],
  ['bed_phone', { x: 74.9, y: 50.2, scale: 14, angle: 11 }],
])
// 被面在原图中的位置。每个控制点记录横坐标、折边高度、隆起和卷被幅度。
const quiltBounds = { x: 1148, y: 408, bottom: 582 }
const quiltRidge = [
  [1148, 483, 0, 0], [1164, 467, 0, 0], [1190, 460, 4, 0],
  [1211, 458, 8, 3], [1230, 457, 15, 10], [1251, 455, 27, 13],
  [1277, 453, 27, 12], [1300, 451, 22, 9], [1325, 449, 15, 5],
  [1354, 447, 5, 2], [1380, 447, 0, 0], [1489, 445, 0, 0],
]
let sceneLayout = null
let sceneImageReady
let requestedImage
let sceneMovement
let preferOverview = false
let quiltMotion = null

function activeCamera() {
  return sceneLayout?.bedroom && !preferOverview && !sceneMovement
    ? sceneLayout.bedroom.camera : 'full'
}

function imageBounds(cameraName = activeCamera()) {
  const { width: viewWidth, height: viewHeight } = sceneView.getBoundingClientRect()
  const { dimensions } = sceneLayout
  const ratio = dimensions.width / dimensions.height
  const width = Math.min(viewWidth, viewHeight * ratio)
  const height = width / ratio
  const viewportLeft = (viewWidth - width) / 2
  const viewportTop = (viewHeight - height) / 2
  const crop = cameras[cameraName] || cameras.full
  const planeWidth = width / crop.size
  const planeHeight = height / crop.size
  return {
    width, height, viewportLeft, viewportTop, planeWidth, planeHeight,
    planeLeft: -planeWidth * crop.x, planeTop: -planeHeight * crop.y,
  }
}

function point(anchor, bounds) {
  return {
    left: bounds.viewportLeft + bounds.planeLeft + bounds.planeWidth * anchor.x / 100 + 'px',
    top: bounds.viewportTop + bounds.planeTop + bounds.planeHeight * anchor.y / 100 + 'px',
  }
}

function avatarPoint(layout, bounds, walking = false) {
  if (layout.nightTrip) return point(bedroomDoor, bounds)
  if (layout.bedPose) return point(walking ? bedside : layout.bedPose, bounds)
  const anchor = layout.anchors[layout.anchor] || layout.anchors.center
  // 打字时坐近桌面，让已有的键盘和双手对齐。
  return point(layout.bedroom?.computer_on ? { x: anchor.x - 0.2, y: anchor.y - 9.2 } : anchor, bounds)
}

function drawBedCover(motion = quiltMotion) {
  quiltMotion = motion
  bedCoverViewport.hidden = !motion || !sceneLayout?.bedPose || sceneMovement || sceneImage.hidden
  if (bedCoverViewport.hidden || !bedFabric) return
  bedFabric.clearRect(0, 0, bedCover.width, bedCover.height)
  for (let i = 1; i < quiltRidge.length; i++) {
    const [left, top, lift, gather] = quiltRidge[i - 1]
    const [right, nextTop, nextLift, nextGather] = quiltRidge[i]
    for (let x = left; x < right; x++) {
      const t = (x - left) / (right - left)
      const source = Math.round(top + (nextTop - top) * t)
      const fold = lift + (nextLift - lift) * t
        + (gather + (nextGather - gather) * t) * motion.pull
      const ripple = Math.sin((x - quiltBounds.x) / 27) * motion.roll * fold * 0.08
      const dest = Math.round(source - fold - ripple)
      const height = quiltBounds.bottom - source
      // 只抬起上沿，底边保持与床景里的织物连续。
      bedFabric.drawImage(sceneImage, x, source, 1, height,
        x - quiltBounds.x, dest - quiltBounds.y, 1, quiltBounds.bottom - dest)
      if (fold > 0) {
        bedFabric.fillStyle = `rgb(32 20 40 / ${Math.min(fold / 180, 0.21)})`
        bedFabric.fillRect(x - quiltBounds.x, dest - quiltBounds.y, 1, 2)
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
  const bounds = imageBounds(camera)
  const { anchors, sprite_scale: scale, bedroom } = sceneLayout
  const bedPose = !sceneMovement && sceneLayout.bedPose
  const anchor = sceneLayout.nightTrip ? bedroomDoor : bedPose || anchors[sceneLayout.anchor] || anchors.center
  const viewport = {
    width: bounds.width + 'px', height: bounds.height + 'px',
    left: bounds.viewportLeft + 'px', top: bounds.viewportTop + 'px',
  }
  Object.assign(sceneViewport.style, viewport)
  Object.assign(bedCoverViewport.style, viewport)
  Object.assign(scenePlane.style, {
    width: bounds.planeWidth + 'px', height: bounds.planeHeight + 'px',
    left: bounds.planeLeft + 'px', top: bounds.planeTop + 'px',
  })
  Object.assign(sceneAvatar.style, avatarPoint(sceneLayout, bounds, Boolean(sceneMovement)), {
    width: Math.min(bounds.planeWidth * (bedPose?.scale || scale) / 100, bounds.height * 0.82) + 'px',
  })
  sceneAvatar.style.setProperty('--bed-angle', `${bedPose?.angle || 0}deg`)
  sceneRoot.dataset.bedPose = String(Boolean(bedPose))
  bedContact.hidden = !bedPose
  Object.assign(bedCover.style, {
    left: bounds.planeLeft + quiltBounds.x / bedroomDimensions.width * bounds.planeWidth + 'px',
    top: bounds.planeTop + quiltBounds.y / bedroomDimensions.height * bounds.planeHeight + 'px',
    width: bedCover.width / bedroomDimensions.width * bounds.planeWidth + 'px',
    height: bedCover.height / bedroomDimensions.height * bounds.planeHeight + 'px',
  })
  overview.hidden = !bedroom || (camera === 'full' && !preferOverview)
  overviewLabel.textContent = preferOverview ? '跟随角色' : '全景'
  overview.setAttribute('aria-pressed', String(preferOverview))
  overviewMarker.style.left = anchor.x + '%'
  overviewMarker.style.top = anchor.y + '%'
  sceneRoot.dataset.camera = camera
}

new ResizeObserver(placeSceneAvatar).observe(sceneView)
overview.addEventListener('click', () => {
  preferOverview = !preferOverview
  placeSceneAvatar()
})

function sceneIsWalking() {
  return Boolean(sceneMovement)
}

function walkTo(previous, onArrival) {
  const old = sceneMovement
    ? { left: getComputedStyle(sceneAvatar).left, top: getComputedStyle(sceneAvatar).top }
    : avatarPoint(previous, imageBounds('full'), true)
  sceneMovement?.cancel()
  const bounds = imageBounds('full')
  const destination = avatarPoint(sceneLayout, bounds, true)
  // 电脑桌和床之间先经过走道，靠近之后才切到动作视图。
  const path = [old]
  if (previous.nightTrip || sceneLayout.nightTrip) {
    path.push(point({ x: 54, y: 86 }, bounds))
  } else if ([previous.anchor, sceneLayout.anchor].every(anchor => anchor === 'desk' || anchor === 'rest')) {
    path.push(point({ x: 54, y: 77 }, bounds))
  }
  path.push(destination)
  const movement = sceneAvatar.animate(path, { duration: path.length === 3 ? 1450 : 880, easing: 'linear', fill: 'both' })
  sceneMovement = movement
  movement.finished.then(() => {
    if (sceneMovement !== movement) return
    sceneMovement = undefined
    movement.cancel()
    placeSceneAvatar()
    onArrival()
  }).catch(() => {})
}

function drawScene(value, { animate = false, onArrival = () => {} } = {}) {
  const snapshot = value?.snapshot
  const scene = snapshot?.scene
  const visible = ['room', 'wallpaper'].includes(sceneRoot.dataset.surface)
  // 内置素材与自定义图片同走取景逻辑。桌宠模式的渲染器不加载卧室素材。
  const bedroom = visible && scene?.scene_id === 'room' && scene.asset === null
    ? scene.bedroom || {
      period: snapshot?.world_period === 'night' ? 'night' : 'day',
      brightness: 100, lamp_on: false, computer_on: false, anchor: 'center', camera: 'full',
    } : null
  const skin = !visible || scene === null ? 'none' : scene?.asset || bedroom ? 'image'
    : scene?.scene_id === 'corridor' ? 'corridor' : 'room'
  sceneRoot.dataset.skin = skin
  sceneRoot.dataset.bedroom = String(Boolean(bedroom))
  const title = document.getElementById('room-title')
  if (visible) title.textContent = scene?.name || (scene === null ? '角色活动' : '房间')
  if (skin !== 'image') {
    sceneMovement?.cancel()
    sceneMovement = undefined
    sceneLayout = null
    preferOverview = false
    sceneViewport.hidden = true
    bedCoverViewport.hidden = true
    bedContact.hidden = true
    delete sceneRoot.dataset.bedPose
    overview.hidden = true
    sceneView.style.removeProperty('--scene-brightness')
    sceneImage.hidden = true
    sceneImage.removeAttribute('src')
    overviewImage.removeAttribute('src')
    requestedImage = undefined
    sceneImageReady = undefined
    for (const property of ['left', 'top', 'width']) sceneAvatar.style.removeProperty(property)
    return Promise.resolve(true)
  }

  const previous = sceneLayout
  const digest = scene.asset?.digest
  const inline = value.scene_image || ''
  const period = bedroom && bedroomPeriods.has(bedroom.period) ? bedroom.period : 'day'
  const lighting = period === 'night' && bedroom?.lamp_on ? 'night-lamp' : period
  const imageUrl = bedroom
    ? `assets/bedroom/${lighting}.webp`
    : /^data:image\/(?:webp|png|jpeg);base64,/.test(inline) ? inline
      : location.origin !== 'null' && /^[a-f0-9]{64}$/.test(digest)
        ? '/v1/characters/' + encodeURIComponent(snapshot.character_id) + '/life/scene-assets/' + digest : ''
  const nightTrip = Boolean(bedroom && snapshot.activity?.night_trip)
  sceneLayout = {
    ...scene, bedroom, dimensions: bedroom ? bedroomDimensions : scene.asset,
    anchor: bedroom?.anchor || sceneRoot.dataset.place || 'center',
    nightTrip,
    bedPose: !nightTrip && bedroom?.anchor === 'rest' ? bedPoses.get(bedroom.pose) : null,
  }
  const sameBedroom = bedroom && previous?.bedroom && previous.revision === scene.revision
  if (!sameBedroom || !animate) {
    sceneMovement?.cancel()
    sceneMovement = undefined
  }
  if (animate && sameBedroom && (previous.anchor !== sceneLayout.anchor || previous.nightTrip !== sceneLayout.nightTrip)) {
    walkTo(previous, onArrival)
  }
  sceneViewport.hidden = false
  const brightness = bedroom ? bedroom.brightness / 100 : 1
  sceneView.style.setProperty('--scene-brightness', String(brightness))
  sceneRoot.dataset.bedroomLight = lighting
  bedroomFixtures.hidden = !bedroom
  updateDeskScreen(bedroom, snapshot.activity)
  placeSceneAvatar()
  if (!imageUrl) return Promise.resolve(false)

  if (requestedImage !== imageUrl || !sceneImageReady) {
    requestedImage = imageUrl
    const preloaded = new Image()
    preloaded.src = imageUrl
    sceneImageReady = preloaded.decode().then(async () => {
      if (requestedImage !== imageUrl) return false
      sceneImage.src = imageUrl
      if (bedroom) overviewImage.src = imageUrl
      await sceneImage.decode()
      if (requestedImage !== imageUrl) return false
      sceneImage.hidden = false
      drawBedCover()
      return true
    }).catch(() => {
      if (requestedImage === imageUrl) sceneImageReady = undefined
      return false
    })
  }
  return sceneImageReady
}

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
let sceneLayout = null
let sceneImageReady
let requestedImage
let sceneMovement
let preferOverview = false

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

function avatarPoint(layout, bounds) {
  if (layout.nightTrip) return point(bedroomDoor, bounds)
  const anchor = layout.anchors[layout.anchor] || layout.anchors.center
  // 打字时坐近桌面，让已有的键盘和双手对齐。
  return point(layout.bedroom?.computer_on ? { x: anchor.x - 0.2, y: anchor.y - 9.2 } : anchor, bounds)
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
  const anchor = anchors[sceneLayout.anchor] || anchors.center
  Object.assign(sceneViewport.style, {
    width: bounds.width + 'px', height: bounds.height + 'px',
    left: bounds.viewportLeft + 'px', top: bounds.viewportTop + 'px',
  })
  Object.assign(scenePlane.style, {
    width: bounds.planeWidth + 'px', height: bounds.planeHeight + 'px',
    left: bounds.planeLeft + 'px', top: bounds.planeTop + 'px',
  })
  Object.assign(sceneAvatar.style, avatarPoint(sceneLayout, bounds), {
    width: Math.min(bounds.planeWidth * scale / 100, bounds.height * 0.82) + 'px',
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
    : avatarPoint(previous, imageBounds('full'))
  sceneMovement?.cancel()
  const bounds = imageBounds('full')
  const destination = avatarPoint(sceneLayout, bounds)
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
  const imageUrl = bedroom
    ? `assets/bedroom/${period === 'night' && bedroom.lamp_on ? 'night-lamp' : period}.webp`
    : /^data:image\/(?:webp|png|jpeg);base64,/.test(inline) ? inline
      : location.origin !== 'null' && /^[a-f0-9]{64}$/.test(digest)
        ? '/v1/characters/' + encodeURIComponent(snapshot.character_id) + '/life/scene-assets/' + digest : ''
  sceneLayout = {
    ...scene, bedroom, dimensions: bedroom ? bedroomDimensions : scene.asset,
    anchor: bedroom?.anchor || sceneRoot.dataset.place || 'center',
    nightTrip: Boolean(bedroom && snapshot.activity?.night_trip),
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
  sceneRoot.dataset.bedroomLight = bedroom?.lamp_on ? 'night-lamp' : period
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
      return true
    }).catch(() => {
      if (requestedImage === imageUrl) sceneImageReady = undefined
      return false
    })
  }
  return sceneImageReady
}

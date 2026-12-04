/* 房间、走廊和导入图片都是可换的布景。角色画布和姿态使用共同的生活投影。 */
const sceneImage = document.getElementById('scene-image')
const sceneAvatar = document.getElementById('pet-avatar')
const sceneView = document.querySelector('.view')
const sceneRoot = document.documentElement
let sceneLayout = null
let sceneImageReady

function placeSceneAvatar() {
  if (!sceneLayout) return
  const { width: viewWidth, height: viewHeight } = sceneView.getBoundingClientRect()
  const { asset, anchors, sprite_scale: scale } = sceneLayout
  const ratio = asset.width / asset.height
  const width = Math.min(viewWidth, viewHeight * ratio)
  const height = width / ratio
  const { x, y } = anchors[sceneRoot.dataset.place] || anchors.center
  sceneAvatar.style.left = (viewWidth - width) / 2 + width * x / 100 + 'px'
  sceneAvatar.style.top = (viewHeight - height) / 2 + height * y / 100 + 'px'
  sceneAvatar.style.width = Math.min(width * scale / 100, height * 0.79) + 'px'
}

new ResizeObserver(placeSceneAvatar).observe(sceneView)

function drawScene(value) {
  const snapshot = value?.snapshot
  const scene = snapshot?.scene
  const visible = ['room', 'wallpaper'].includes(sceneRoot.dataset.surface)
  const skin = !visible || scene === null ? 'none' : scene?.asset ? 'image'
    : scene?.scene_id === 'corridor' ? 'corridor' : 'room'
  sceneRoot.dataset.skin = skin
  const title = document.getElementById('room-title')
  if (visible) title.textContent = scene?.name || (scene === null ? '角色活动' : '房间')
  if (skin !== 'image') {
    sceneLayout = null
    sceneImage.hidden = true
    sceneImage.removeAttribute('src')
    sceneImageReady = undefined
    for (const property of ['left', 'top', 'width']) sceneAvatar.style.removeProperty(property)
    return Promise.resolve(true)
  }

  const digest = scene.asset.digest
  const inline = value.scene_image || ''
  const imageUrl = /^data:image\/(?:webp|png|jpeg);base64,/.test(inline) ? inline
    : location.origin !== 'null' && /^[a-f0-9]{64}$/.test(digest)
      ? '/v1/characters/' + encodeURIComponent(snapshot.character_id) + '/life/scene-assets/' + digest : ''
  sceneLayout = scene
  placeSceneAvatar()
  if (!imageUrl) return Promise.resolve(false)

  if (sceneImage.getAttribute('src') !== imageUrl || !sceneImageReady) {
    sceneImage.hidden = true
    sceneImage.src = imageUrl
    sceneImageReady = sceneImage.decode().then(() => {
      if (sceneImage.getAttribute('src') === imageUrl) sceneImage.hidden = false
      return true
    }).catch(() => {
      if (sceneImage.getAttribute('src') === imageUrl) sceneImageReady = undefined
      return false
    })
  }
  return sceneImageReady
}

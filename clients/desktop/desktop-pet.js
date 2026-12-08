import { Menu, screen } from 'electron'
import { readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { petPosition, petRelease, petTravel, pickupDelay, pickupDistance } from './desktop-pet-motion.js'

const sprites = new Set([
  'desk.png', 'fidgets.png', 'gestures.png', 'kitchen.png', 'makotsu_idle_front.png',
  'makotsu_walk.png', 'movement.png', 'postures.png', 'relaxed-postures.png', 'rest.png',
  'bedroom-poses.webp', 'bedroom-desk.webp',
  'pet-walk.webp', 'pet-nightwear-pajamas.webp', 'pet-nightwear-underwear.webp', 'pet-interactions.webp',
  'pet-night-actions-pajamas.webp', 'pet-night-actions-underwear.webp',
])

export function startDesktopPet({ action, windows, roomPath, isLocked, isClickThrough, menuItems,
  canRoam = () => false, nearby }) {
  let drag
  let motion
  let peeked
  let menuOpen = false
  let wasNear = false
  let nextRoam = performance.now() + 24000
  const interactive = window => window && !window.isDestroyed() && window.isVisible()
    && !isLocked() && !isClickThrough()

  function position(window, {x, y}) {
    // 指针在缩放屏幕上的位置可能含小数，原生窗口只接受整数坐标。
    const left = Math.round(x)
    const top = Math.round(y)
    if (!Number.isFinite(left) || !Number.isFinite(top)) return
    const [oldX, oldY] = window.getPosition()
    if (left !== oldX || top !== oldY) window.setPosition(left || 0, top || 0)
  }

  function pose(window, clip, left = false, speech = '') {
    if (window && !window.isDestroyed()) window.webContents.send('room:pet-motion', {clip, left, speech})
  }

  function move(window, path, after) {
    position(window, path.start)
    motion = {...path, window, at: performance.now(), after}
    pose(window, path.clip, path.left)
  }

  function stopMotion() {
    if (motion) pose(motion.window, null)
    motion = undefined
  }

  function followCursor(window, point, now) {
    const dx = point.x - drag.cursor.x
    const dy = point.y - drag.cursor.y
    drag.moved ||= Math.hypot(dx, dy) >= pickupDistance
    if (!drag.lifted && (drag.moved || now - drag.at >= pickupDelay)) {
      drag.lifted = true
      pose(window, 'desktop_held')
    }
    if (drag.moved) position(window, {x: drag.start.x + dx, y: drag.start.y + dy})
  }

  function exposedEdge(point, display) {
    const {x, y, width, height} = display.bounds
    if (point.y < y + 12 || point.y >= y + height - 12) return undefined
    const left = point.x < x + 14
    if (!left && point.x < x + width - 14) return undefined
    const beyond = left ? x - 1 : x + width
    const next = screen.getAllDisplays().some(({bounds: b, id}) => id !== display.id
      && beyond >= b.x && beyond < b.x + b.width && point.y >= b.y && point.y < b.y + b.height)
    return next ? undefined : left ? 'left' : 'right'
  }

  function nearWindow(point, {x, y, width, height}, margin = 29) {
    return point.x >= x - margin && point.y >= y - margin
      && point.x < x + width + margin && point.y < y + height + margin
  }

  async function roam(window, now) {
    const next = now + 27000 + Math.random() * 17000
    nextRoam = next
    const start = window.getBounds()
    const seen = await nearby?.(start)
    if (!interactive(window) || !canRoam() || drag || motion || peeked || menuOpen
      || nextRoam !== next || nearWindow(screen.getCursorScreenPoint(), window.getBounds())) return
    const area = screen.getDisplayMatching(start).workArea
    const stride = start.x >= area.x + (area.width - start.width) / 2 ? -132 : 132
    const end = seen?.position || petPosition({...start, x:start.x + stride}, area)
    const distance = Math.hypot(end.x - start.x, end.y - start.y)
    if (distance < 14) return
    move(window, {start, end, duration: Math.max(250, distance * 6),
      clip:'desktop_walk', left:end.x < start.x}, () => {
      motion = {window, at:performance.now(), duration:1000}
      pose(window, 'desktop_look_right', false, seen ? `这个是「${seen.name}」。` : '')
    })
  }

  action('room:read-sprite', async (name, surface) => {
    if (surface !== 'desktop' || typeof name !== 'string'
      || (!sprites.has(name) && !/^motion-[a-z_]{1,32}\.webp$/.test(name)
        && !/^pet-night(?:wear|-actions)-(?:coat|underwear|pajamas)-[a-z]{3,7}\.webp$/.test(name))) {
      throw new Error('invalid_sprite')
    }
    // 通过固定清单读取图集，供透明像素命中判断。
    const asset = await readFile(join(dirname(roomPath), 'assets', 'makotsu', name))
    return `data:image/${name.endsWith('.webp') ? 'webp' : 'png'};base64,${asset.toString('base64')}`
  })
  action('room:hit-test', (hit, surface, window) => {
    if (surface === 'desktop' && drag?.window !== window) {
      window.setIgnoreMouseEvents(!interactive(window) || hit !== true)
    }
  })
  action('room:begin-pet-drag', (point, surface, window) => {
    if (surface !== 'desktop' || !interactive(window) || drag) return false
    const start = window.getBounds()
    if (!Number.isFinite(point?.x) || !Number.isFinite(point?.y)
      || point.x < 0 || point.y < 0 || point.x >= start.width || point.y >= start.height) return false
    stopMotion()
    const cursor = {x:start.x + point.x, y:start.y + point.y}
    drag = {window, start, cursor, at:performance.now(), reveal:peeked === window}
    peeked = undefined
    window.setIgnoreMouseEvents(false)
    return true
  })
  action('room:end-pet-drag', (commit, surface, window) => {
    if (surface !== 'desktop' || drag?.window !== window) return null
    const point = screen.getCursorScreenPoint()
    if (commit === true && interactive(window)) followCursor(window, point, performance.now())
    const {start, moved, lifted, reveal} = drag
    drag = undefined
    const display = screen.getDisplayNearestPoint(point)
    const bounds = window.getBounds()
    nextRoam = performance.now() + 18000
    if (commit !== true || !interactive(window)) {
      position(window, petPosition(bounds, display.workArea))
      pose(window, null)
      return null
    }
    if (!lifted) {
      if (reveal) {
        position(window, petPosition(bounds, display.workArea))
        pose(window, null)
      }
      return false
    }
    const edge = moved ? exposedEdge(point, display) : undefined
    const path = petRelease(bounds, start, display.workArea, edge)
    // 边缘探头保留松手时的横向位置，避免越界时先跳回屏内。
    if (edge) path.start.x = bounds.x
    move(window, path, () => {
      if (edge) {
        peeked = window
        pose(window, 'desktop_peek', path.left)
      } else {
        motion = {window, at:performance.now(), duration:290}
        pose(window, 'desktop_land')
      }
    })
    return true
  })
  action('room:pet-menu', (_, surface, window) => {
    if (surface === 'desktop' && interactive(window) && !drag && !menuOpen) {
      stopMotion()
      menuOpen = true
      Menu.buildFromTemplate(menuItems()).popup({window, callback:() => { menuOpen = false }})
    }
  })

  return setInterval(() => {
    const pet = windows.get('desktop')
    if (!interactive(pet)) {
      const window = drag?.window || pet
      if ((drag || wasNear) && window && !window.isDestroyed()) window.setIgnoreMouseEvents(true)
      if (drag && window && !window.isDestroyed()) {
        position(window, petPosition(window.getBounds(), screen.getDisplayMatching(window.getBounds()).workArea))
        pose(window, null)
      }
      drag = undefined
      wasNear = false
      stopMotion()
      return
    }
    const now = performance.now()
    const point = screen.getCursorScreenPoint()
    if (drag?.window === pet) {
      followCursor(pet, point, now)
      return
    }
    drag = undefined
    if (peeked && peeked !== pet) peeked = undefined
    if (motion?.window === pet) {
      const {at, duration, start, end, clip, after} = motion
      if (clip === 'desktop_walk' && (nearWindow(point, pet.getBounds()) || !canRoam())) {
        stopMotion()
      } else {
        const progress = (now - at) / duration
        if (start) position(pet, petTravel(start, end, progress, clip === 'desktop_fall'))
        if (progress >= 1) {
          motion = undefined
          if (after) after()
          else pose(pet, null)
        }
      }
    }
    const box = pet.getBounds()
    const x = point.x - box.x
    const y = point.y - box.y
    const inside = x >= 0 && y >= 0 && x < box.width && y < box.height
    const near = nearWindow(point, box)
    if (near || wasNear) pet.webContents.send('room:pointer', { x, y, near })
    if (!inside) pet.setIgnoreMouseEvents(true)
    wasNear = near
    if (!near && !motion && !peeked && !menuOpen && now >= nextRoam && canRoam()) void roam(pet, now).catch(() => {})
  }, 24)
}

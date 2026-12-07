import { Menu, screen } from 'electron'
import { readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'

const sprites = new Set([
  'desk.png', 'fidgets.png', 'gestures.png', 'kitchen.png', 'makotsu_idle_front.png',
  'makotsu_walk.png', 'movement.png', 'postures.png', 'relaxed-postures.png', 'rest.png',
  'bedroom-poses.webp', 'bedroom-desk.webp',
  'pet-walk.webp', 'pet-nightwear-pajamas.webp', 'pet-nightwear-underwear.webp',
])

export function startDesktopPet({ action, windows, roomPath, isLocked, isClickThrough, menuItems }) {
  let drag
  let wasInside = false
  const interactive = window => window?.isVisible() && !isLocked() && !isClickThrough()

  function followCursor(window, finish = false) {
    if (!drag || drag.window !== window) return false
    const point = screen.getCursorScreenPoint()
    const dx = point.x - drag.cursor.x
    const dy = point.y - drag.cursor.y
    if (!drag.moved && Math.hypot(dx, dy) < 5) return false
    drag.moved = true
    let x = drag.x + dx
    let y = drag.y + dy
    if (finish) {
      const area = screen.getDisplayNearestPoint(point).workArea
      const {width, height} = window.getBounds()
      x = Math.max(area.x, Math.min(x, area.x + area.width - width))
      y = Math.max(area.y, Math.min(y, area.y + area.height - height))
    }
    const [oldX, oldY] = window.getPosition()
    if (x !== oldX || y !== oldY) window.setPosition(x, y)
    return true
  }

  action('room:read-sprite', async (name, surface) => {
    if (surface !== 'desktop' || typeof name !== 'string'
      || (!sprites.has(name) && !/^motion-[a-z_]{1,32}\.webp$/.test(name))) throw new Error('invalid_sprite')
    // 通过固定清单读取图集，供透明像素命中判断。
    const asset = await readFile(join(dirname(roomPath), 'assets', 'makotsu', name))
    return `data:image/${name.endsWith('.webp') ? 'webp' : 'png'};base64,${asset.toString('base64')}`
  })
  action('room:hit-test', (hit, surface, window) => {
    if (surface === 'desktop' && drag?.window !== window) {
      window.setIgnoreMouseEvents(!interactive(window) || hit !== true)
    }
  })
  action('room:begin-pet-drag', (_, surface, window) => {
    if (surface !== 'desktop' || !interactive(window) || drag) return false
    const [x, y] = window.getPosition()
    drag = {window, x, y, cursor:screen.getCursorScreenPoint(), moved:false}
    window.setIgnoreMouseEvents(false)
    return true
  })
  action('room:end-pet-drag', (commit, surface, window) => {
    if (surface !== 'desktop' || drag?.window !== window) return null
    const moved = commit === true && interactive(window) ? followCursor(window, true) : null
    drag = undefined
    return moved
  })
  action('room:pet-menu', (_, surface, window) => {
    if (surface === 'desktop' && interactive(window) && !drag) {
      Menu.buildFromTemplate(menuItems()).popup({window})
    }
  })

  // 穿透态仍能读取系统光标。光标移出时立即将点击交还给桌面。
  return setInterval(() => {
    const pet = windows.get('desktop')
    if (!interactive(pet)) {
      const window = drag?.window || pet
      if ((drag || wasInside) && window && !window.isDestroyed()) window.setIgnoreMouseEvents(true)
      drag = undefined
      wasInside = false
      return
    }
    if (drag?.window === pet) {
      followCursor(pet)
      return
    }
    drag = undefined
    const point = screen.getCursorScreenPoint()
    const box = pet.getBounds()
    const x = point.x - box.x
    const y = point.y - box.y
    const inside = x >= 0 && y >= 0 && x < box.width && y < box.height
    if (inside || wasInside) pet.webContents.send('room:pointer', { x, y })
    if (!inside) pet.setIgnoreMouseEvents(true)
    wasInside = inside
  }, 24)
}

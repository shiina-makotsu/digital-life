import { screen } from 'electron'
import { readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'

const sprites = new Set([
  'desk.png', 'fidgets.png', 'gestures.png', 'kitchen.png', 'makotsu_idle_front.png',
  'makotsu_walk.png', 'movement.png', 'postures.png', 'relaxed-postures.png', 'rest.png',
  'bedroom-poses.webp', 'bedroom-desk.webp',
])

export function startDesktopPet({ action, windows, roomPath, isLocked, isClickThrough }) {
  action('room:read-sprite', async (name, surface) => {
    if (surface !== 'desktop' || typeof name !== 'string'
      || (!sprites.has(name) && !/^motion-[a-z_]{1,32}\.webp$/.test(name))) throw new Error('invalid_sprite')
    // 通过固定清单读取图集，供透明像素命中判断。
    const asset = await readFile(join(dirname(roomPath), 'assets', 'makotsu', name))
    return `data:image/${name.endsWith('.webp') ? 'webp' : 'png'};base64,${asset.toString('base64')}`
  })
  action('room:hit-test', (hit, surface, window) => {
    if (surface === 'desktop') window.setIgnoreMouseEvents(isLocked() || isClickThrough() || hit !== true)
  })
  action('room:move-pet', (delta, surface, window) => {
    if (surface !== 'desktop' || isLocked() || !Number.isInteger(delta?.x) || !Number.isInteger(delta?.y)
      || Math.abs(delta.x) > 160 || Math.abs(delta.y) > 160) return
    const [x, y] = window.getPosition()
    window.setPosition(x + delta.x, y + delta.y)
  })

  // 穿透态仍能读取系统光标。光标移出时立即将点击交还给桌面。
  let wasInside = false
  return setInterval(() => {
    const pet = windows.get('desktop')
    if (isLocked() || isClickThrough() || !pet?.isVisible()) return
    const point = screen.getCursorScreenPoint()
    const box = pet.getBounds()
    const x = point.x - box.x
    const y = point.y - box.y
    const inside = x >= 0 && y >= 0 && x < box.width && y < box.height
    if (inside || wasInside) pet.webContents.send('room:pointer', { x, y })
    if (!inside) pet.setIgnoreMouseEvents(true)
    wasInside = inside
  }, 70)
}

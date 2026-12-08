export const pickupDelay = 210
export const pickupDistance = 5

const clamp = (value, min, max) => Math.max(min, Math.min(value, max))

export function petPosition(bounds, area) {
  return {
    x: clamp(bounds.x, area.x, area.x + area.width - bounds.width),
    y: clamp(bounds.y, area.y, area.y + area.height - bounds.height),
  }
}

export function petRelease(bounds, origin, area, edge) {
  const start = petPosition(bounds, area)
  if (edge) {
    const visibleFace = 18
    const x = edge === 'left' ? area.x - Math.round(bounds.width / 2) + visibleFace
      : area.x + area.width - Math.round(bounds.width / 2) - visibleFace
    return {start, end: {x, y: start.y}, duration: 280, clip: 'desktop_peek', left: edge === 'right'}
  }
  const drop = clamp(Math.abs(start.y - origin.y) * .4, 24, 110)
  const end = petPosition({...bounds, ...start, y: start.y + drop}, area)
  return {start, end, duration: Math.round(160 + Math.sqrt(end.y - start.y) * 20), clip: 'desktop_fall'}
}

export function petTravel(from, to, progress, falling = false) {
  const fraction = clamp(progress, 0, 1)
  return {
    x: Math.round(from.x + (to.x - from.x) * fraction),
    y: Math.round(from.y + (to.y - from.y) * (falling ? fraction ** 2 : fraction)),
  }
}

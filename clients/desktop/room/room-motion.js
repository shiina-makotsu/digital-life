/* 全景坐标只用作走路。近景里的落点按各自的床沿、椅面和地面单独对齐。 */
const bedroomFloor = {
  center: { x: 51, y: 81 },
  rest: { x: 68.5, y: 74.4 },
  desk: { x: 41, y: 77.5 },
  counter: { x: 33, y: 85.5 },
  door: { x: 11, y: 96 },
  window: { x: 54, y: 64 },
}
const bedroomAisles = {
  rest: [{ x: 60, y: 79 }],
  desk: [{ x: 45, y: 80 }],
  counter: [{ x: 41, y: 86 }],
  door: [{ x: 39, y: 91 }, { x: 26, y: 96 }],
}

function bedroomPath(from, to) {
  if (from === to) return []
  const origin = bedroomAisles[from] || []
  const approach = bedroomAisles[to] || []
  return [...origin.slice().reverse(), ...(from === 'center' || to === 'center' ? [] : [bedroomFloor.center]),
    ...approach, bedroomFloor[to]]
}

function roomWalkDuration(from, to) {
  // 纵向使用全景画布的比例，转弯前后的速度保持一致。
  return Math.max(180, Math.hypot(to.x - from.x, (to.y - from.y) * 9 / 16) * 60)
}

const bedExitFrames = [
  {
    clip: 'bed_raise', label: '撑起上身', hold: 530, cover: { roll: 0, pull: 0.2, lift: 0.55 },
    bed: { x: 44, y: 65, scale: 33 }, full: { x: 74.1, y: 52.7, scale: 17 },
  },
  {
    clip: 'bed_sitting', label: '坐到床沿', hold: 610,
    bed: { x: 47.2, y: 83.3, scale: 33 }, full: { ...bedroomFloor.rest, scale: 18 },
  },
  {
    clip: 'bed_pushing', label: '双脚落地', hold: 430,
    bed: { x: 47.2, y: 85.1, scale: 33 }, full: { ...bedroomFloor.rest, scale: 18 },
  },
  {
    clip: 'bed_upright', label: '站起身', hold: 410,
    bed: { x: 47.2, y: 85.1, scale: 33 }, full: { ...bedroomFloor.rest, scale: 18 },
  },
]

const washStages = [
  { clip: 'wash_brush', label: '刷牙', until: 120_000 },
  { clip: 'wash_rinse', label: '漱口', water: true, until: 148_000 },
  { clip: 'wash_face', label: '洗脸', water: true, until: 203_000 },
  { clip: 'wash_dry', label: '用毛巾擦脸', until: Infinity },
]

function washMotionAt(elapsed) {
  const time = Number.isFinite(elapsed) ? Math.max(0, elapsed) : 0
  const stage = washStages.find(({ until }) => time < until)
  return { ...stage, wait: stage.until - time }
}

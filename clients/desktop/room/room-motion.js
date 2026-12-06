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

const roomActorHeight = 170
const roomActorScreenHeight = 0.40
const roomStepDuration = 440

// 西服侧向图集前两行是一对交替步。坐标是每一帧实际承担重量的鞋底。
const roomWalkContact = [
  [165, 210], [134.5, 211], [129, 211], [126.5, 211],
  [162, 206], [150.5, 210], [125.5, 210], [128.5, 210],
]
const roomPoseRig = {
  idle: { stature: 424, contacts: [[222, 434], [222, 434], [222, 434], [222, 434],
    [222, 433], [222, 433], [222, 432], [222, 433]] },
  walk: { stature: 159, contacts: roomWalkContact, contact: [128, 210] },
  bed_sleep: { stature: 422, contact: [222, 356] },
  bed_phone: { stature: 422, contact: [222, 377] },
  bed_raise: { stature: 570, contact: [313, 494] },
  bed_sitting: { stature: 570, contact: [198.5, 600] },
  bed_pushing: { stature: 570, contact: [314.5, 592] },
  bed_upright: { stature: 570, contact: [287.5, 593] },
  wash_brush: { stature: 594, contact: [316.5, 604] },
  wash_rinse: { stature: 594, contact: [292, 604] },
  wash_face: { stature: 594, contact: [335.5, 604] },
  wash_dry: { stature: 594, contact: [292, 605] },
}
const roomDeskRig = { stature: 409, contact: [174, 212] }

function roomAvatarWidth(height) {
  return height * roomActorScreenHeight * 256 / roomActorHeight
}

function roomPosePlacement(name, frame, width, height, clip) {
  const rig = roomPoseRig[name] || (name.startsWith('bed_desk_') ? roomDeskRig : null)
  const [x, y] = rig?.contacts?.[frame] || rig?.contact || [width / 2, height * clip.anchor]
  const scale = rig ? roomActorHeight / rig.stature : clip.fill * 256 / Math.max(width, height)
  return { x: 128 - x * scale, y: 210.5 - y * scale, scale }
}

function planRoomWalk(origin, waypoints, ratio) {
  const segments = []
  let current = origin
  let length = 0
  for (const end of waypoints) {
    const dx = end.x - current.x
    const dy = end.y - current.y
    const distance = Math.hypot(dx, dy * ratio)
    if (distance) segments.push({ start: current, dx, dy, begin: length, distance })
    length += distance
    current = end
  }
  // 每次换脚的距离来自图集的鞋底行程，再均分这段路程，避免抵达时补滑一截。
  const stance = ((roomWalkContact[0][0] - roomWalkContact[3][0])
    + (roomWalkContact[4][0] - roomWalkContact[7][0])) / 2
  const stride = stance * roomActorScreenHeight * ratio * 100 / roomPoseRig.walk.stature
  const steps = length ? Math.max(1, Math.round(length / stride)) : 0
  return { segments, length, steps, end: current }
}

function sampleRoomWalk(plan, elapsed, direction, firstStep) {
  const step = Math.floor(elapsed / roomStepDuration)
  if (step >= plan.steps) return null
  const phase = Math.min(3, Math.floor((elapsed % roomStepDuration) * 4 / roomStepDuration))
  const frame = ((firstStep + step) % 2) * 4 + phase
  // 跨步帧的前脚在身体前方，落点取这一脚的前段，避免起步时身体先后退。
  const distance = plan.length * (step + 0.82) / plan.steps
  const segment = plan.segments.find(({ begin, distance: span }) => distance < begin + span)
  const progress = (distance - segment.begin) / segment.distance
  return {
    frame,
    step,
    direction: Math.abs(segment.dx) > 0.2 ? Math.sign(segment.dx) : direction,
    point: { x: segment.start.x + segment.dx * progress, y: segment.start.y + segment.dy * progress },
  }
}

const bedExitFrames = [
  {
    clip: 'bed_raise', label: '撑起上身', hold: 530, cover: { roll: 0, pull: 0.2, lift: 0.55 },
    bed: { x: 44, y: 65 }, full: { x: 74.1, y: 52.7 },
  },
  {
    clip: 'bed_sitting', label: '坐到床沿', hold: 610,
    bed: { x: 44, y: 83.3 }, full: bedroomFloor.rest,
  },
  {
    clip: 'bed_pushing', label: '双脚落地', hold: 430,
    bed: { x: 47.2, y: 85.1 }, full: bedroomFloor.rest,
  },
  {
    clip: 'bed_upright', label: '站起身', hold: 410,
    bed: { x: 47.2, y: 85.1 }, full: bedroomFloor.rest,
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

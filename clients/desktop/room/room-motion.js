/* 全景坐标只用作走路。近景里的落点按各自的床沿、椅面和地面单独对齐。 */
const bedroomFloor = {
  center: { x: 51, y: 81 },
  rest: { x: 68.5, y: 74.4 },
  desk: { x: 41, y: 77.5 },
  counter: { x: 33, y: 85.5 },
  door: { x: 7.3, y: 90.7 },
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
const roomFloorDepth = .62
const roomStepDuration = 440
const roomWalkFramesPerStep = 16
const roomWalkClip = {
  asset: 'room-walk.webp', grid: [8, 4], first: 0, frames: roomWalkFramesPerStep * 2,
  fill: 1, anchor: 176 / 192, roomPose: 'room_walk', stepMs: roomStepDuration / roomWalkFramesPerStep,
}
const roomWalkHips = [
  72, 78, 85, 95, 102, 104, 105, 107, 108, 109, 109, 110, 111, 111, 111, 111,
  76, 79, 82, 84, 87, 93, 99, 106, 112, 111, 111, 110, 109, 109, 108, 108,
]

function blendRoomPoint(a, b, t) {
  return { x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t }
}

function roundRoomCorners(origin, waypoints) {
  const route = [origin, ...waypoints].filter((point, i, all) => !i
    || point.x !== all[i - 1].x || point.y !== all[i - 1].y)
  const rounded = []
  for (let i = 1; i < route.length - 1; i++) {
    const corner = route[i]
    const into = blendRoomPoint(corner, route[i - 1], 0.22)
    const out = blendRoomPoint(corner, route[i + 1], 0.22)
    for (let div = 0; div <= 6; div++) {
      const t = div / 6
      rounded.push(blendRoomPoint(blendRoomPoint(into, corner, t), blendRoomPoint(corner, out, t), t))
    }
  }
  if (route.length > 1) rounded.push(route.at(-1))
  return rounded
}

// 西服侧向图集前两行是一对交替步。坐标是每一帧实际承担重量的鞋底。
const roomWalkContact = [
  [165, 210], [134.5, 211], [129, 211], [126.5, 211],
  [162, 206], [150.5, 210], [125.5, 210], [128.5, 210],
]
const roomPoseRig = {
  idle: { stature: 424, contacts: [[222, 434], [222, 434], [222, 434], [222, 434],
    [222, 433], [222, 433], [222, 432], [222, 433]] },
  walk: { stature: 159, contacts: roomWalkContact, contact: [128, 210] },
  room_walk: { stature: 159, contact: [96, 176] },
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
  for (const end of roundRoomCorners(origin, waypoints)) {
    const dx = end.x - current.x
    const dy = end.y - current.y
    const distance = Math.hypot(dx, dy * ratio / roomFloorDepth)
    if (distance) segments.push({ start: current, dx, dy, begin: length, distance })
    length += distance
    current = end
  }
  // 每次换脚的距离来自图集的鞋底行程，再均分这段路程，避免抵达时补滑一截。
  const stance = ((roomWalkContact[0][0] - roomWalkContact[3][0])
    + (roomWalkContact[4][0] - roomWalkContact[7][0])) / 2
  const stride = stance * roomActorScreenHeight * ratio * 100 / roomPoseRig.walk.stature
  const steps = length ? Math.max(1, Math.round(length / stride)) : 0
  return { segments, length, steps, end: current, ratio }
}

function roomPointAlong(plan, fraction) {
  const distance = plan.length * fraction
  const segment = plan.segments.find(({ begin, distance: span }) => distance < begin + span) || plan.segments.at(-1)
  return {
    point: blendRoomPoint(segment.start, { x: segment.start.x + segment.dx, y: segment.start.y + segment.dy },
      Math.min(1, (distance - segment.begin) / segment.distance)),
    dx: segment.dx, dy: segment.dy,
    distance: segment.distance,
  }
}

function sampleRoomWalk(plan, elapsed, direction, firstStep) {
  if (!plan.steps || elapsed >= plan.steps * roomStepDuration) return null
  // A short acceleration at the first and last steps. The body follows arc
  // length continuously, while the foot stays on the floor through its stance.
  const time = Math.max(0, elapsed / (plan.steps * roomStepDuration))
  const ramp = Math.min(0.12, 0.48 / plan.steps)
  const area = t => t < ramp ? t * t / (2 * ramp) : t - ramp / 2
  const progress = (time < 1 - ramp ? area(time) : 1 - ramp - area(1 - time)) / (1 - ramp)
  const cycle = progress * plan.steps
  const step = Math.floor(cycle)
  const phase = cycle - step
  const planted = (firstStep + step) % 2
  const frame = planted * roomWalkFramesPerStep + Math.floor(phase * roomWalkFramesPerStep)
  const travel = roomPointAlong(plan, progress)
  const support = roomPointAlong(plan, (step + 0.57) / plan.steps).point
  const from = roomPointAlong(plan, Math.max(0, (step - .43) / plan.steps)).point
  const to = roomPointAlong(plan, Math.min(1, (step + 1.57) / plan.steps)).point
  const swing = blendRoomPoint(from, to, phase * phase * (3 - 2 * phase))
  const settle = Math.min(1, cycle * 2.5, (plan.steps - cycle) * 2.5)
  const facing = Math.abs(travel.dx / travel.distance) > 0.25 ? Math.sign(travel.dx) : direction
  const relative = (foot, lift, pitch) => ({
    x: (foot.x - travel.point.x) * settle, y: (foot.y - travel.point.y) * settle,
    lift: lift * settle, pitch: pitch * settle,
  })
  const soles = []
  soles[planted] = relative(support, 0, 0)
  soles[1 - planted] = relative(swing, 21 * Math.sin(phase * Math.PI), .21 * facing * Math.sin(phase * Math.PI * 2))
  return {
    frame, step, phase, support, soles, point: travel.point, direction: facing,
    heading: { x: travel.dx / travel.distance, z: travel.dy * plan.ratio / (travel.distance * roomFloorDepth) },
  }
}

function paintRoomStride(ctx, sprite, x, y, w, h, frame, foot) {
  const scale = roomActorHeight / roomPoseRig.room_walk.stature
  const left = 128 - roomWalkHips[frame] * scale
  const top = 210.5 - 176 * scale
  const dx = (foot?.x ?? 0) - (96 - roomWalkHips[frame]) * scale
  const dy = foot?.y ?? 0
  const weight = row => Math.max(0, Math.min(1, (row - 126) / 50))
  ctx.drawImage(sprite, x, y, w, 126, left, top, w * scale, 126 * scale)
  for (let row = 126; row < h; row += 3) {
    const rows = Math.min(3, h - row)
    const before = weight(row)
    const after = weight(row + rows)
    ctx.drawImage(sprite, x, y + row, w, rows, left + before * dx,
      top + row * scale + before * dy, w * scale, rows * scale + (after - before) * dy)
  }
}

const bedExitFrames = [
  {
    clip: 'bed_raise', label: '掀开被子，撑起上身', hold: 530,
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

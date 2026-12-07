/* 全景坐标只用作走路。近景里的落点按各自的床沿、椅面和地面单独对齐。 */
const bedroomFloor = {
  center: { x: 51, y: 81 },
  rest: { x: 68.5, y: 74.4 },
  wardrobe: { x: 85.4, y: 89.4 },
  desk: { x: 39, y: 85 },
  counter: { x: 39, y: 85 },
  door: { x: 24.7, y: 95.6 },
  window: { x: 54, y: 64 },
}
const bedroomAisles = {
  rest: [{ x: 60, y: 79 }],
  wardrobe: [{ x: 70, y: 88 }, { x: 79, y: 89.4 }],
  desk: [{ x: 44, y: 87 }],
  counter: [{ x: 44, y: 87 }],
  door: [{ x: 39, y: 93 }, { x: 31, y: 94.5 }],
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
// Match the standing height to the furniture and floor in each camera plate.
const roomCameraProjection = {
  full: { horizon: 339, floor: 866, stature: 555 },
  bed: { horizon: 350, floor: 801, stature: 514 },
  desk: { horizon: 369, floor: 880, stature: 636 },
  washroom: { horizon: 565, floor: 851, stature: 447 },
}

function roomScaleAt(camera, floor, x = 705) {
  const lens = roomCameraProjection[camera]
  if (!lens) return 941 * roomActorScreenHeight / 570
  const depth = Math.max(.55, Math.min(1.24, (floor - lens.horizon) / (lens.floor - lens.horizon)))
  // The illustrated bathroom has two reference planes: the recessed vanity
  // and the close door jamb. Blend their measured standing scales in between.
  const doorApproach = camera === 'washroom' ? roomWalkEase((x - 705) / (1442 - 705)) : 0
  return (lens.stature + 165 * doorApproach) * depth / 570
}

const bathDoorOpening = [[1533,59],[1618,0],[1672,0],[1672,941],[1546,868],[1533,833]]
const bathDoorHinge = 1545

function roomDoorPoint(x, y, open) {
  const turn = open * 1.36, offset = x - bathDoorHinge
  const depth = 760 / (760 + offset * Math.sin(turn) * 1.32)
  const horizon = 515
  return { x: bathDoorHinge + offset * Math.cos(turn) * depth, y:horizon + (y - horizon) * depth }
}

function roomDoorHandle(open, latch) {
  return roomDoorLeverPoint(-28,2,open,latch)
}

function roomDoorLeverPoint(x,y,open,latch) {
  const angle=-.32*latch, c=Math.cos(angle), s=Math.sin(angle)
  return roomDoorPoint(1625+x*c-y*s,478+x*s+y*c,open)
}
const roomFloorDepth = .62
const roomStepDuration = 440
const roomWalkFramesPerStep = 4
const roomWalkClip = {
  asset: 'makotsu_walk.png', grid: [4, 3], first: 0, frames: roomWalkFramesPerStep * 2,
  fill: 1, anchor: 210.5 / 256, roomPose: 'walk', stepMs: roomStepDuration / roomWalkFramesPerStep,
}

function blendRoomPoint(a, b, t) {
  if (t===0) return a
  if (t===1) return b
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
// Head inclination traced from the two alternating steps in the source art.
const roomWalkLeans = [.045, .026, .041, .067, .075, .054, .037, .044]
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

function roomAvatarWidth(height, camera, floor, x) {
  const stature = roomScaleAt(camera, floor, x) * 570 * height / 941
  return stature * 256 / roomActorHeight
}

function roomPosePlacement(name, frame, width, height, clip) {
  const rig = roomPoseRig[name] || (name.startsWith('bed_desk_') ? roomDeskRig : null)
  const [x, y] = rig?.contacts?.[frame] || rig?.contact || [width / 2, height * clip.anchor]
  const scale = rig ? roomActorHeight / rig.stature : clip.fill * 256 / Math.max(width, height)
  return { x: 128 - x * scale, y: 210.5 - y * scale, scale }
}

function planRoomWalk(origin, waypoints, ratio, camera) {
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
  const midFloor = (origin.y + current.y) * 941 / 200
  const stature = roomScaleAt(camera, midFloor, (origin.x + current.x) * 1672 / 200) * 570
  const stride = .75 * stance * stature / 941 * ratio * 100 / roomPoseRig.walk.stature
  const steps = length ? Math.max(2, Math.round(length / stride)) : 0
  return { segments, length, steps, start:origin, end:current, ratio, camera }
}

function roomPointAlong(plan, fraction) {
  const distance = plan.length * fraction
  const segment = plan.segments.find(({ begin, distance: span }) => distance < begin + span) || plan.segments.at(-1)
  const endpoint={x:segment.start.x+segment.dx,y:segment.start.y+segment.dy}
  return {
    point:fraction>=1 ? plan.end : blendRoomPoint(segment.start,endpoint,(distance-segment.begin)/segment.distance),
    dx: segment.dx, dy: segment.dy,
    distance: segment.distance,
  }
}

function roomWalkEase(value) {
  const t = Math.max(0,Math.min(1,value))
  return t*t*t*(10+t*(-15+6*t))
}

function roomWalkHeadLean(cycle) {
  const frames = roomWalkLeans.length
  const index = Math.floor(cycle * roomWalkFramesPerStep)
  const t = cycle * roomWalkFramesPerStep-index
  const key = offset=>roomWalkLeans[(index+offset+frames)%frames]
  const [p,a,b,n] = [-1,0,1,2].map(key)
  const v=(b-p)/2, w=(n-a)/2
  return a+t*(v+t*(3*(b-a)-2*v-w+t*(2*(a-b)+v+w)))
}

function roomWalkSoles(point, plan, facing) {
  const scale=roomScaleAt(plan.camera,point.y*9.41,point.x*16.72)
  return [-1,1].map(side=>({
    x:point.x+side*facing*12*scale*plan.ratio/9.41,
    y:point.y+side*10*scale/9.41,
  }))
}

function roomWalkStepPoint(plan, index, foot, direction, ends) {
  if (index < 0) return ends.start[foot]
  if (index >= plan.steps-2) return ends.end[foot]
  const track=roomPointAlong(plan,(index+1.21)/plan.steps)
  const facing = Math.abs(track.dx/track.distance)>.25 ? Math.sign(track.dx) : direction
  return roomWalkSoles(track.point,plan,facing)[foot]
}

function sampleRoomWalk(plan, elapsed, direction, firstStep=0, stops={}) {
  if (!plan.steps || elapsed > plan.steps * roomStepDuration) return null
  const time = Math.max(0,elapsed/(plan.steps*roomStepDuration))
  const ramp = Math.min(0.12, 0.48 / plan.steps)
  const area = t => t < ramp ? t * t / (2 * ramp) : t - ramp / 2
  const progress = (time < 1 - ramp ? area(time) : 1 - ramp - area(1 - time)) / (1 - ramp)
  const cycle = progress * plan.steps
  const step = Math.min(plan.steps-1,Math.floor(cycle))
  const phase = cycle - step
  const moving = (firstStep+step)%2
  const authoredCycle = (firstStep%2+cycle)%2
  const frame = Math.floor(authoredCycle * roomWalkFramesPerStep)
  const travel = roomPointAlong(plan, progress)
  const stance = roomPointAlong(plan, (step + .57) / plan.steps)
  const facing = Math.abs(stance.dx/stance.distance)>.25 ? Math.sign(stance.dx) : direction
  const endTrack=roomPointAlong(plan,1)
  const facingAtEnd = stops.facing || (Math.abs(endTrack.dx/endTrack.distance)>.25 ? Math.sign(endTrack.dx) : direction)
  const ends={start:stops.start||roomWalkSoles(plan.start,plan,direction),end:stops.end||roomWalkSoles(plan.end,plan,facingAtEnd)}
  const swing=Math.max(0,Math.min(1,(phase-.09)/.82))
  const fly=swing*swing*(3-2*swing)
  const strength=roomWalkEase(cycle/.42)*roomWalkEase((plan.steps-cycle)/.56)
  const lift=Math.sin(Math.PI*fly)**2 * strength
  const feet=[0,1].map(foot=>{
    if (foot!==moving) return {ground:roomWalkStepPoint(plan,step-1,foot,direction,ends),lift:0,pitch:0}
    const from=roomWalkStepPoint(plan,step-2,foot,direction,ends)
    const to=roomWalkStepPoint(plan,step,foot,direction,ends)
    const distance=Math.hypot((to.x-from.x)/plan.ratio,(to.y-from.y)/roomFloorDepth)
    return {ground:blendRoomPoint(from,to,fly),lift:Math.min(39,distance*4.3)*lift,
      pitch:facing*.20*Math.sin(fly*2*Math.PI)*strength}
  })
  return {
    frame, step, phase, strength, authoredCycle, feet, support:feet[1-moving].ground, point:travel.point,
    finishing:1-roomWalkEase((plan.steps-cycle)/.60),
    direction:facing,
    heading:{x:travel.dx/travel.distance,z:travel.dy*plan.ratio/(travel.distance*roomFloorDepth)},
  }
}

function roomWalkPlacement(frame, foot, scale, facing = 1) {
  const [x, y] = roomWalkContact[frame]
  return { frame, scale, facing, x: foot.x - x * scale * facing, y: foot.y - y * scale }
}

function paintRoomWalkFrame(ctx, sprite, pose) {
  const [columns, rows] = roomWalkClip.grid
  const w = sprite.naturalWidth / columns, h = sprite.naturalHeight / rows
  ctx.save()
  ctx.translate(pose.x, pose.y)
  ctx.scale(pose.facing * pose.scale, pose.scale)
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(sprite, (pose.frame % columns) * w, Math.floor(pose.frame / columns) * h, w, h, 0, 0, w, h)
  ctx.restore()
}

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

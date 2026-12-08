const roomLegSize = { thigh: 130, shin: 123, ankle: 28 }
const roomRigNeck = { stand: objectPoint(278, 142), walk: objectPoint(334, 151) }
const roomProfileSkull = objectPoint(334, 131)
const roomRigMouth = { stand: objectPoint(276, 126), walk: objectPoint(375, 132) }
const roomRigEyes = { stand:objectPoint(277,89), walk:objectPoint(365,109) }
const roomSkullRise = 48
const roomHeadPitchPivot = objectPoint(278, 112)
const roomWipeCheek = objectPoint(254, 114)

// Depths registered to the hairline, eye sockets, nose, jaw and ear.
const roomWipeFace = {
  side: 1,
  x: [216, 237, 254, 271, 291, 312, 331, 355],
  y: [22, 50, 75, 94, 109, 122, 138, 165, 211],
  depth: [
    [-14, -9, -4,  0, -4, -7, -12, -16],
    [-12,  9, 22, 32, 27, 18,  -3, -16],
    [-15, 10, 26, 37, 31, 15,  -5, -18],
    [-16,  9, 23, 36, 30, 13,  -7, -17],
    [-17,  6, 24, 43, 29, 12,  -8, -19],
    [-15,  4, 19, 35, 25,  9,  -9, -17],
    [-12, -1, 13, 25, 12,  3,  -8, -15],
    [ -9, -8,  0,  7,  0, -7, -10, -13],
    [  0,  0,  0,  0,  0,  0,   0,   0],
  ],
  hairRoot: 140,
}
const roomWipeRear = {
  side: -1,
  x: [217, 238, 261, 279, 298, 323, 343],
  y: [20, 48, 76, 110, 151, 185, 220],
  depth: [
    [ -3,  -4,  -7,  -8,  -7,  -4,  -3],
    [ -7, -15, -21, -23, -21, -16,  -7],
    [ -8, -19, -30, -32, -30, -20,  -8],
    [-10, -19, -28, -30, -28, -21, -10],
    [ -8, -14, -22, -24, -22, -16,  -8],
    [ -3,  -7, -10, -12, -10,  -7,  -3],
    [  0,   0,   0,   0,   0,   0,   0],
  ],
  hairRoot: 113,
}

const roomRigBody = {
  stand: {
    origin: objectPoint(281, 592),
    shoulders: [objectPoint(240, 174), objectPoint(319, 174)],
    hips: [objectPoint(259, 312), objectPoint(301, 312)],
    soles: [objectPoint(255, 592), objectPoint(307, 592)],
  },
  walk: {
    origin: objectPoint(347, 592),
    shoulders: [objectPoint(361, 176), objectPoint(328, 187)],
    hips: [objectPoint(354, 311), objectPoint(347, 318)],
    soles: [objectPoint(347, 588), objectPoint(347, 596)],
  },
  chair: {
    origin: objectPoint(201.5, 552),
    shoulders: [objectPoint(247, 177), objectPoint(333, 177)],
    hips: [objectPoint(255, 342), objectPoint(302, 343)],
    soles: [objectPoint(177, 550), objectPoint(216, 554)],
  },
}
const roomRigSides = ['left', 'right']
const roomBootOrigins = [objectPoint(253, 593), objectPoint(320, 593)]

function roomNightShoulderBind(profile, index) {
  return objectPoint((profile ? [352,336] : [245,321])[index],164)
}

function roomAxialVector(x, y, turn, rear, depth = 0) {
  if (!rear) return rotateArmPoint(x, y, turn)
  const c = Math.cos(turn), s = Math.sin(turn)
  return { x, y: y * c + depth * s, z: depth * c - y * s }
}

function roomHipPoint(pose, point) {
  const pivot = pose.bindPelvis
  const offset = roomAxialVector(point.x - pivot.x, point.y - pivot.y, pose.hipTurn, pose.rear)
  return objectPoint(pivot.x + offset.x + pose.hipShift.x,
    pivot.y + offset.y + pose.hipShift.y + pose.drop)
}

function roomAxisLink(previous, bind, turn, rear) {
  const offset = roomAxialVector(bind.x - previous.bind.x, bind.y - previous.bind.y,
    (previous.turn + turn) / 2, rear)
  const joint = objectPoint(previous.joint.x + offset.x, previous.joint.y + offset.y)
  if (rear) joint.z = (previous.joint.z || 0) + offset.z
  return { bind, turn, joint }
}

function roomSpineAxis(pose) {
  const base = pose.bindPelvis, neck = roomRigNeck[pose.view]
  const x = pose.profile ? [-6, -1, -8, -3] : [0, 0, 0, 0]
  const axis = [{ bind: base, joint: roomHipPoint(pose, base), turn: pose.hipTurn }]
  const levels = [[.13, .08], [.34, .33], [.59, .65], [.83, .91], [1, 1]]
  for (const [i, [height, weight]] of levels.entries()) {
    const bind = objectBlend(base, neck, height)
    bind.x += x[i] || 0
    axis.push(roomAxisLink(axis.at(-1), bind, pose.hipTurn + pose.spineTurn * weight, pose.rear))
  }
  return axis.reverse()
}

function roomNightSpineAxis(pose) {
  const base = pose.bindPelvis, neck = roomRigNeck[pose.view]
  const axis = [{bind:base,joint:roomHipPoint(pose,base),turn:pose.hipTurn}]
  const lumbar = pose.spineTurn
  const cervical = objectClamp(pose.headTurn*.22,-.12,.12)
  // The pelvis and rib cage each hold one orientation. Only the short waist
  // section spreads the change in pitch, with a separate cervical pivot.
  const levels = [[.19,0],[.29,lumbar*.19],[.41,lumbar*.81],[.47,lumbar],
    [.66,lumbar],[.86,lumbar],[.94,lumbar+cervical*.48],[1,lumbar+cervical]]
  for (const [height,bend] of levels) {
    const bind=objectBlend(base,neck,height)
    axis.push(roomAxisLink(axis.at(-1),bind,pose.hipTurn+bend,pose.rear))
  }
  return axis.reverse()
}

function roomHemAxis(pose) {
  const hip = pose.bindPelvis
  const motion = Math.sin(pose.at / 575) * .074
  const sweep = pose.stride * (.17 + .12 * Math.sin(pose.cycle*2*Math.PI))
  const lying = pose.bed ? objectEase(-pose.hipTurn / .91) : 0
  const seated = pose.seat * (pose.profile ? .99 : .41)
  const levels = [[38, .57], [82, .20], [133, .04], [242, 0]]
  const axis = [pose.spine.at(-1)]
  let previousHeight = 0
  for (const [height, weight] of levels) {
    const bind = objectPoint(hip.x, hip.y + height)
    const bend = pose.hipTurn*(weight+(1-weight)*lying)+(motion-sweep-seated*(1-height/289))*(1-weight)
    const section = roomAxisLink(axis.at(-1), bind, bend, pose.rear)
    // Cloth across the lap turns away from the camera while the hem hangs down.
    const compression = pose.seat*(pose.profile ? .41 : .46) + pose.stride*.09
    section.joint.y -= compression * (height-previousHeight)
    section.compression = compression
    if (pose.profile) {
      section.crossTurn = bend * (1 - .70 * pose.seat * objectEase(height / 140))
    }
    axis.push(section)
    previousHeight = height
  }
  return [...pose.spine, ...axis.slice(1)]
}

function roomAxisTangent(axis, i) {
  const from = axis[Math.max(0, i - 1)].bind, to = axis[Math.min(axis.length - 1, i + 1)].bind
  return (to.x - from.x) / (to.y - from.y)
}

function roomCurve(a, b, v, w, t) {
  const blend = t * t * (3 - 2 * t)
  return a + (b - a) * blend + t * (1 - t) * ((1 - t) * v - t * w)
}

function roomAxisPoint(axis, point, rear) {
  const end = axis.findIndex(node => node.bind.y >= point.y)
  if (end <= 0) {
    const anchor = end === 0 ? axis[0] : axis.at(-1)
    const offset = roomAxialVector(point.x - anchor.bind.x, point.y - anchor.bind.y,
      anchor.crossTurn ?? anchor.turn, rear)
    return objectPoint(anchor.joint.x + offset.x, anchor.joint.y + offset.y)
  }
  const a = axis[end - 1], b = axis[end]
  const height = b.bind.y - a.bind.y, t = (point.y - a.bind.y) / height
  const da = roomAxisTangent(axis, end - 1) * height, db = roomAxisTangent(axis, end) * height
  const ra = roomAxialVector(da, height, a.turn, rear), rb = roomAxialVector(db, height, b.turn, rear)
  const flatten = (b.compression || 0) * height
  const center = roomCurve(a.bind.x, b.bind.x, da, db, t)
  const aCross = a.crossTurn ?? a.turn, bCross = b.crossTurn ?? b.turn
  const gutter = roomAxialVector(point.x - center, 0, aCross + (bCross - aCross) * objectEase(t), rear)
  return objectPoint(roomCurve(a.joint.x, b.joint.x, ra.x, rb.x, t) + gutter.x,
    roomCurve(a.joint.y, b.joint.y, ra.y - flatten, rb.y - flatten, t) + gutter.y)
}

function roomHeadAttachment(pose) {
  const neck = roomRigNeck[pose.view]
  const turn = pose.hipTurn + pose.spineTurn + pose.headTurn
  if (pose.profile) return { bind: roomProfileSkull, joint: roomAxisPoint(pose.spine, roomProfileSkull, false), turn }
  if (!pose.rear) return { bind: neck, joint: pose.neck, turn }
  const bind = objectPoint(neck.x, neck.y - roomSkullRise)
  const offset = roomAxialVector(0, -roomSkullRise, turn, true)
  const joint = objectPoint(pose.neck.x, pose.neck.y + offset.y)
  return { bind, joint, turn: 0, pitch: pose.headPitch }
}

function roomMeshInterval(axis, value) {
  const end = axis.findIndex(knot => knot >= value)
  const last = end < 0 ? axis.length - 1 : Math.max(1, end)
  const first = last - 1
  return [first, last, objectClamp((value - axis[first]) / (axis[last] - axis[first]))]
}

function roomPitchedHeadPoint(point, pitch, surface) {
  const end = surface.y.at(-1)
  if (!pitch || point.y >= end) return point
  const [left, right, u] = roomMeshInterval(surface.x, point.x)
  const [top, bottom, v] = roomMeshInterval(surface.y, point.y)
  const above = surface.depth[top][left] * (1 - u) + surface.depth[top][right] * u
  const below = surface.depth[bottom][left] * (1 - u) + surface.depth[bottom][right] * u
  const depth = above * (1 - v) + below * v
  const weight = 1 - objectEase((point.y - surface.hairRoot) / (end - surface.hairRoot))
  const { x, y } = roomHeadPitchPivot
  const rotated = roomAxialVector(point.x - x, point.y - y, pitch * weight, true, depth)
  const distance = 760
  const scale = (distance - surface.side * depth) / (distance - surface.side * rotated.z)
  return objectPoint(x + rotated.x * scale, y + rotated.y * scale)
}

function roomHeadPoint({ bind, joint, turn, pitch }, point) {
  const local = roomPitchedHeadPoint(point, pitch, roomWipeFace)
  const offset = rotateArmPoint(local.x - bind.x, local.y - bind.y, turn)
  return objectPoint(joint.x + offset.x, joint.y + offset.y)
}

function roomActorPose(state, at) {
  const scale = state.actorScale ?? roomScaleAt(state.camera, state.floorY ?? state.point.y, state.point.x)
  const seat = objectClamp(state.seat || 0)
  const nightwear = Boolean(state.outfit && state.outfit!=='coat' || state.wardrobeLayers?.coat<1)
  const profile = Boolean(state.profile)
  const rear = !profile && Boolean(state.rear)
  const facing = profile ? state.facing || 1 : !rear && state.facing === 1 ? -1 : 1
  const view = profile ? 'walk' : 'stand', body = roomRigBody[view]
  const seatedOrigin = profile ? objectPoint(413, 552) : roomRigBody.chair.origin
  const hipTurn = state.posture?.hip || 0
  const spineBend = (state.posture?.spine || 0) + objectClamp((state.lean || 0) / 230, -.24, .24)
  const spineTurn = nightwear ? objectClamp(spineBend,-.36,.43) : spineBend
  const headTurn = nightwear ? objectClamp(state.posture?.head||0,-.50,.50) : state.posture?.head || 0
  const bindPelvis = objectBlend(body.hips[0], body.hips[1], .5)
  const origin = state.soles ? bindPelvis : objectBlend(body.origin, seatedOrigin, seat)
  const chairPelvis = objectBlend(roomRigBody.chair.hips[0], roomRigBody.chair.hips[1], .5)
  const seatedShift = objectPoint((chairPelvis.x - bindPelvis.x) * seat,
    (chairPelvis.y - bindPelvis.y) * seat)
  const hipShift = state.soles ? objectPoint(0, 0)
    : objectPoint(seatedShift.x - (rear ? 0 : hipTurn * 40), seatedShift.y)
  const place = local => objectPoint(state.point.x + (local.x - origin.x) * scale * facing,
    state.point.y + (local.y - origin.y) * scale)
  const legs = roomRigSides.map((name, index) => {
    const chairSole = profile ? objectPoint(seatedOrigin.x + (index ? 13 : -13), index ? 549 : 554)
      : roomRigBody.chair.soles[index]
    const atRest = objectBlend(body.soles[index], chairSole, seat)
    const stagger = profile && state.posture ? (index === 0 ? -8 : 8) : 0
    const pinned = state.soles?.[index]
    const sole = pinned ? objectPoint(origin.x + (pinned.x - state.point.x) * facing / scale,
      origin.y + (pinned.y - state.point.y) / scale)
      : objectPoint(atRest.x + stagger, atRest.y)
    const rotation = state.solePitch?.[index] || 0
    const pitch = (nightwear && !state.bedSupport ? objectClamp(rotation,-.44,.68) : rotation) * facing
    const freeAnkle = nightwear ? objectEase(state.walk
      ? (state.walk.feet?.[index]?.lift || 0)/12 : Math.abs(rotation)/.12) : 0
    const ankleOffset = rotateArmPoint(profile ? -5 : index === 0 ? 4 : -4, -roomLegSize.ankle, pitch)
    const socket = objectBlend(body.hips[index], roomRigBody.chair.hips[index], seat)
    const restSocket = state.soles ? body.hips[index] : objectPoint(socket.x - seatedShift.x,socket.y - seatedShift.y)
    const hip = roomHipPoint({ bindPelvis, hipTurn, hipShift, drop: 0 }, restSocket)
    const depth = state.soleDepth || !profile && state.soles ? roomFloorDepth : 0
    const z = state.soleDepth?.[index] || 0
    const ankle = { x:sole.x + ankleOffset.x, y:sole.y + ankleOffset.y - z*depth, z }
    const front = (index === 0 ? -.09 : .09) * (1 - seat) + (index ? .12 : -.12) * seat
    const headingWeight = state.walk?.rest ? 1 - state.walk.finishing : 1
    const forward = state.kneeAim ?? (state.walk ? { x:1 - (1 - Math.max(.36,Math.abs(state.walk.heading.x))) * headingWeight,
      z:state.walk.heading.z * headingWeight }
      : profile ? { x: 1, z: 0 } : { x: front, z: Math.sqrt(1 - front ** 2) })
    return { name, hip, sole, pitch, ankle, forward, depth,
      upper: roomLegSize.thigh, lower: roomLegSize.shin, nightwear,freeAnkle }
  })
  const knee = state.posture?.knee ?? .07
  const supportCorrection = legs.map(leg => {
    const span = Math.hypot(leg.upper + leg.lower * Math.cos(knee), leg.lower * Math.sin(knee))
    const dx = leg.ankle.x - leg.hip.x
    return leg.ankle.y - leg.hip.y - Math.sqrt(Math.max(0, span ** 2 - dx ** 2 - leg.ankle.z ** 2))
  })
  const drop = state.bedSupport ? 0
    : state.walk ? 2.5*Math.log(1+supportCorrection.reduce((sum,value)=>sum+Math.exp(value/2.5),0))
    : state.soles ? (nightwear?Math.max(0,...supportCorrection):0) : Math.max(seat>.20?0:-Infinity,...supportCorrection)
  const pose = { scale, facing, origin, drop, bindPelvis, hipShift, hipTurn, spineTurn, headTurn, place,
    headPitch:state.headPitch||0, at, legs, seat, profile, rear, view, point:state.point,
    outfit:state.outfit || 'coat', eyesClosed:state.eyesClosed || 0,
    bed:state.camera==='bed', stride:state.walk?.strength||0, cycle:state.walk?.cycle||0,
    wardrobeLayers:state.wardrobeLayers,shirtWear:state.shirtWear,nightwear,bedSupport:state.bedSupport }
  pose.nearArm = profile && facing < 0 ? 'left' : 'right'
  pose.spine = nightwear ? roomNightSpineAxis(pose) : roomSpineAxis(pose)
  pose.hem = roomHemAxis(pose)
  pose.trousers = legs.map(leg => roomTrouserMesh(leg, drop, profile ? 29 : 28))
  pose.neck = pose.spine[0].joint
  pose.head = roomHeadAttachment(pose)
  pose.mouth = place(roomHeadPoint(pose.head, roomRigMouth[view]))
  pose.eyes = place(roomHeadPoint(pose.head, roomRigEyes[view]))
  if (state.id === 'wipe') pose.cheek = place(roomHeadPoint(pose.head, roomWipeCheek))
  pose.shoulder = side => {
    const index = (!profile && facing < 0) || pose.nearArm === 'left' ? 1 - side : side
    const bind = pose.nightwear ? roomNightShoulderBind(profile,index) : body.shoulders[index]
    return place(roomAxisPoint(pose.spine, bind, pose.rear))
  }
  return pose
}

function solveRoomKnee(leg, drop) {
  const hip = objectPoint(leg.hip.x, leg.hip.y + drop)
  const dx = leg.ankle.x - hip.x, dy = leg.ankle.y - hip.y, dz = leg.ankle.z
  const distance = Math.max(.001, Math.hypot(dx, dy, dz))
  const minSpan = leg.nightwear ? Math.hypot(leg.upper+leg.lower*Math.cos(2.53),leg.lower*Math.sin(2.53)) : 0
  const span = objectClamp(distance,minSpan,leg.upper+leg.lower)
  const along = (leg.upper ** 2 - leg.lower ** 2 + span ** 2) / (2 * span)
  const flex = Math.sqrt(Math.max(0, leg.upper ** 2 - along ** 2))
  const u = { x: dx / distance, y: dy / distance, z: dz / distance }
  const ahead = leg.forward.y || 0
  const dot = leg.forward.x*u.x+ahead*u.y+leg.forward.z*u.z
  const v = { x:leg.forward.x-dot*u.x, y:ahead-dot*u.y, z:leg.forward.z-dot*u.z }
  const amount = flex / Math.max(.001, Math.hypot(v.x, v.y, v.z))
  return { hip, knee: { x: hip.x + along * u.x + amount * v.x, y: hip.y + along * u.y + amount * v.y,
    z: along * u.z + amount * v.z } }
}

function paintRoomPart(ctx, atlas, name, x = 0, y = 0) {
  const [sx, sy, left, top, w, h] = roomRigParts[name]
  ctx.drawImage(atlas, sx, sy, w, h, left + x, top + y, w, h)
}

function clothAxis(from, to) {
  const length = Math.max(.001, objectDistance(from, to))
  return objectPoint((to.x - from.x) / length, (to.y - from.y) / length)
}

function clothTriangle(ctx, atlas, region, corners, source, span, { overlap = 1.3, acrossWidth } = {}) {
  const [sx, sy, , , w, h] = region
  const [at, across, along] = corners
  const width = acrossWidth ?? (source.x === 0 ? w : -w)
  const ax = (across.x - at.x) / width, ay = (across.y - at.y) / width
  const bx = (along.x - at.x) / span, by = (along.y - at.y) / span
  const winding = Math.sign(ax * by - ay * bx)
  if (!winding) return
  const edges = corners.map((point, i) => clothAxis(point, corners[(i + 1) % 3]))
  ctx.save()
  ctx.beginPath()
  for (const [i, point] of corners.entries()) {
    const end = edges[(i + 2) % 3], start = edges[i]
    const pad = Math.sign(width * span) * winding * overlap / Math.max(.004, 1 + end.x * start.x + end.y * start.y)
    ctx.lineTo(point.x + (end.y + start.y) * pad, point.y - (end.x + start.x) * pad)
  }
  ctx.closePath()
  ctx.clip()
  ctx.transform(ax, ay, bx, by, at.x - ax * source.x - bx * source.y, at.y - ay * source.x - by * source.y)
  ctx.drawImage(atlas, sx, sy, w, h, 0, 0, w, h)
  ctx.restore()
}

function paintRoomPitchedHead(ctx, atlas, name, pitch, surface) {
  const region = roomRigParts[name]
  const [sx, sy, left, top, w, h] = region
  const bottom = top + h, bendEnd = Math.min(bottom, surface.y.at(-1))
  const columns = [left, ...surface.x.filter(x => x > left && x < left + w), left + w]
  const rows = [top, ...surface.y.filter(y => y > top && y < bendEnd), bendEnd]
  const vertices = rows.map(y => columns.map(x => roomPitchedHeadPoint(objectPoint(x, y), pitch, surface)))
  paintRoomGrid(ctx, atlas, region, vertices, rows.map(y => y - top), columns.map(x => x - left), .46)
  if (bendEnd < bottom) {
    const hang = bendEnd - 1
    ctx.drawImage(atlas, sx, sy + hang - top, w, bottom - hang, left, hang, w, bottom - hang)
  }
}

function paintRoomGrid(ctx, atlas, region, vertices, rows, columns, overlap) {
  for (let i = 1; i < rows.length; i++) {
    const top = rows[i - 1], bottom = rows[i]
    for (let j = 1; j < columns.length; j++) {
      const start = columns[j - 1], end = columns[j]
      const a = vertices[i - 1][j - 1], b = vertices[i - 1][j]
      const c = vertices[i][j - 1], d = vertices[i][j]
      clothTriangle(ctx, atlas, region, [a, b, c], objectPoint(start, top), bottom - top,
        { acrossWidth: end - start, overlap })
      clothTriangle(ctx, atlas, region, [d, c, b], objectPoint(end, bottom), top - bottom,
        { acrossWidth: start - end, overlap })
    }
  }
}

function paintRoomWashcloth(ctx, image, position, at, motion, wet) {
  const { naturalWidth: w, naturalHeight: h } = image
  const { rows, columns, vertices } = roomWashclothMesh(position, motion, at, wet)
  ctx.save()
  if (wet) ctx.filter = 'brightness(' + (1 - wet * .17) + ')'
  paintRoomGrid(ctx, image, [0, 0, 0, 0, w, h], vertices, rows.map(t => t * h), columns.map(t => t * w), .43)
  ctx.restore()
}
function roomTrouserMesh(leg, drop, halfWidth) {
  const { hip, knee } = solveRoomKnee(leg, drop)
  const onPlate = p => objectPoint(p.x, p.y + p.z * leg.depth)
  const joint = onPlate(knee), ankle = onPlate(leg.ankle)
  const upper = clothAxis(hip, joint), lower = clothAxis(joint, ankle)
  const thigh = objectDistance(hip, joint), shin = objectDistance(joint, ankle)
  const angle = Math.acos(objectClamp(upper.x * lower.x + upper.y * lower.y, -1, 1))
  const radius = Math.max(.001, Math.min(halfWidth * (1.1 + .68 * angle), .48 * Math.min(thigh, shin)))
  const before = objectPoint(joint.x - radius * upper.x, joint.y - radius * upper.y)
  const after = objectPoint(joint.x + radius * lower.x, joint.y + radius * lower.y)
  const rows = [0, .14, .28, .36, .43, .49, .54, .60, .67, .78, .90, 1]
  const vertices = rows.map(t => {
    const offset = (t - .51) * (t < .51 ? (thigh + 21) / .51 : (shin + 18) / .49)
    const bend = objectClamp((offset + radius) / (2 * radius))
    // Follow a rounded knee between the two straight seams. A tangent-based
    // cross section keeps the near fold continuous through the seated bend.
    const a = objectBlend(before, joint, bend), b = objectBlend(joint, after, bend)
    const tangent = clothAxis(a, b)
    const center = objectBlend(a, b, bend)
    const extension = offset + radius * (1 - 2 * bend)
    const x = center.x + tangent.x * extension, y = center.y + tangent.y * extension
    const nx = halfWidth * tangent.y, ny = -halfWidth * tangent.x
    return [objectPoint(x - nx, y - ny), objectPoint(x + nx, y + ny)]
  })
  return { rows, vertices, hip, knee:joint, ankle }
}

function roomSleeveMesh({ shoulder, elbow, wrist }, scale, width = 48, height = 199) {
  const upper = clothAxis(shoulder, elbow), lower = clothAxis(elbow, wrist)
  const shoulderRow = 14, elbowRow = shoulderRow + roomArmSize.upper
  const wristRow = elbowRow + roomArmSize.fore
  const rows = [0, shoulderRow, 48, 79, 96, elbowRow, 122, 148, 173, wristRow, height]
  const a = Math.atan2(upper.y, upper.x), b = Math.atan2(lower.y, lower.x)
  const turn = Math.atan2(Math.sin(b - a), Math.cos(b - a))
  const vertices = rows.map(row => {
    const preceding = row <= elbowRow
    const root = preceding ? shoulder : elbow
    const end = preceding ? elbow : wrist
    const amount = preceding ? (row - shoulderRow) / roomArmSize.upper : (row - elbowRow) / roomArmSize.fore
    const center = objectBlend(root,end,amount)
    const cap = 15*scale*(1-objectEase(row/shoulderRow))
    center.x -= upper.x * cap
    center.y -= upper.y * cap
    const angle = a + turn * objectEase((row - elbowRow + 18) / 36)
    const radius = .98+.09*Math.cos(row/height*Math.PI*2)
    const half = width * scale * radius / 2
    const nx = Math.sin(angle) * half, ny = -Math.cos(angle) * half
    return [objectPoint(center.x - nx, center.y - ny), objectPoint(center.x + nx, center.y + ny)]
  })
  return { rows, vertices }
}

function roomMeshBelow(rows, vertices, boundary) {
  const [low,high,t] = roomMeshInterval(rows,boundary)
  if (t === 1) return {rows:rows.slice(high),vertices:vertices.slice(high)}
  const first = vertices[low].map((point,i)=>objectBlend(point,vertices[high][i],t))
  return {rows:[boundary,...rows.slice(high)],vertices:[first,...vertices.slice(high)]}
}

function roomNightwearSegment(from,to,length) {
  const dx=to.x-from.x, dy=to.y-from.y
  return {from,angle:Math.atan2(dy,dx)-Math.PI/2,axisScale:Math.hypot(dx,dy)/length}
}

function paintNightwearSegment(ctx,art,name,segment,scale,mirror=false,start=-Infinity,end=Infinity) {
  const [sx,sy,x,y,w,h]=roomFittedNightwear[name]
  const lo=Math.max(y,start), hi=Math.min(y+h,end)
  if (segment.axisScale<.001 || hi<=lo) return
  ctx.save()
  ctx.translate(segment.from.x,segment.from.y)
  ctx.rotate(segment.angle)
  ctx.scale(scale*(mirror?-1:1),segment.axisScale)
  ctx.drawImage(art,sx,sy+lo-y,w,hi-lo,x,lo,w,hi-lo)
  ctx.restore()
}

function paintRoomSleeve(ctx,atlas,arm,scale,side='left',outfit='coat',fitted,layers,
    profile=false,section='all') {
  const coat=roomRigParts['sleeve_'+side]
  const material=(width,start=0)=>{
    const [,,,,w,h]=coat
    const {rows,vertices}=roomSleeveMesh(arm,scale,width,h)
    const range=start?roomMeshBelow(rows,vertices,start*h):{rows,vertices}
    paintRoomGrid(ctx,atlas,coat,range.vertices,range.rows,[0,w],1.1)
  }
  if (!fitted || outfit==='coat' && !(layers?.coat<1)) {
    material(coat[4])
    return
  }
  const prefix=profile?'side':'front'
  const upper=roomNightwearSegment(arm.shoulder,arm.elbow,roomNightArmSize.upper)
  const mirror=side==='right'
  const shirt = layers?.shirt || 0
  const from = section==='distal'?20:-Infinity, to = section==='root'?21:Infinity
  // The shoulder cap sits below the straps. The lower arm may reach over
  // clothing and rotates on its own elbow axis.
  if (shirt<.98) paintNightwearSegment(ctx,fitted,prefix+'UpperArm',upper,scale,mirror,from,to)
  const sleeveEdge = (1-shirt)*193-14
  if (shirt>0) paintNightwearSegment(ctx,fitted,'shirtUpperArm',upper,scale,mirror,Math.max(from,sleeveEdge),to)
  if (section==='root') return
  const forearm=roomNightwearSegment(arm.elbow,arm.wrist,roomNightArmSize.fore)
  if (shirt<.98) paintNightwearSegment(ctx,fitted,prefix+'Forearm',forearm,scale,mirror)
  if (shirt>0) paintNightwearSegment(ctx,fitted,'shirtForearm',forearm,scale,mirror,
    sleeveEdge-roomNightArmSize.upper)
  if (layers?.coat>.03) material(coat[4],1-layers.coat)
}

function paintRoomBoot(ctx, atlas, pose, index) {
  const leg = pose.legs[index]
  ctx.save()
  ctx.translate(leg.sole.x, leg.sole.y)
  ctx.rotate(leg.pitch)
  if (pose.desktopWardrobe?.id === 'coat-knit') ctx.scale(1,1.45)
  if (pose.profile) paintRoomPart(ctx, atlas, 'walk_boot_' + leg.name)
  else {
    const origin = roomBootOrigins[index]
    ctx.scale(.74, .91)
    paintRoomPart(ctx, atlas, 'stand_boot_' + leg.name, -origin.x, -origin.y)
  }
  ctx.restore()
}

function paintRoomLeg(ctx, atlas, pose, index) {
  const leg = pose.legs[index]
  const region = roomRigParts[pose.view + '_trouser_' + leg.name]
  const [,,,,w,h] = region
  const {rows,vertices} = pose.trousers[index]
  paintRoomGrid(ctx,atlas,region,vertices,rows.map(t=>t*h),[0,w],.8)
  paintRoomBoot(ctx,atlas,pose,index)
}

function roomNightwearFoot(pose,index) {
  const leg=pose.legs[index]
  const {knee,ankle}=pose.trousers[index]
  const shank=roomNightwearSegment(knee,ankle,leg.lower)
  const relative=Math.atan2(Math.sin(leg.pitch-shank.angle),Math.cos(leg.pitch-shank.angle))
  const hinge=objectClamp(relative,-.46,.68)
  return {joint:ankle,angle:leg.pitch+(hinge-relative)*leg.freeAnkle,
    pivot:objectPoint(pose.profile?-5:index===0?4:-4,-roomLegSize.ankle)}
}

function paintSleepLeg(ctx,fitted,atlas,pose,index) {
  const leg=pose.legs[index]
  const {hip,knee,ankle}=pose.trousers[index]
  const prefix=pose.profile?'side':'front'
  const mirror=!pose.profile && index===0
  const wardrobe=pose.desktopWardrobe
  const stocking=desktopStockingStart[wardrobe?.id]??pose.wardrobeLayers?.stockings[index]??1
  const thigh=roomNightwearSegment(hip,knee,leg.upper)
  const calf=roomNightwearSegment(knee,ankle,leg.lower)
  ctx.save()
  if (index===0 && pose.profile) ctx.filter='brightness(.94)'
  ctx.save()
  const foot=roomNightwearFoot(pose,index)
  ctx.translate(foot.joint.x,foot.joint.y)
  ctx.rotate(foot.angle)
  ctx.translate(-foot.pivot.x,-foot.pivot.y)
  if (mirror) ctx.scale(-1,1)
  paintFittedPart(ctx,fitted,prefix+'Foot'+(stocking<.98?'Stocking':''))
  ctx.restore()
  paintNightwearSegment(ctx,fitted,prefix+'Thigh',thigh,1,mirror)
  paintNightwearSegment(ctx,fitted,prefix+'Shin',calf,1,mirror)
  const covered=stocking*(leg.upper+leg.lower)
  if (covered<leg.upper) {
    paintNightwearSegment(ctx,fitted,prefix+'ThighStocking',thigh,1,mirror,Math.max(.08*leg.upper,covered))
  }
  if (stocking<.98) {
    const cuff=Math.max(-9,covered-leg.upper)
    paintNightwearSegment(ctx,fitted,prefix+'ShinStocking',calf,1,mirror,cuff)
    const section=covered<leg.upper?thigh:calf
    const cuffAt=covered<leg.upper?Math.max(.08*leg.upper,covered):cuff
    const material=roomFittedNightwear[prefix+(covered<leg.upper?'Thigh':'Shin')]
    const position=cuffAt-material[3]
    if (position>=0 && position+2<=material[5]) {
      const cuffName=prefix+(covered<leg.upper?'Thigh':'Shin')+'Stocking'
      ctx.save()
      ctx.filter='brightness(1.33)'
      paintNightwearSegment(ctx,fitted,cuffName,section,1,mirror,cuffAt,cuffAt+2)
      ctx.restore()
    }
  }
  if (wardrobe) paintDesktopLegDetails(ctx,pose,index,thigh,covered)
  ctx.restore()
  if (pose.wardrobeLayers?.boots[index] || ['coat-knit','coat-punk','coat-mesh'].includes(wardrobe?.id)) {
    paintRoomBoot(ctx,atlas,pose,index)
  }
}

function roomSpineRows(axis, y, h) {
  const rows = [0, .09, .18, .28, .34, .39, .44, .50, .56, .62, .68, .76, .85, 1].map(t => h * t)
  for (const node of axis) {
    const knot = node.bind.y - y
    if (knot > 2 && knot < h - 2 && rows.every(row => Math.abs(row - knot) > 2)) rows.push(knot)
  }
  return rows.sort((a, b) => a - b)
}

function paintRoomSpineMesh(ctx, atlas, name, axis, rear, region = roomRigParts[name]) {
  const [, , x, y, w, h] = region
  const rows = roomSpineRows(axis, y, h)
  const vertices = rows.map(offset => [
    roomAxisPoint(axis, objectPoint(x, y + offset), rear),
    roomAxisPoint(axis, objectPoint(x + w, y + offset), rear),
  ])
  paintRoomGrid(ctx, atlas, region, vertices, rows, [0, w], 1.3)
}

function roomTrouserFront(vertices, y) {
  let front = -Infinity
  for (let i = 1; i < vertices.length; i++) {
    for (const side of [0, 1]) {
      const a = objectBlend(vertices[i - 1][side], vertices[i - 1][1 - side], .08)
      const b = objectBlend(vertices[i][side], vertices[i][1 - side], .08)
      if ((a.y <= y && y < b.y) || (b.y <= y && y < a.y)) {
        front = Math.max(front, a.x + (b.x - a.x) * (y - a.y) / (b.y - a.y))
      }
    }
  }
  return front
}

function roomProfileCoatMesh(pose, region) {
  const [, , x, y, w, h] = region
  const rows = roomSpineRows(pose.hem, y, h)
  const columns = [0, .50, .72, .82, .90, 1].map(u => u * w)
  const seam = roomProfileCoatSeam
  const vertices = rows.map(row => {
    const [a, b, t] = roomMeshInterval(seam.rows, row)
    const trim = seam.columns[a] + (seam.columns[b] - seam.columns[a]) * t
    const onAxis = column => roomAxisPoint(pose.hem, objectPoint(x + column, y + row), false)
    const lapY = onAxis(.64 * w).y
    const level = pose.seat * objectEase((row - 112) / 110)
    const place = column => {
      const point = onAxis(column)
      point.y += (lapY - point.y) * level
      return point
    }
    const flex = objectEase((row - 175) / 63)
    if (!flex) return columns.map(place)
    const near = place(trim), far = place(w - 4)
    const nearLeg = roomTrouserFront(pose.trousers[1].vertices, near.y)
    const farLeg = Math.max(...pose.trousers.map(leg => roomTrouserFront(leg.vertices, far.y)))
    const nearPush = flex * Math.max(0, nearLeg - near.x - 6 - 10 * pose.seat)
    const gapReduction = (far.x - near.x) * .56 * flex
    const farPush = Math.max(nearPush - gapReduction, flex * Math.max(0, farLeg - far.x + 3))
    return columns.map(column => {
      const point = place(column)
      // Ease the outer coat over the near thigh. Keep the far edge past both
      // knees so a leading trouser leg appears between the two cloth panels.
      const overThigh = objectEase((column - .50 * w) / (trim - .50 * w - 12))
      const acrossOpening = objectClamp((column - trim - 5) / (w - trim - 5))
      point.x += nearPush * overThigh + (farPush - nearPush) * acrossOpening
      return point
    })
  })
  return { rows, columns, vertices }
}

function paintRoomProfileCoat(ctx, atlas, pose, name) {
  const region = roomRigParts[name]
  const { rows, columns, vertices } = pose.profileCoat ??= roomProfileCoatMesh(pose, region)
  const seam = roomProfileCoatSeam
  const allColumns = columns.map((_, i) => i)
  const paint = (start, end, indices) => paintRoomGrid(ctx, atlas, region,
    vertices.slice(start, end + 1).map(points => indices.map(i => points[i])),
    rows.slice(start, end + 1), indices.map(i => columns[i]), .65)
  if (name === 'walk_coat_lining') {
    // Only the fabric beyond the opening occupies these rows and columns.
    const row = rows.findLastIndex(y => y <= seam.opening)
    const col = columns.findIndex(x => x >= Math.min(...seam.columns) - 2) - 1
    paint(row, rows.length - 1, allColumns.slice(col))
  } else {
    // The upper rows bend with the torso. Only the lap and the opening need
    // the extra columns that follow the trousers.
    const flexStart = rows.findLastIndex(y => y <= 175)
    const split = rows.findIndex(y => y >= seam.overlapEnd)
    const outerEnd = columns.findIndex(x => x > Math.max(...seam.columns) + 1)
    paint(0, flexStart, [0, columns.length - 1])
    paint(flexStart, split, allColumns)
    paint(split, rows.length - 1, allColumns.slice(0, outerEnd + 1))
  }
}

function roomAttachment(ctx, bind, posed, turn) {
  ctx.translate(posed.x, posed.y)
  ctx.rotate(turn)
  ctx.translate(-bind.x, -bind.y)
}

function roomWingAttachment(pose,index) {
  if (pose.profile && index===1) return null
  const bind = pose.profile ? objectPoint(326,177) : objectPoint(index===0?244:316,173)
  const root = pose.profile ? objectPoint(279,166) : objectPoint(index===0?239:323,155)
  return { bind,root,joint:roomAxisPoint(pose.spine,bind,pose.rear) }
}

function paintRoomWings(ctx, atlas, pose, rootsOnly = false) {
  for (const [i, side] of roomRigSides.entries()) {
    const mount=roomWingAttachment(pose,i)
    if (!mount) continue
    const phase = Math.sin(pose.at / 690 + i * 1.4)
    const step = Math.sin(pose.cycle*2*Math.PI)*pose.stride
    const turn = (pose.rear ? 0 : (pose.hipTurn+pose.spineTurn)*.48) + .035*phase + .032*step
    ctx.save()
    if (rootsOnly) {
      ctx.beginPath()
      ctx.ellipse(mount.joint.x,mount.joint.y,16,22,turn,0,2*Math.PI)
      ctx.clip()
    }
    ctx.translate(mount.joint.x,mount.joint.y)
    const original = i===0 ? turn : -turn
    const folded = pose.bedSupport?.fold || 0
    const tucked = pose.hipTurn+pose.spineTurn+(i===0?.38:-.38)
    ctx.rotate(original*(1-folded)+tucked*folded)
    if (folded) ctx.scale(1-.50*folded,1-.36*folded)
    if (pose.profile) ctx.scale(1.32,1.04)
    ctx.translate(-mount.root.x,-mount.root.y)
    paintRoomPart(ctx, atlas, (pose.profile ? 'walk' : 'stand') + '_wing_' + side)
    ctx.restore()
  }
}

function roomTailMesh(pose) {
  const socket = pose.profile ? objectPoint(330,316) : objectPoint(280,316)
  const root = roomHipPoint(pose,socket)
  const direction = pose.profile ? -1 : 1
  const cuts = 24, length = 226/cuts
  const centers = [root]
  for (let i=0;i<cuts;i++) {
    const t = (i+.5)/cuts
    const standing = (pose.rear ? .58 : .32) + .79*Math.sin(t*Math.PI) - 1.37*t**3
    const seated = 1.16 + .27*Math.sin(t*Math.PI) - 1.61*t**3
    const sway = (.07*Math.sin(pose.at/560-t*4) + .15*pose.stride*Math.sin(pose.cycle*Math.PI-t*2.6))*t
    const turn = standing*(1-pose.seat) + seated*pose.seat + sway + pose.hipTurn*.44*(1-t)
    const last = centers.at(-1)
    centers.push(objectPoint(last.x+direction*length*Math.cos(turn),last.y+length*Math.sin(turn)))
  }
  const vertices = centers.map((point,i)=> {
    const before=centers[Math.max(0,i-1)], after=centers[Math.min(cuts,i+1)]
    const {x,y}=clothAxis(before,after)
    return [objectPoint(point.x+y*14,point.y-x*14),objectPoint(point.x-y*14,point.y+x*14)]
  })
  return {root,centers,vertices}
}

function paintRoomTail(ctx, atlas, pose) {
  const region = roomRigParts.dragon_tail
  const [, , , , w, h] = region
  const {vertices} = roomTailMesh(pose)
  const rows = vertices.map((_,i)=>i*h/(vertices.length-1))
  paintRoomGrid(ctx, atlas, region, vertices, rows, [0, w], .75)
}

function paintRoomProfileHair(ctx,atlas,pose) {
  const region=roomRigParts.walk_long_hair
  const [,,x,y,w,h]=region
  const rows=[0,.22,.33,.44,.58,.73,.87,1].map(t=>h*t)
  const vertices=rows.map(row=>{
    const turn=pose.head.turn*(1-.48*objectEase((y+row-pose.head.bind.y)/280))
    const place=left=>roomHeadPoint({...pose.head,turn},objectPoint(left,y+row))
    return [place(x),place(x+w)]
  })
  paintRoomGrid(ctx,atlas,region,vertices,rows,[0,w],.55)
}

function paintRoomDrapedHair(ctx, atlas, pose) {
  // The full hair silhouette starts at the head and drapes over the back.
  const region = roomRigParts.rear_hair
  const [,,x,y,w,h] = region
  const rows = roomSpineRows(pose.spine,y,h)
  const place = point => objectBlend(roomHeadPoint(pose.head,point),roomAxisPoint(pose.spine,point,false),
    objectEase((point.y-113)/141))
  const vertices = rows.map(row=>[x,x+w].map(side=>place(objectPoint(side,y+row))))
  paintRoomGrid(ctx,atlas,region,vertices,rows,[0,w],.48)
}

function roomProfileNeckPoint(pose, point) {
  const byHead = roomHeadPoint(pose.head, point)
  const byCollar = roomAxisPoint(pose.spine, point, false)
  return objectBlend(byHead, byCollar, objectEase((point.y - roomProfileSkull.y - 4) / 20))
}

function paintRoomProfileNeck(ctx, atlas, pose) {
  const region = roomRigParts.walk_neck
  const [,,x,y,w,h] = region
  const rows = [0, .25, .5, .75, 1].map(t => h*t)
  const vertices = rows.map(row => [x,x+w].map(side => roomProfileNeckPoint(pose, objectPoint(side,y+row))))
  paintRoomGrid(ctx,atlas,region,vertices,rows,[0,w],.60)
}

function paintSleepHead(ctx, atlas) {
  const neck = ctx.createLinearGradient(261,135,299,149)
  neck.addColorStop(0,'#d0a196')
  neck.addColorStop(.62,'#ebc9bb')
  neck.addColorStop(1,'#dcb5a5')
  ctx.fillStyle = neck
  ctx.beginPath()
  ctx.moveTo(263,127)
  ctx.lineTo(300,123)
  ctx.lineTo(295,159)
  ctx.quadraticCurveTo(278,166,263,155)
  ctx.closePath()
  ctx.fill()
  ctx.save()
  ctx.beginPath()
  // Follow the jaw and hair so the original coat collar stays outside the head layer.
  for (const [x,y] of [[207,8],[346,8],[346,128],[333,131],[315,128],[311,141],[304,151],[302,124],
    [291,131],[285,133],[279,131],[274,134],[266,131],[254,124],[253,142],[248,155],[228,155],[207,145]]) {
    ctx.lineTo(x,y)
  }
  ctx.closePath()
  ctx.clip()
  paintRoomPart(ctx,atlas,'stand_head')
  ctx.restore()
}

function paintWardrobeCoat(ctx, atlas, pose, amount) {
  ctx.save()
  const release = 1-amount
  const hip = pose.bindPelvis
  ctx.translate(hip.x+11*release,hip.y+144*release)
  ctx.rotate(.24*release)
  ctx.translate(-hip.x,-hip.y)
  if (pose.profile) paintRoomProfileCoat(ctx,atlas,pose,'walk_coat_outer')
  else paintRoomSpineMesh(ctx,atlas,pose.view+'_coat_outer',pose.hem,pose.rear)
  ctx.restore()
}

function paintRoomRig(ctx, atlas, pose, layer, reflected = false, sleepwear, fitted) {
  const { point, origin, scale, facing, view, profile, rear } = pose
  const showBack = rear && !reflected
  const outfit = Boolean(sleepwear && (pose.outfit !== 'coat' || pose.wardrobeLayers?.coat < 1))
  const body = outfit ? fitted : null
  ctx.save()
  ctx.translate(point.x, point.y)
  ctx.scale(scale * facing, scale)
  ctx.translate(-origin.x, -origin.y)
  if (layer === 'tail') {
    paintRoomTail(ctx,atlas,pose)
  } else if (layer === 'wing-roots') {
    paintRoomWings(ctx,atlas,pose,true)
  } else if (layer === 'back') {
    paintRoomWings(ctx,atlas,pose)
    if (pose.desktopWardrobe?.parts.veil) {
      ctx.save()
      roomAttachment(ctx, pose.head.bind, pose.head.joint, pose.head.turn)
      paintDesktopHeadwear(ctx,pose,'veil')
      ctx.restore()
    }
    if (profile) {
      paintRoomProfileHair(ctx,atlas,pose)
      if (!body) paintRoomProfileNeck(ctx,atlas,pose)
    } else if (body && !showBack) {
      if (pose.bedSupport) paintRoomDrapedHair(ctx,atlas,pose)
      else paintRoomNightwearHair(ctx,body,pose)
    }
  } else if (layer === 'shirt-far') {
    paintRoomShirtFar(ctx,body,pose,1-objectEase((pose.shirtWear.gather-.43)/.54))
  } else if (layer === 'lower' && body) {
    clipRoomLegsInDress(ctx,pose,reflected)
    for (let i=0;i<2;i++) paintSleepLeg(ctx,body,atlas,pose,i)
  } else if (layer === 'night-base' && body) {
    paintRoomNightwearBody(ctx,body,pose,reflected)
  } else if (layer === 'lower') {
    if (profile) paintRoomProfileCoat(ctx, atlas, pose, 'walk_coat_lining')
    else if (!showBack) paintRoomSpineMesh(ctx, atlas, view + '_coat_lining', pose.hem, rear)
    ctx.save()
    roomAttachment(ctx, pose.bindPelvis, roomHipPoint(pose, pose.bindPelvis), rear ? 0 : pose.hipTurn)
    paintRoomPart(ctx, atlas, view + '_trouser_seat')
    ctx.restore()
    for (let i = 0; i < 2; i++) paintRoomLeg(ctx, atlas, pose, i)
  } else if (layer === 'torso' && outfit) {
    if (pose.desktopWardrobe) {
      paintDesktopTorso(ctx,pose,reflected)
      if (!profile && !showBack) {
        const region = roomFittedNightwear.frontFringe
        const {vertices,rows,columns} = roomNightwearTorso(pose,'front',region)
        paintRoomGrid(ctx,body,region,vertices,rows,columns,.42)
      }
    } else paintRoomNightwear(ctx,sleepwear,body,pose,reflected)
    if (pose.wardrobeLayers?.coat > .01) paintWardrobeCoat(ctx,atlas,pose,pose.wardrobeLayers.coat)
  } else if (layer === 'torso') {
    if (profile) paintRoomProfileCoat(ctx, atlas, pose, 'walk_coat_outer')
    else paintRoomSpineMesh(ctx, atlas, showBack ? 'rear_coat_outer' : view + '_coat_outer', pose.hem, rear)
  } else {
    roomAttachment(ctx, pose.head.bind, pose.head.joint, pose.head.turn)
    if (pose.head.pitch) {
      if (showBack) paintRoomPitchedHead(ctx, atlas, 'rear_hair', pose.head.pitch, roomWipeRear)
      else {
        paintRoomPart(ctx, atlas, 'stand_wipe_underlay')
        paintRoomPitchedHead(ctx, atlas, 'stand_wipe_face', pose.head.pitch, roomWipeFace)
      }
    } else {
      if (body && !showBack) {
        const name = profile ? 'sideHead' : pose.eyesClosed>.52 ? 'frontHeadClosed' : 'frontHead'
        paintFittedPart(ctx,body,name)
      }
      else if (outfit && !profile && !showBack) paintSleepHead(ctx,atlas)
      else paintRoomPart(ctx, atlas, showBack ? 'rear_hair' : view + '_head')
      if (!profile && !showBack) {
        if (!body) for (const side of roomRigSides) paintRoomPart(ctx,atlas,view+'_hair_'+side)
      }
    }
    if (pose.desktopWardrobe) paintDesktopHeadwear(ctx,pose,'hat')
  }
  ctx.restore()
}

function roomWalkActor(sample) {
  const { width, height } = objectSceneSize
  const toPlate = ({ x, y }) => objectPoint(x * width / 100, y * height / 100)
  return { id:'room-walk', point:toPlate(sample.point),
    walk:{ cycle:sample.authoredCycle, phase:sample.phase, heading:sample.heading, facing:sample.direction,
      strength:sample.strength, finishing:sample.finishing,
      feet:sample.feet.map(foot=>({...foot,ground:toPlate(foot.ground)})) } }
}

function roomWalkingState(state, camera) {
  const { walk, point:floor } = state
  const scale = roomScaleAt(camera,floor.y,floor.x)
  const blend = walk.finishing
  const rest = walk.rest?.posture
  const lean = roomWalkHeadLean(walk.cycle)
  const hipTurn = lean*(1-blend)+(rest?.hip||.035)*blend
  const stride = walk.strength
  const drop = (17+3*Math.cos(walk.phase*2*Math.PI))*stride
  const rise = 271 + (state.rear ? 8*(1-stride) : 0)
  const point = objectPoint(floor.x,floor.y-(rise-drop)*scale)
  return { ...state, camera, point, floorY:floor.y, profile:true, rear:false, facing:walk.facing,
    posture:{hip:hipTurn,spine:.055*(1-blend)+(rest?.spine||.025)*blend,
      head:-.052*(1-blend)+(rest?.head||0)*blend},
    soles:walk.feet.map(foot=>objectPoint(foot.ground.x,foot.ground.y-foot.lift*scale)),
    solePitch:walk.feet.map(foot=>foot.pitch),
    soleDepth:walk.feet.map((foot, i) => (foot.ground.y - floor.y) * stride / (roomFloorDepth * scale)
      + (walk.rest?.soleDepth?.[i] || 0) * blend),
  }
}

function roomWalkArmSwing(pose, walk, index) {
  // The hand goes forward with the opposite foot. Support changes only which
  // foot moves, so the swing stays continuous through each passing pose.
  if (!walk) return 0
  const own = roomRigSides[index] === pose.nearArm ? 1 : 0
  const a = walk.feet[own].ground, b = walk.feet[1-own].ground
  const travel = (b.x-a.x)*walk.heading.x + (b.y-a.y)*walk.heading.z/roomFloorDepth
  return objectClamp(travel/(147*pose.scale), -1, 1)*walk.strength
}

function roomWalkingCarry(pose, state, index) {
  const shoulder = pose.shoulder(index)
  const swing = roomWalkArmSwing(pose,state.walk,index)
  return objectPoint(shoulder.x+pose.facing*(86+5*swing)*pose.scale,shoulder.y+(119-4*swing)*pose.scale)
}

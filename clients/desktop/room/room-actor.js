const roomLegSize = { thigh: 130, shin: 123, ankle: 28 }
const roomRigNeck = { stand: objectPoint(278, 142), walk: objectPoint(304, 136) }
const roomRigMouth = { stand: objectPoint(276, 126), walk: objectPoint(351, 121) }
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
    origin: objectPoint(284, 592),
    shoulders: [objectPoint(280, 174), objectPoint(268, 178)],
    hips: [objectPoint(282, 308), objectPoint(285, 316)],
    soles: [objectPoint(284, 588), objectPoint(284, 596)],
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

function roomHemAxis(pose) {
  const hip = pose.bindPelvis
  const motion = Math.sin(pose.at / 575) * .095 + pose.seat * .16
  const levels = [[38, .57], [82, .20], [133, .04], [242, 0]]
  const axis = [pose.spine.at(-1)]
  for (const [height, weight] of levels) {
    const bind = objectPoint(hip.x, hip.y + height)
    axis.push(roomAxisLink(axis.at(-1), bind, pose.hipTurn * weight + motion * (1 - weight), pose.rear))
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
    const offset = roomAxialVector(point.x - anchor.bind.x, point.y - anchor.bind.y, anchor.turn, rear)
    return objectPoint(anchor.joint.x + offset.x, anchor.joint.y + offset.y)
  }
  const a = axis[end - 1], b = axis[end]
  const height = b.bind.y - a.bind.y, t = (point.y - a.bind.y) / height
  const da = roomAxisTangent(axis, end - 1) * height, db = roomAxisTangent(axis, end) * height
  const ra = roomAxialVector(da, height, a.turn, rear), rb = roomAxialVector(db, height, b.turn, rear)
  const center = roomCurve(a.bind.x, b.bind.x, da, db, t)
  const gutter = roomAxialVector(point.x - center, 0, a.turn + (b.turn - a.turn) * objectEase(t), rear)
  return objectPoint(roomCurve(a.joint.x, b.joint.x, ra.x, rb.x, t) + gutter.x,
    roomCurve(a.joint.y, b.joint.y, ra.y, rb.y, t) + gutter.y)
}

function roomHeadAttachment(pose) {
  const neck = roomRigNeck[pose.view]
  const turn = pose.hipTurn + pose.spineTurn + pose.headTurn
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
  const scale = objectSceneSize.height * roomActorScreenHeight / 570
  const seat = objectClamp(state.seat || 0)
  const walking = state.id === 'room-walk', profile = walking || Boolean(state.profile)
  const rear = !profile && Boolean(state.rear)
  const facing = profile ? state.facing || 1 : !rear && state.facing === 1 ? -1 : 1
  const view = profile ? 'walk' : 'stand', body = roomRigBody[view]
  const origin = objectBlend(body.origin, roomRigBody.chair.origin, seat)
  const hipTurn = state.posture?.hip || 0
  const spineTurn = (state.posture?.spine || 0) + objectClamp((state.lean || 0) / 230, -.24, .24)
  const headTurn = state.posture?.head || 0
  const bindPelvis = objectBlend(body.hips[0], body.hips[1], .5)
  const chairPelvis = objectBlend(roomRigBody.chair.hips[0], roomRigBody.chair.hips[1], .5)
  const seatedShift = objectPoint((chairPelvis.x - bindPelvis.x) * seat,
    (chairPelvis.y - bindPelvis.y) * seat)
  const hipShift = objectPoint(seatedShift.x - (rear ? 0 : hipTurn * 40), seatedShift.y)
  const place = local => objectPoint(state.point.x + (local.x - origin.x) * scale * facing,
    state.point.y + (local.y - origin.y) * scale)
  const legs = roomRigSides.map((name, index) => {
    const stride = state.gait?.[!profile && facing < 0 ? 1 - index : index]
    const atRest = objectBlend(body.soles[index], roomRigBody.chair.soles[index], seat)
    const stagger = profile && state.posture ? (index === 0 ? -8 : 8) : 0
    const sole = objectPoint(atRest.x + stagger + (stride?.x || 0) * facing / scale,
      atRest.y + (stride?.y || 0) / scale)
    const pitch = (stride?.pitch || 0) * facing
    const ankleOffset = rotateArmPoint(profile ? -5 : index === 0 ? 4 : -4, -roomLegSize.ankle, pitch)
    const socket = objectBlend(body.hips[index], roomRigBody.chair.hips[index], seat)
    const restSocket = objectPoint(socket.x - seatedShift.x, socket.y - seatedShift.y)
    const hip = roomHipPoint({ bindPelvis, hipTurn, hipShift, drop: 0 }, restSocket)
    const ground = (stride?.groundY || 0) / scale
    const ankle = { x: sole.x + ankleOffset.x, y: sole.y + ankleOffset.y - ground, z: ground / roomFloorDepth }
    const heading = state.heading, front = (index === 0 ? -.08 : .08) * (1 - seat) - seat * .58
    const forward = heading ? { x: heading.x * facing, z: heading.z }
      : profile ? { x: 1, z: 0 } : { x: front, z: Math.sqrt(1 - front ** 2) }
    return { name, hip, sole, pitch, ankle, forward, depth: stride ? roomFloorDepth : 0,
      upper: roomLegSize.thigh, lower: roomLegSize.shin }
  })
  const knee = state.posture?.knee ?? .07
  const drop = Math.max(seat > .20 ? 0 : -Infinity, ...legs.map(leg => {
    const span = Math.hypot(leg.upper + leg.lower * Math.cos(knee), leg.lower * Math.sin(knee))
    const dx = leg.ankle.x - leg.hip.x
    return leg.ankle.y - leg.hip.y - Math.sqrt(Math.max(0, span ** 2 - dx ** 2 - leg.ankle.z ** 2))
  }))
  const pose = { scale, facing, origin, drop, bindPelvis, hipShift, hipTurn, spineTurn, headTurn,
    headPitch: state.headPitch || 0, at, legs, seat, profile, rear, view, walking, point: state.point,
    gaitCycle: ((state.step ?? 0) + (state.phase ?? 0)) * Math.PI }
  pose.nearArm = profile && !walking && facing < 0 ? 'left' : 'right'
  pose.spine = roomSpineAxis(pose)
  pose.hem = roomHemAxis(pose)
  pose.neck = pose.spine[0].joint
  pose.head = roomHeadAttachment(pose)
  pose.mouth = place(roomHeadPoint(pose.head, roomRigMouth[view]))
  if (state.id === 'wipe') pose.cheek = place(roomHeadPoint(pose.head, roomWipeCheek))
  pose.shoulder = side => {
    const index = (!profile && facing < 0) || pose.nearArm === 'left' ? 1 - side : side
    const bind = objectBlend(body.shoulders[index], roomRigBody.chair.shoulders[index], seat)
    return place(roomAxisPoint(pose.spine, bind, pose.rear))
  }
  return pose
}

function solveRoomKnee(leg, drop) {
  const hip = objectPoint(leg.hip.x, leg.hip.y + drop)
  const dx = leg.ankle.x - hip.x, dy = leg.ankle.y - hip.y, dz = leg.ankle.z
  const distance = Math.max(.001, Math.hypot(dx, dy, dz))
  const span = Math.min(distance, leg.upper + leg.lower)
  const along = (leg.upper ** 2 - leg.lower ** 2 + span ** 2) / (2 * span)
  const flex = Math.sqrt(Math.max(0, leg.upper ** 2 - along ** 2))
  const u = { x: dx / distance, y: dy / distance, z: dz / distance }
  const dot = leg.forward.x * u.x + leg.forward.z * u.z
  const v = { x: leg.forward.x - dot * u.x, y: -dot * u.y, z: leg.forward.z - dot * u.z }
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
function paintRoomSkin(ctx, atlas, name, root, joint, end, startPad, endPad, halfWidth = 24) {
  const region = roomRigParts[name]
  const [sx, sy, , , w, h] = region
  const upper = clothAxis(root, joint)
  const lower = clothAxis(joint, end)
  const reach = objectDistance(root, joint) + startPad
  const fore = objectDistance(joint, end) + endPad
  const a = Math.atan2(upper.y, upper.x)
  const b = Math.atan2(lower.y, lower.x)
  const turn = Math.atan2(Math.sin(b - a), Math.cos(b - a))
  const radius = halfWidth * .48
  ctx.save()
  ctx.translate(joint.x, joint.y)
  ctx.rotate(a + turn * .5 - Math.PI / 2)
  ctx.beginPath()
  ctx.arc(0, 0, radius, 0, Math.PI * 2)
  ctx.clip()
  ctx.drawImage(atlas, sx + w * .28, sy + h * .41, w * .44, h * .15,
    -radius, -radius, radius * 2, radius * 2)
  ctx.restore()
  const rows = [0, .14, .28, .40, .49, .57, .66, .80, .90, 1]
  const vertices = rows.map(t => {
    const weight = objectEase((t - .38) / .26)
    const alongUpper = (t - .51) * reach / .51
    const alongLower = (t - .51) * fore / .49
    const x = joint.x + upper.x * alongUpper * (1 - weight) + lower.x * alongLower * weight
    const y = joint.y + upper.y * alongUpper * (1 - weight) + lower.y * alongLower * weight
    const angle = a + turn * weight
    // Keep the cloth's cross-section through the joint while both bones
    // influence the centerline. The atlas carries the original cuff and folds.
    const nx = halfWidth * Math.sin(angle)
    const ny = -halfWidth * Math.cos(angle)
    return [objectPoint(x - nx, y - ny), objectPoint(x + nx, y + ny)]
  })
  for (let i = 1; i < rows.length; i++) {
    const [left, right] = vertices[i - 1]
    const [downLeft, downRight] = vertices[i]
    const start = rows[i - 1] * h
    const end = rows[i] * h
    clothTriangle(ctx, atlas, region, [left, right, downLeft], objectPoint(0, start), end - start)
    clothTriangle(ctx, atlas, region, [downRight, downLeft, right], objectPoint(w, end), start - end)
  }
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
    const center = objectBlend(root, end, amount)
    const angle = a + turn * objectEase((row - elbowRow + 18) / 36)
    const half = width * scale * (.49 + .045 * Math.cos(row / height * Math.PI * 2))
    const nx = Math.sin(angle) * half, ny = -Math.cos(angle) * half
    return [objectPoint(center.x - nx, center.y - ny), objectPoint(center.x + nx, center.y + ny)]
  })
  return { rows, vertices }
}

function paintRoomSleeve(ctx, atlas, arm, scale, side = 'left') {
  const region = roomRigParts['sleeve_' + side]
  const [, , , , width, height] = region
  const { rows, vertices } = roomSleeveMesh(arm, scale, width, height)
  paintRoomGrid(ctx, atlas, region, vertices, rows, [0, width], 1.3)
}

function paintRoomLeg(ctx, atlas, pose, index) {
  const leg = pose.legs[index]
  const { hip, knee: joint } = solveRoomKnee(leg, pose.drop)
  const onPlate = p => objectPoint(p.x, p.y + p.z * leg.depth)
  paintRoomSkin(ctx, atlas, pose.view + '_trouser_' + leg.name, hip, onPlate(joint), onPlate(leg.ankle),
    18, 12, pose.profile ? 31 : 28)
  ctx.save()
  ctx.translate(leg.sole.x, leg.sole.y)
  ctx.rotate(leg.pitch)
  if (pose.profile) paintRoomPart(ctx, atlas, 'walk_boot_' + leg.name)
  else {
    const origin = roomBootOrigins[index]
    ctx.scale(.74, .91)
    paintRoomPart(ctx, atlas, 'stand_boot_' + leg.name, -origin.x, -origin.y)
  }
  ctx.restore()
}

function paintRoomSpineMesh(ctx, atlas, name, axis, rear) {
  const region = roomRigParts[name]
  const [, , x, y, w, h] = region
  const rows = [0, .09, .18, .28, .34, .39, .44, .50, .56, .62, .68, .76, .85, 1].map(t => h * t)
  const vertices = rows.map(offset => [
    roomAxisPoint(axis, objectPoint(x, y + offset), rear),
    roomAxisPoint(axis, objectPoint(x + w, y + offset), rear),
  ])
  paintRoomGrid(ctx, atlas, region, vertices, rows, [0, w], 1.3)
}

function roomAttachment(ctx, bind, posed, turn) {
  ctx.translate(posed.x, posed.y)
  ctx.rotate(turn)
  ctx.translate(-bind.x, -bind.y)
}

function paintRoomWings(ctx, atlas, pose) {
  for (const [i, side] of roomRigSides.entries()) {
    if (pose.profile && side === 'right') continue
    const pivot = objectPoint(pose.profile ? 285 : i === 0 ? 238 : 317, 173)
    const phase = Math.sin(pose.at / 690 + i * 1.4)
    ctx.save()
    roomAttachment(ctx, pivot, pivot, phase * .065 * (i ? 1 : -1))
    paintRoomPart(ctx, atlas, (pose.profile ? 'walk' : 'stand') + '_wing_' + side)
    ctx.restore()
  }
}

function paintRoomTail(ctx, atlas, pose) {
  const region = roomRigParts.dragon_tail
  const [, , , , w, h] = region
  const root = roomHipPoint(pose, objectPoint(pose.profile ? 267 : 306, 373))
  const direction = pose.profile ? -1 : 1
  const rows = Array.from({ length: 13 }, (_, i) => h * i / 12)
  const vertices = rows.map(row => {
    const t = row / h
    const x = root.x + direction * 184 * t
    const y = root.y + 20 * Math.sin(t * Math.PI * 1.3) + t * 17 * Math.sin(pose.at / 510 - t * 5)
    const half = 18 * (1 - .73 * t)
    return [objectPoint(x, y - direction * half), objectPoint(x, y + direction * half)]
  })
  paintRoomGrid(ctx, atlas, region, vertices, rows, [0, w], .75)
}

function paintRoomRig(ctx, atlas, pose, layer, reflected = false) {
  const { point, origin, scale, facing, view, profile, rear } = pose
  const showBack = rear && !reflected
  const upperTurn = pose.hipTurn + pose.spineTurn
  const neck = roomRigNeck[view]
  ctx.save()
  ctx.translate(point.x, point.y)
  ctx.scale(scale * facing, scale)
  ctx.translate(-origin.x, -origin.y)
  if (layer === 'back') {
    paintRoomTail(ctx, atlas, pose)
    ctx.save()
    roomAttachment(ctx, neck, pose.neck, rear ? 0 : upperTurn)
    paintRoomWings(ctx, atlas, pose)
    ctx.restore()
    if (profile) {
      roomAttachment(ctx, neck, pose.neck, upperTurn * .57 + pose.headTurn * .25)
      paintRoomPart(ctx, atlas, 'walk_long_hair')
    }
  } else if (layer === 'lower') {
    if (!showBack) paintRoomSpineMesh(ctx, atlas, view + '_coat_lining', pose.hem, rear)
    ctx.save()
    roomAttachment(ctx, pose.bindPelvis, roomHipPoint(pose, pose.bindPelvis), rear ? 0 : pose.hipTurn)
    paintRoomPart(ctx, atlas, view + '_trouser_seat')
    ctx.restore()
    for (let i = 0; i < 2; i++) paintRoomLeg(ctx, atlas, pose, i)
  } else if (layer === 'torso') {
    paintRoomSpineMesh(ctx, atlas, showBack ? 'rear_coat_outer' : view + '_coat_outer', pose.hem, rear)
  } else {
    roomAttachment(ctx, pose.head.bind, pose.head.joint, pose.head.turn)
    if (pose.head.pitch) {
      if (showBack) paintRoomPitchedHead(ctx, atlas, 'rear_hair', pose.head.pitch, roomWipeRear)
      else {
        paintRoomPart(ctx, atlas, 'stand_wipe_underlay')
        paintRoomPitchedHead(ctx, atlas, 'stand_wipe_face', pose.head.pitch, roomWipeFace)
      }
    } else {
      paintRoomPart(ctx, atlas, showBack ? 'rear_hair' : view + '_head', pose.seat * 5)
      if (!profile && !showBack) {
        for (const side of roomRigSides) paintRoomPart(ctx, atlas, view + '_hair_' + side, pose.seat * 5)
      }
    }
  }
  ctx.restore()
}

function roomWalkActor(sample) {
  const { width, height } = objectSceneSize
  const point = objectPoint(sample.point.x * width / 100, sample.point.y * height / 100)
  const gait = sample.soles.map(({ x, y, lift, pitch }) => ({
    x: x * width / 100, y: y * height / 100 - lift * height / 941, groundY: y * height / 100, pitch,
  }))
  return { id: 'room-walk', point, facing: sample.direction, heading: sample.heading, gait,
    phase: sample.phase, step: sample.step }
}

function roomWalkJoint(pose, i) {
  const shoulder = pose.shoulder(i)
  const scale = pose.scale, sign = i === 0 ? 1 : -1
  const cycle = Math.cos(pose.gaitCycle) * sign
  const out = pose.facing * cycle * .40
  const upper = roomArmSize.upper * scale, fore = roomArmSize.fore * scale
  const elbow = { x: shoulder.x + Math.sin(out) * upper, y: shoulder.y + Math.cos(out) * upper, z: 0 }
  const bend = out + pose.facing * .22
  const wrist = { x: elbow.x + Math.sin(bend) * fore, y: elbow.y + Math.cos(bend) * fore, z: 0 }
  return { ...roomUnheldHand(elbow, wrist, roomRigSides[i], scale), shoulder, elbow, contact: wrist }
}

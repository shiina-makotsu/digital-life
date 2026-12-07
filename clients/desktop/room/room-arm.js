const roomHandAtlas = {
  width: 112, height: 140, wristX: 56, wristY: 122,
  pinch: [[-22, -66], [-24, -72], [-24, -79], [-25, -83]],
  hook: [[-21, -56], [-22, -58], [-23, -63], [-22, -65]],
}
const roomArmSize = { upper: 94, fore: 83 }
const roomNightArmSize = { upper: 87, fore: 77, elbowLimit: 2.43 }
const roomGloveScale = .442
const roomRelaxedGlove = { row: 2, column: 0, pinch: false, handAnchor: [0, -65] }

function rotateArmPoint(x, y, angle) {
  const c = Math.cos(angle), s = Math.sin(angle)
  return objectPoint(x * c - y * s, x * s + y * c)
}

function roomGripFrame(grip) {
  if (!grip) return roomRelaxedGlove
  const pinch = grip?.profile === 'pinch' || grip?.profile === 'cloth'
  const frames = pinch ? roomHandAtlas.pinch : roomHandAtlas.hook
  const column = Math.round(objectClamp(grip?.curl ?? 0) * (frames.length - 1))
  return { pinch, row: pinch ? 0 : 1, column, handAnchor: frames[column] }
}

function roomSwingArm(shoulder, scale, facing, swing = 0, size = roomArmSize, splay = 0) {
  const upper = -.10 + .24 * swing + splay
  const fore = upper + .18 + .11 * Math.max(swing, 0)
  const place = (joint, angle, length) => objectPoint(joint.x + Math.sin(angle) * facing * length * scale,
    joint.y + Math.cos(angle) * length * scale)
  const elbow = place(shoulder, upper, size.upper)
  const wrist = place(elbow, fore, size.fore)
  const fingers = fore - .06
  const x = facing * Math.sin(fingers), y = Math.cos(fingers)
  const handScale = scale * roomGloveScale
  const frame = size===roomNightArmSize ? {...roomRelaxedGlove,handAnchor:[0,-72]} : roomRelaxedGlove
  return { shoulder, elbow, wrist, handScale,
    contact: place(wrist, fingers, -frame.handAnchor[1] * roomGloveScale),
    handMatrix: [-y * facing, x * facing, -x, -y], ...frame }
}

function roomPalmMatrix(u, v, angle, mirror, palm, twist) {
  const c = Math.cos(angle), s = Math.sin(angle)
  const length = Math.hypot(...palm)
  const x = palm[0] / length, y = palm[1] / length
  const palmX = key => (c * u[key] + s * v[key]) * mirror
  const palmY = key => -s * u[key] + c * v[key]
  const forward = key => x * palmX(key) + y * palmY(key)
  const across = key => -y * palmX(key) + x * palmY(key)
  const fx = forward('x'), fy = forward('y'), fz = forward('z')
  const ax = across('x'), ay = across('y'), az = across('z')
  const tx = Math.cos(twist) * ax + Math.sin(twist) * (fy * az - fz * ay)
  const ty = Math.cos(twist) * ay + Math.sin(twist) * (fz * ax - fx * az)
  return [fx * x - tx * y, fy * x - ty * y, fx * y + tx * x, fy * y + ty * x]
}

function solveRoomArm(shoulder, target, side, scale, grip, toolTurn = 0, facing = 0, size = roomArmSize,
    elbowPole) {
  const upper = size.upper * scale, fore = size.fore * scale
  const handScale = scale * roomGloveScale
  const gripFrame = roomGripFrame(grip)
  const frame = size===roomNightArmSize
    ? {...gripFrame,handAnchor:gripFrame.row===2?[0,-72]:facing?[2,-71]:[-5,-67]}
    : gripFrame
  const palm = frame.handAnchor, mirror = -side
  const toolTilt = objectClamp(toolTurn * .18 + mirror * (grip?.curl ?? 0) * (frame.pinch ? .08 : -.09), -.30, .30)
  const dx = target.x - shoulder.x, dy = target.y - shoulder.y
  const span = Math.hypot(dx, dy)
  const depth = 86 * scale * objectEase(1 - span / (207 * scale))
  const distance = Math.max(.001, Math.hypot(span, depth))
  const u = { x: dx / distance, y: dy / distance, z: depth / distance }
  const swing = 1 / (1 + u.z)
  const out = facing ? -.52 * facing : .40 * side
  const transverse = Math.hypot(1, out)
  let v = {
    x: (-u.x * u.y * swing + out * (1 - u.x ** 2 * swing)) / transverse,
    y: (1 - u.y ** 2 * swing - out * u.x * u.y * swing) / transverse,
    z: (-u.y - out * u.x) / transverse,
  }
  if (elbowPole) {
    const x = elbowPole.x - shoulder.x, y = elbowPole.y - shoulder.y, z = 28*scale
    const along = x*u.x+y*u.y+z*u.z
    const across = {x:x-along*u.x,y:y-along*u.y,z:z-along*u.z}
    const length = Math.hypot(across.x,across.y,across.z)
    if (length>.001) v={x:across.x/length,y:across.y/length,z:across.z/length}
  }
  const project = (x, y) => ({
    x: shoulder.x + x * u.x + y * v.x,
    y: shoulder.y + x * u.y + y * v.y,
    z: x * u.z + y * v.z,
  })
  const solve = turn => {
    const attach = rotateArmPoint(palm[0] * mirror * handScale, palm[1] * handScale, turn)
    const distal = Math.hypot(attach.x, fore - attach.y)
    const offset = Math.atan2(attach.x, fore - attach.y)
    const reach = angle => Math.sqrt(upper ** 2 + distal ** 2 + 2 * upper * distal * Math.cos(angle))
    const length = objectClamp(distance, reach(Math.min(Math.PI,(size.elbowLimit??2.49)-offset)),
      reach(Math.max(0,.12-offset)))
    const along = (upper ** 2 - distal ** 2 + length ** 2) / (2 * length)
    const across = Math.sqrt(Math.max(0, upper ** 2 - along ** 2))
    const foreAngle = Math.atan2(length - along, across) - offset
    const foreVector = rotateArmPoint(0, -fore, foreAngle)
    return { foreAngle, elbow: project(along, across),
      wrist: project(along + foreVector.x, across + foreVector.y), contact: project(length, 0) }
  }
  const neutral = solve(0)
  const visible = objectEase(objectDistance(neutral.elbow, neutral.wrist) / (62 * scale))
  const wristTurn = toolTilt * visible
  const palmRoll = objectClamp(mirror * (frame.pinch ? .17 : .29) + toolTurn * .23, -.64, .64) * visible
  const { elbow, wrist, contact, foreAngle } = wristTurn ? solve(wristTurn) : neutral
  return { shoulder, elbow, wrist, contact,
    handMatrix: roomPalmMatrix(u, v, foreAngle + wristTurn, mirror, palm, palmRoll), handScale, ...frame }
}

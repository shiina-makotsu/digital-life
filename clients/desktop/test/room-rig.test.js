import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import vm from 'node:vm'

const source = ['room-motion.js', 'room-objects.js', 'room-arm.js', 'room-rig-parts.js', 'room-actor.js'].map(name =>
  readFileSync(new URL('../room/' + name, import.meta.url), 'utf8')).join('\n')
const rig = vm.runInNewContext(source +
  '\n;({roomActorPose, solveRoomKnee, roomWalkActor, planRoomWalk, sampleRoomWalk, roomStepDuration,' +
  'bathroomAction,roomPitchedHeadPoint,roomWipeFace,roomWipeRear,paintRoomRig,roomRigParts,roomSleeveMesh,roomArmSize})')

function length(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y, (a.z || 0) - (b.z || 0))
}

test('擦脸时从颈部俯转，眼眶、耳位和下颌沿各自深度移动', () => {
  let count = 0
  for (let ms = 28270; ms < 31200; ms += 25) {
    const state = rig.bathroomAction(ms)
    const pose = rig.roomActorPose(state, ms)
    if (pose.head.pitch < .3) continue
    count++
    const neutral = rig.roomActorPose({ ...state, headPitch: 0 }, ms)
    assert.deepEqual(pose.neck, neutral.neck)
    assert.deepEqual(pose.legs.map(leg => leg.sole), neutral.legs.map(leg => leg.sole))
    assert.deepEqual([pose.shoulder(0), pose.shoulder(1)], [neutral.shoulder(0), neutral.shoulder(1)])
    assert.ok(pose.cheek.y > neutral.cheek.y + 4)
    const drop = (x, y) => rig.roomPitchedHeadPoint({ x, y }, pose.head.pitch, rig.roomWipeFace).y - y
    assert.ok(Math.abs(drop(279, 23)) < 4)
    assert.ok(drop(290, 100) - drop(323, 100) > 7)
    assert.ok(drop(277, 135) > drop(302, 126) + 1)
  }
  assert.ok(count > 60)
})

test('领口留在身体层，镜前和镜中的发梢以原尺寸垂下', () => {
  const ms = 29800
  const pose = rig.roomActorPose(rig.bathroomAction(ms), ms)
  for (const [reflected, name, surface] of [[true, 'stand_wipe_face', rig.roomWipeFace],
    [false, 'rear_hair', rig.roomWipeRear]]) {
    const draws = [], areas = []
    const ctx = {
      save() {}, restore() {}, translate() {}, rotate() {}, scale() {},
      beginPath() {}, lineTo() {}, closePath() {}, clip() {},
      transform(a, b, c, d) { areas.push(a * d - b * c) },
      drawImage(_, ...args) { draws.push(args) },
    }
    rig.paintRoomRig(ctx, {}, pose, 'front', reflected)
    if (reflected) {
      const [sx, sy, x, y, w, h] = rig.roomRigParts.stand_wipe_underlay
      assert.deepEqual(draws[0], [sx, sy, w, h, x, y, w, h])
    }
    assert.ok(areas.length > 20 && areas.every(area => area > .6 && area < 1.5))
    const [sx, sy, x, top, w, h] = rig.roomRigParts[name]
    const tail = surface.y.at(-1) - 1, height = top + h - tail
    assert.deepEqual(draws.at(-1), [sx, sy + tail - top, w, height, x, tail, w, height])
  }
})

test('同一块袖料的肩口、肘和袖口随关节运动', () => {
  const shoulder = { x: 175, y: 99 }, elbow = { x: 180, y: 162 }
  const elbowRow = 14 + rig.roomArmSize.upper
  for (const wrist of [{ x: 178, y: 213 }, { x: 126, y: 157 }, { x: 149, y: 114 }]) {
    const { rows, vertices } = rig.roomSleeveMesh({ shoulder, elbow, wrist }, .66)
    for (const [row, joint] of [[14, shoulder], [elbowRow, elbow], [elbowRow + rig.roomArmSize.fore, wrist]]) {
      const [a, b] = vertices[rows.indexOf(row)]
      assert.ok(length({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, joint) < 1e-8)
    }
  }
})

test('坐下和迈步保持同一比例，髋膝踝的骨长在投影变化中固定', () => {
  const root = { x: 820, y: 839 }
  const poses = Array.from({ length: 21 }, (_, i) => ({ point: root, seat: i / 20 }))
  const route = rig.planRoomWalk({ x: 51, y: 81 }, [{ x: 12, y: 89 }], 941 / 1672)
  for (let ms = 0; ms < route.steps * rig.roomStepDuration; ms += 15) {
    poses.push(rig.roomWalkActor(rig.sampleRoomWalk(route, ms, -1, 0)))
  }
  const scales = new Set()
  for (const state of poses) {
    const pose = rig.roomActorPose(state, 200)
    scales.add(pose.scale)
    for (const leg of pose.legs) {
      const { hip, knee } = rig.solveRoomKnee(leg, pose.drop)
      assert.ok(Math.abs(length(hip, knee) - leg.upper) < 1e-8)
      assert.ok(Math.abs(length(knee, leg.ankle) - leg.lower) < 1e-8)
    }
  }
  assert.equal(scales.size, 1)
})

test('行走时支撑脚停在同一个地面坐标，两脚接续而不换位跳帧', () => {
  const route = rig.planRoomWalk({ x: 27, y: 83 }, [{ x: 71, y: 88 }], 941 / 1672)
  const samples = Array.from({ length: route.steps * rig.roomStepDuration / 10 }, (_, i) =>
    rig.sampleRoomWalk(route, i * 10, 1, 0)).filter(Boolean)
  const planted = samples.filter(sample => sample.step === 2)
  assert.ok(planted.length > 15)
  for (const sample of planted) {
    const sole = sample.soles[0]
    assert.equal(sole.lift, 0)
    assert.ok(Math.hypot(sample.point.x + sole.x - sample.support.x,
      sample.point.y + sole.y - sample.support.y) < 1e-9)
  }
  const before = planted.at(-1)
  const after = samples.find(sample => sample.step === 3)
  assert.equal(after.soles[1].lift, 0)
  assert.ok(length({ x: before.point.x + before.soles[1].x, y: before.point.y + before.soles[1].y },
    { x: after.point.x + after.soles[1].x, y: after.point.y + after.soles[1].y }) < 0.14)
})

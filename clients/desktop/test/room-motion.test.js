import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

const source = readFileSync(new URL('../room/room-motion.js', import.meta.url), 'utf8')
const motion = vm.runInNewContext(`${source}\n;({ bedroomFloor, bedroomPath, bedExitFrames, washMotionAt,
  roomAvatarWidth, roomActorHeight, roomPosePlacement, roomStepDuration, planRoomWalk, sampleRoomWalk })`)

test('从床沿经走道绕到房门', () => {
  const { bedroomFloor, bedroomPath } = motion
  const path = [bedroomFloor.rest, ...bedroomPath('rest', 'door')]
  assert.equal(path.at(-1), bedroomFloor.door)
  assert.ok(path.some(({ x, y }) => x < 32 && y > 90))
  assert.ok(path.slice(1).every(({ x }, index) => x < path[index].x))
  assert.equal(bedroomPath('desk', 'desk').length, 0)
})

test('迈步帧和路线使用同一时钟，直到换脚支撑点才沿路线前移', () => {
  const { bedroomFloor, bedroomPath, planRoomWalk, sampleRoomWalk, roomStepDuration } = motion
  const plan = planRoomWalk(bedroomFloor.rest, bedroomPath('rest', 'door'), 9 / 16)
  assert.ok(plan.steps > 2)
  assert.equal(plan.end, bedroomFloor.door)
  const frames = []
  let lastX = Infinity
  for (let step = 0; step < plan.steps; step++) {
    const first = sampleRoomWalk(plan, step * roomStepDuration, 1, 0)
    assert.equal(first.direction, -1)
    assert.ok(first.point.x < lastX)
    lastX = first.point.x
    for (let phase = 0; phase < 4; phase++) {
      const sample = sampleRoomWalk(plan, (step + phase / 4) * roomStepDuration, 1, 0)
      assert.deepEqual(sample.point, first.point)
      frames.push(sample.frame)
    }
  }
  assert.deepEqual(frames.slice(0, 8), [0, 1, 2, 3, 4, 5, 6, 7])
  assert.equal(sampleRoomWalk(plan, plan.steps * roomStepDuration, -1, 0), null)
  assert.equal(planRoomWalk(bedroomFloor.rest, [bedroomFloor.rest], 9 / 16).steps, 0)
})

test('站着时按统一身高绘制，每个洗漱姿势的鞋底都在同一画布锚点', () => {
  const { roomAvatarWidth, roomActorHeight, roomPosePlacement } = motion
  const near = roomAvatarWidth(405) * roomActorHeight / 256
  assert.equal(near, 162)
  const defaultClip = { fill: 0.84, anchor: 0.96 }
  for (const [clip, x, y] of [['wash_brush', 316.5, 604], ['wash_rinse', 292, 604],
    ['wash_face', 335.5, 604], ['wash_dry', 292, 605]]) {
    const placement = roomPosePlacement(clip, 0, 627, 627, defaultClip)
    assert.ok(Math.abs(placement.x + x * placement.scale - 128) < 1e-9)
    assert.ok(Math.abs(placement.y + y * placement.scale - 210.5) < 1e-9)
    assert.ok(Math.abs(placement.scale * 594 - roomActorHeight) < 1e-9)
  }
  for (const [clip, stature] of [['idle', 424], ['walk', 159], ['bed_upright', 570]]) {
    const placement = roomPosePlacement(clip, 0, 627, 627, defaultClip)
    assert.ok(Math.abs(placement.scale * stature - roomActorHeight) < 1e-9)
  }
})

test('从床边双脚落地后站起，脚的位置保持稳定', () => {
  const frames = motion.bedExitFrames
  assert.deepEqual(Array.from(frames, frame => frame.clip), [
    'bed_raise', 'bed_sitting', 'bed_pushing', 'bed_upright',
  ])
  assert.ok(frames[0].cover && !frames[1].cover)
  assert.deepEqual(frames[2].bed, frames[3].bed)
  assert.equal(frames[3].full.x, motion.bedroomFloor.rest.x)
  assert.equal(frames[3].full.y, motion.bedroomFloor.rest.y)
})

test('洗漱阶段按时间推进，只在漱口和洗脸时出水', () => {
  assert.equal(motion.washMotionAt(NaN).clip, 'wash_brush')
  assert.equal(motion.washMotionAt(119_999).wait, 1)
  for (const [time, clip, water] of [
    [0, 'wash_brush', false], [120_000, 'wash_rinse', true],
    [148_000, 'wash_face', true], [203_000, 'wash_dry', false],
  ]) {
    const step = motion.washMotionAt(time)
    assert.equal(step.clip, clip)
    assert.equal(Boolean(step.water), water)
  }
})

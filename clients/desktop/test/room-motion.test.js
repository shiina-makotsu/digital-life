import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

const source = readFileSync(new URL('../room/room-motion.js', import.meta.url), 'utf8')
const motion = vm.runInNewContext(`${source}\n;({ bedroomFloor, bedroomPath, bedExitFrames, washMotionAt,
  roomAvatarWidth, roomActorHeight, roomPosePlacement, roomStepDuration, roomWalkFramesPerStep, roomWalkClip,
  planRoomWalk, sampleRoomWalk })`)

test('从床沿经走道绕到房门', () => {
  const { bedroomFloor, bedroomPath } = motion
  const path = [bedroomFloor.rest, ...bedroomPath('rest', 'door')]
  assert.equal(path.at(-1), bedroomFloor.door)
  assert.ok(path.some(({ x, y }) => x < 32 && y > 90))
  assert.ok(path.slice(1).every(({ x }, index) => x < path[index].x))
  assert.equal(bedroomPath('desk', 'desk').length, 0)
})

test('身体连续沿路线移动，站立脚的接触点维持到换脚', () => {
  const {bedroomFloor,bedroomPath,planRoomWalk,sampleRoomWalk,roomStepDuration,roomWalkFramesPerStep} = motion
  const plan=planRoomWalk(bedroomFloor.rest,bedroomPath('rest','door'),9/16)
  assert.ok(plan.steps>2)
  assert.equal(plan.end,bedroomFloor.door)
  const steps=new Map()
  const frames=new Set()
  let last=bedroomFloor.rest.x
  for(let t=0;t<plan.steps*roomStepDuration;t+=8) {
    const sample=sampleRoomWalk(plan,t,-1,0)
    assert.equal(sample.direction,-1)
    assert.ok(sample.point.x<=last)
    assert.ok(last-sample.point.x<0.32)
    if(steps.has(sample.step)) assert.deepEqual(sample.support,steps.get(sample.step))
    else steps.set(sample.step,sample.support)
    frames.add(sample.frame)
    last=sample.point.x
  }
  assert.ok(last<bedroomFloor.door.x+0.01)
  assert.equal(frames.size,roomWalkFramesPerStep*2)
  assert.equal(steps.size,plan.steps)
  assert.equal(sampleRoomWalk(plan,plan.steps*roomStepDuration,-1,0),null)
  assert.equal(planRoomWalk(bedroomFloor.rest,[bedroomFloor.rest],9/16).steps,0)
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
  for (const [clip, stature] of [['idle', 424], ['walk', 159], ['room_walk', 159], ['bed_upright', 570]]) {
    const placement = roomPosePlacement(clip, 0, 627, 627, defaultClip)
    assert.ok(Math.abs(placement.scale * stature - roomActorHeight) < 1e-9)
  }
  for (let frame = 0; frame < motion.roomWalkClip.frames; frame++) {
    const placement = roomPosePlacement('room_walk', frame, 192, 192, motion.roomWalkClip)
    assert.equal(placement.x + 96 * placement.scale, 128)
    assert.equal(placement.y + 176 * placement.scale, 210.5)
  }
})

test('从床边双脚落地后站起，脚的位置保持稳定', () => {
  const frames = motion.bedExitFrames
  assert.deepEqual(Array.from(frames, frame => frame.clip), [
    'bed_raise', 'bed_sitting', 'bed_pushing', 'bed_upright',
  ])
  assert.match(frames[0].label,/掀开被子/)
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

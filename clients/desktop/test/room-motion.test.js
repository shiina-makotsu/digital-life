import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

const source = readFileSync(new URL('../room/room-motion.js', import.meta.url), 'utf8')
const motion = vm.runInNewContext(`${source}\n;({ bedroomFloor, bedroomPath, bedExitFrames, roomWalkDuration, washMotionAt })`)

test('从床沿经走道绕到房门，步速按画面距离计算', () => {
  const { bedroomFloor, bedroomPath, roomWalkDuration } = motion
  const path = [bedroomFloor.rest, ...bedroomPath('rest', 'door')]
  assert.equal(path.at(-1), bedroomFloor.door)
  assert.ok(path.some(({ x, y }) => x < 32 && y > 90))
  assert.ok(path.slice(1).every(({ x }, index) => x < path[index].x))
  assert.equal(roomWalkDuration({ x: 0, y: 0 }, { x: 10, y: 0 }), 600)
  assert.equal(bedroomPath('desk', 'desk').length, 0)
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

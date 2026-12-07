import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

const source = readFileSync(new URL('../room/room-motion.js', import.meta.url), 'utf8')
const motion = vm.runInNewContext(`${source}\n;({ bedroomFloor, bedroomPath, roomScaleAt, roomDoorHandle, roomDoorPoint,
  bathDoorHinge, washMotionAt,
  roomAvatarWidth, roomActorHeight, roomPosePlacement, roomStepDuration, roomWalkFramesPerStep, roomWalkClip,
  planRoomWalk, sampleRoomWalk, roomWalkContact, roomWalkPlacement, paintRoomWalkFrame })`)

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
  let previous
  for(let t=0;t<plan.steps*roomStepDuration;t+=8) {
    const sample=sampleRoomWalk(plan,t,-1,0)
    assert.equal(sample.direction,-1)
    assert.ok(sample.point.x<=last)
    assert.ok(last-sample.point.x<0.32)
    if(steps.has(sample.step)) assert.deepEqual(sample.support,steps.get(sample.step))
    else steps.set(sample.step,sample.support)
    if (previous && previous.step!==sample.step) {
      assert.deepEqual(sample.feet.map(foot=>foot.ground),previous.feet.map(foot=>foot.ground))
      assert.ok(sample.feet.every(foot=>foot.lift===0))
    }
    frames.add(sample.frame)
    last=sample.point.x
    previous=sample
  }
  assert.ok(last<bedroomFloor.door.x+0.01)
  assert.equal(frames.size,roomWalkFramesPerStep*2)
  assert.equal(steps.size,plan.steps)
  const end=sampleRoomWalk(plan,plan.steps*roomStepDuration,-1,0)
  assert.deepEqual(end.point,plan.end)
  assert.equal(end.strength,0)
  assert.ok(end.feet.every(foot=>foot.lift===0 && Math.abs(foot.pitch)<1e-8))
  assert.equal(sampleRoomWalk(plan,plan.steps*roomStepDuration+1,-1,0),null)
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
  for (const [clip, stature] of [['idle', 424], ['walk', 159], ['bed_upright', 570]]) {
    const placement = roomPosePlacement(clip, 0, 627, 627, defaultClip)
    assert.ok(Math.abs(placement.scale * stature - roomActorHeight) < 1e-9)
  }
})

test('原图预览完整绘制每一张走路帧，缩放和转向都保持支撑鞋底锚点', () => {
  const {roomWalkClip,roomWalkContact,roomWalkPlacement,paintRoomWalkFrame} = motion
  assert.equal(roomWalkClip.asset,'makotsu_walk.png')
  assert.equal(roomWalkClip.frames,8)
  const atlas={naturalWidth:1024,naturalHeight:768}
  const foot={x:946,y:821}
  for (const facing of [-1,1]) {
    for (const scale of [1,2.85]) {
      for (let frame=0;frame<roomWalkClip.frames;frame++) {
        const pose=roomWalkPlacement(frame,foot,scale,facing)
        const [x,y]=roomWalkContact[frame]
        assert.ok(Math.hypot(pose.x+x*facing*scale-foot.x,pose.y+y*scale-foot.y)<1e-9)
        const calls=[]
        const ctx={
          save() {}, restore() {},
          translate(...values) { calls.push(values) },
          scale(...values) { calls.push(values) },
          drawImage(...values) { calls.push(values) },
        }
        paintRoomWalkFrame(ctx,atlas,pose)
        assert.deepEqual(calls,[
          [pose.x,pose.y], [facing*scale,scale],
          [atlas,frame%4*256,Math.floor(frame/4)*256,256,256,0,0,256,256],
        ])
      }
    }
  }
})

test('不同相机按地面深度投影，走到门边时头顶高于门把手', () => {
  for (const camera of ['full','desk','washroom']) assert.ok(motion.roomScaleAt(camera,890)>motion.roomScaleAt(camera,780))
  const floor = 881
  assert.ok(floor - motion.roomScaleAt('washroom',floor) * 570 < motion.roomDoorHandle(0,0).y - 50)
  const hinge = motion.roomDoorPoint(motion.bathDoorHinge,868,0)
  assert.deepEqual(hinge,motion.roomDoorPoint(motion.bathDoorHinge,868,1))
  assert.ok(motion.roomDoorHandle(1,0).x < motion.roomDoorHandle(0,0).x)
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

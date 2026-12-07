import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import vm from 'node:vm'

const room = ['room-motion.js', 'room-objects.js', 'room-arm.js', 'room-actor.js'].map(name =>
  readFileSync(new URL('../room/' + name, import.meta.url), 'utf8')).join('\n')
const props = vm.runInNewContext(room +
  ';({bathroomAction,deskActivity,bathroomSet,deskSet,objectGrip,roomObjectSets,bathroomMounts,bathroomTap,' +
  'bathroomReflection,bathroomReflectionFixtures,bathroomMirrorPoint,bathroomDepth,roomActorPose,' +
  'roomWashclothMesh,objectAnchor,objectAtAnchor,solveRoomArm})')

function sequence(at, duration) {
  const steps = new Map()
  for (let ms=0;ms<=duration;ms+=15) {
    const value=at(ms)
    if (!steps.has(value.id)) steps.set(value.id,value)
  }
  return steps
}

test('洗漱依顺序借用洗漱台已有物品，开关水龙头，结束后全部归位',()=>{
  const steps=sequence(props.bathroomAction,41000)
  assert.deepEqual([...steps.keys()].filter(id=>!/^(grasp|release)-/.test(id)),
    ['reach-brush','lift-brush','brush','open-faucet','take-cup','fill-cup',
    'return-brush','drink-rinse','rinse','spit','return-cup','reach-towel','take-towel','wet-towel','close-faucet','wipe','hang-towel','wash-done'])
  assert.equal(steps.get('reach-brush').held.length,0)
  assert.equal(steps.get('brush').held[0].name,'toothbrush')
  assert.equal(steps.get('brush').water,false)
  assert.deepEqual(Array.from(steps.get('fill-cup').held, o=>o.name),['toothbrush','rinseCup'])
  assert.equal(steps.get('wet-towel').water,true)
  assert.equal(steps.get('wipe').water,false)
  assert.equal(steps.get('wash-done').held.length,0)
  for(const o of steps.values()) for(const h of o.held) assert.ok(props.bathroomSet[h.name])
  assert.ok(props.bathroomAction(41000).finished)
})

test('先张手触碰，再收指，合拢才能带走物品，归位之后松手',()=>{
  const reach=props.bathroomAction(720)
  assert.equal(reach.grips.left.stage,'reach')
  assert.equal(reach.grips.left.curl,0)
  const grasp=props.bathroomAction(975)
  assert.equal(grasp.id,'grasp-toothbrush')
  assert.ok(grasp.grips.left.curl>0 && grasp.grips.left.curl<1)
  assert.equal(grasp.held.length,0)
  assert.deepEqual(grasp.left, props.objectGrip(props.bathroomSet.toothbrush))
  const lifted=props.bathroomAction(1150)
  assert.equal(lifted.held[0].name,'toothbrush')
  assert.equal(lifted.grips.left.curl,1)
  const steps=sequence(props.bathroomAction,41000)
  const release=steps.get('release-toothbrush')
  assert.ok(release.grips.left.curl>0)
  assert.equal(release.grips.left.stage,'release')
  assert.deepEqual(release.left,props.objectGrip(props.bathroomSet.toothbrush))
})
test('在场景已有座椅就座，写字和倒水使用同一份场景物件清单',()=>{
  const write=sequence(ms=>props.deskActivity('draft',ms),15000)
  assert.ok(write.has('desk-sit'))
  assert.ok(write.get('desk-sit').seat<write.get('writing').seat)
  assert.ok(write.get('slide-paper').placed.paper)
  assert.equal(write.get('writing').held[0].name,'pen')
  assert.equal(write.get('writing-done').held.length,0)
  const drink=sequence(ms=>props.deskActivity('drink_water',ms),13000)
  assert.equal(drink.get('pour-water').held[0].name,'kettle')
  assert.equal(drink.get('pour-water').pour,true)
  assert.equal(drink.get('sip').held[0].name,'deskCup')
  assert.equal(drink.get('drink-done').held.length,0)
  for(const row of [...write.values(),...drink.values()]) for(const item of row.held)
    assert.ok(Object.hasOwn(props.deskSet,item.name))
  assert.ok(props.roomObjectSets.full.chair && props.roomObjectSets.desk.chair)
})

test('镜面和镜后的角色共用站位，水盆和台面受镜框遮挡', () => {
  const [x, y, w, h] = props.bathroomMounts.mirror
  const projection = props.bathroomReflection()
  assert.ok(projection.scale < props.bathroomReflection(props.bathroomDepth.tap).scale)
  const steps = sequence(props.bathroomAction, 35000)
  for (const stage of ['brush', 'open-faucet', 'drink-rinse', 'spit', 'return-cup', 'wet-towel', 'wipe']) {
    const pose = props.roomActorPose(steps.get(stage), 0)
    assert.ok(pose.rear && !pose.profile)
    assert.ok(Math.abs(pose.point.x - x - w / 2) < 2)
    const mouth = props.bathroomMirrorPoint(pose.mouth)
    assert.ok(mouth.x > x && mouth.x < x + w && mouth.y > y && mouth.y < y + h - 60)
  }
  for (const fixture of props.bathroomReflectionFixtures.filter(p => p.art !== 'bath-tap')) {
    assert.ok(props.bathroomMirrorPoint({ x: fixture.x, y: fixture.y - fixture.h / 2 }, fixture.depth).y >= y + h)
  }
})

test('拨动龙头时握点和手指同步，俯身漱口时脚留在原地', () => {
  const soles = props.roomActorPose(props.bathroomAction(0), 0).legs.map(leg => leg.sole)
  let opened = false, closed = false, bowed = false
  for (let ms = 11900; ms < 29000; ms += 20) {
    const state = props.bathroomAction(ms)
    if (state.spit > .9) {
      const pose = props.roomActorPose(state, ms)
      assert.deepEqual(pose.legs.map(leg => leg.sole), soles)
      assert.ok(pose.hipTurn >= .39 && pose.spine[0].joint.z > 77)
      assert.ok(pose.mouth.y < props.bathroomMounts.sink.y)
      bowed = true
    }
    if (!['open-faucet', 'close-faucet'].includes(state.id) || state.grips.right.curl < .98) continue
    const pose = props.roomActorPose(state, ms)
    const { contact } = props.solveRoomArm(pose.shoulder(1), state.right, 1, pose.scale, state.grips.right)
    const grip = props.bathroomTap(state.valve).grip
    assert.ok(Math.hypot(contact.x - grip.x, contact.y - grip.y) < 1.2)
    if (state.id === 'open-faucet') opened = true
    else closed = true
  }
  assert.ok(opened && closed && bowed)
})

test('接水时牙杯开口在水流下，放杯先落稳再松手', () => {
  const { rinseCup } = props.bathroomSet
  const resting = props.objectGrip(rinseCup)
  let filled = 0, released = 0, lowered = 0
  for (let ms = 14300; ms < 22200; ms += 20) {
    const state = props.bathroomAction(ms)
    const held = state.held.find(item => item.name === 'rinseCup')
    if (state.id === 'release-rinseCup') {
      assert.deepEqual(state.right, resting)
      released++
    }
    if (!held) continue
    const pose = props.roomActorPose(state, ms)
    const { contact } = props.solveRoomArm(pose.shoulder(1), state.right, 1, pose.scale, state.grips.right, held.angle)
    const cup = props.objectAtAnchor({ ...rinseCup, angle: held.angle }, rinseCup.grip, contact)
    if (state.id === 'fill-cup' && state.catchWater) {
      const opening = props.objectAnchor(cup, rinseCup.opening)
      assert.ok(Math.abs(opening.x - props.bathroomMounts.spout.x) < 1.5)
      filled++
    }
    if (state.id === 'return-cup' && state.right.x === resting.x && state.right.y < resting.y - 1) lowered++
  }
  assert.ok(filled > 10 && released > 5 && lowered > 5)
})

test('小洗脸巾在手指处固定，随姿势弯曲且维持布长', () => {
  const { towel, bathTowel } = props.bathroomSet
  const grasp = props.objectGrip(towel)
  assert.ok(towel.w < bathTowel.w * .6 && towel.h < bathTowel.h * .55)
  const shapes = [0, 170, 340, 510].map(at => props.roomWashclothMesh({ ...towel, angle: 0 }, 1, at, .86))
  assert.ok(Math.max(...shapes.map(shape => shape.vertices.at(-1)[1].x))
    - Math.min(...shapes.map(shape => shape.vertices.at(-1)[1].x)) > 2)
  for (const { vertices, rows } of shapes) {
    assert.deepEqual(vertices[1][1], grasp)
    for (let i = 1; i < rows.length; i++) {
      const a = vertices[i - 1][1], b = vertices[i][1]
      assert.ok(Math.abs(Math.hypot(b.x - a.x, b.y - a.y) - towel.h * (rows[i] - rows[i - 1])) < 1e-8)
    }
  }
})

test('捏起洗脸巾时拢起指间布边，下摆保留宽度，松手后布边复原', () => {
  const { towel } = props.bathroomSet
  const grip = props.objectGrip(towel)
  const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y)
  const hanging = props.roomWashclothMesh(towel, 0, 200).vertices
  const restWidth = distance(hanging[1][0], grip)
  const hemWidth = distance(hanging.at(-1)[0], hanging.at(-1).at(-1))
  for (const angle of [0, .52, .94]) {
    for (const at of [0, 200, 440]) {
      const posed = props.objectAtAnchor({ ...towel, angle }, towel.grip, grip)
      const pinched = props.roomWashclothMesh(posed, 1, at, 1).vertices
      const relaxed = props.roomWashclothMesh(posed, 0, at, 1).vertices
      assert.ok(distance(pinched[1][1], grip) < 1e-8)
      assert.ok(distance(pinched[1][0], grip) < restWidth * .2)
      assert.ok(distance(pinched.at(-1)[0], pinched.at(-1).at(-1)) > hemWidth * .95)
      assert.ok(relaxed.every((row, i) => row.every((point, j) => distance(point, hanging[i][j]) < 1e-8)))
    }
  }
})

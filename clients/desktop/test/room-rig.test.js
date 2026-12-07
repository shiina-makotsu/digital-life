import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import vm from 'node:vm'

const source = ['room-motion.js', 'room-objects.js', 'room-arm.js', 'room-rig-parts.js', 'room-nightwear-art.js',
  'room-sleepwear.js', 'room-actor.js'].map(name =>
  readFileSync(new URL('../room/' + name, import.meta.url), 'utf8')).join('\n')
const rig = vm.runInNewContext(source +
  '\n;({roomActorPose, solveRoomKnee, deskApproach, deskSet, deskWalkDuration,' +
  'deskSeatPose,roomWalkingState,roomHipPoint,roomTailMesh,roomWingAttachment,roomAxisPoint,' +
  'bathroomDoorAction,roomDoorHandle,solveRoomArm,bathroomAction,roomPitchedHeadPoint,roomWipeFace,roomWipeRear,' +
  'paintRoomRig,roomRigParts,roomSleeveMesh,roomArmSize,roomWalkArmSwing,roomSwingArm,' +
  'roomProfileNeckPoint,roomHeadPoint,roomScaleAt,deskActivity,deskChairPoint,deskSeatContactAt,' +
  'roomProfileCoatMesh,roomTrouserFront,roomNightwearView,roomNightwearRegion,roomNightwearMesh,' +
  'bedExitAction,bedExitDuration,dressingAction,wardrobeDuration,roomFittedNightwear,roomFittedSkirt,roomNightArmSize,' +
  'roomNightwearSegment,paintNightwearSegment,roomNightwearFoot,rotateArmPoint})')

function length(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y, (a.z || 0) - (b.z || 0))
}

test('睡裙的左右侧各用独立布面，内裤和睡裙的背面尾孔对齐实际尾根', () => {
  const wardrobe = rig.dressingAction(3220, 'coat', 'pajamas')
  const left = rig.roomActorPose({ ...wardrobe, profile: true, facing: -1 }, 3220)
  const right = rig.roomActorPose({ ...wardrobe, profile: true, facing: 1 }, 3220)
  assert.equal(rig.roomNightwearView(left), 'left')
  assert.equal(rig.roomNightwearView(right), 'right')
  assert.notEqual(rig.roomNightwearRegion('dress', 'left')[0], rig.roomNightwearRegion('dress', 'right')[0])
  for (const hip of [-.22, .06, .25]) {
    const back = rig.roomActorPose({ ...wardrobe, profile: false, rear: true, posture: { hip } }, 3220)
    const view = rig.roomNightwearView(back)
    assert.equal(view, 'back')
    assert.equal(rig.roomNightwearView(back, true), 'front')
    const { root } = rig.roomTailMesh(back)
    for (const [piece, opening] of [['dress', .458], ['briefs', .306]]) {
      const region = rig.roomNightwearRegion(piece, view)
      const { vertices, rows, columns } = rig.roomNightwearMesh(back, view, piece, region)
      const row = rows.findIndex(sample => Math.abs(sample - opening * region[5]) < 1e-6)
      assert.ok(row >= 0)
      assert.ok(length(vertices[row][Math.floor(columns.length / 2)], root) < 1)
    }
  }
})

test('掀被、坐起和站稳时睡裙腰线共用网格，裙摆不翻折', () => {
  const cross = (a, b, c) => (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)
  for (let age = 0; age <= rig.bedExitDuration; age += 24) {
    const pose = rig.roomActorPose(rig.bedExitAction(age, 'pajamas'), age)
    const view = rig.roomNightwearView(pose)
    const { vertices,region,rows,columns } = rig.roomFittedSkirt(pose,view)
    const waist = rows.indexOf(-region[3])
    assert.ok(waist>0 && waist<rows.length-1)
    for (const [i,x] of columns.entries()) {
      const bind={x:pose.bindPelvis.x+region[2]+x,y:pose.bindPelvis.y}
      assert.ok(length(vertices[waist][i],rig.roomAxisPoint(pose.spine,bind,pose.rear))<.001)
    }
    for (let row = 1; row < vertices.length; row++) {
      for (let col = 1; col < vertices[row].length; col++) {
        const [a, b] = vertices[row - 1].slice(col - 1, col + 1)
        const [c, d] = vertices[row].slice(col - 1, col + 1)
        assert.ok(cross(a, b, c) > 0 && cross(d, c, b) > 0, `frame ${age}, row ${row}, column ${col}`)
      }
    }
  }
})

test('夜间肢体与躯干各有部件，胸廓和骨盆保持刚性', () => {
  for (const prefix of ['front','side']) {
    const names=['UpperArm','Forearm','Hand','Grip','Thigh','Shin','Foot','Pelvis','Waist','Chest','Neck']
    const slots=names.map(name=>rig.roomFittedNightwear[prefix+name].slice(0,2).join(','))
    assert.equal(new Set(slots).size,names.length)
  }
  const pose=rig.roomActorPose({point:{x:840,y:838},outfit:'underwear',posture:{hip:.29,spine:.38}},100)
  const chest=pose.spine.filter(({bind})=>pose.bindPelvis.y-bind.y>81 && pose.bindPelvis.y-bind.y<148)
  const hips=pose.spine.slice(-2)
  assert.ok(chest.length>=2)
  assert.ok(chest.every(node=>node.turn===chest[0].turn))
  assert.equal(hips[0].turn,hips[1].turn)
  assert.notEqual(chest[0].turn,hips[0].turn)
  assert.ok(Math.abs(length(chest[0].joint,chest[1].joint)-length(chest[0].bind,chest[1].bind))<1e-6)
  const shoulder={x:99,y:100}, elbow={x:99,y:187}, wrist={x:176,y:187}
  const upper=rig.roomNightwearSegment(shoulder,elbow,87)
  const fore=rig.roomNightwearSegment(elbow,wrist,77)
  assert.equal(upper.angle,0)
  assert.equal(fore.angle,-Math.PI/2)
  assert.equal(fore.from,elbow)
  const draws=[]
  const ctx={save(){},restore(){},translate(){},rotate(){},scale(){},drawImage(_,x,y){draws.push([x,y].join(','))}}
  rig.paintNightwearSegment(ctx,{},'frontUpperArm',upper,1)
  rig.paintNightwearSegment(ctx,{},'frontForearm',fore,1)
  assert.notEqual(draws[0],draws[1])
})

test('夜间起床和换装帧保持大腿与小腿长度，掀被期间手扣住被角', () => {
  const sequences = [
    ...[-1,0,1].map(roll=>[rig.bedExitDuration,age=>rig.bedExitAction(age,'pajamas',true,{roll})]),
    [rig.wardrobeDuration('coat','pajamas'),age=>rig.dressingAction(age,'coat','pajamas')],
  ]
  for (const [duration,stateAt] of sequences) {
    for (let age=0;age<=duration;age+=24) {
      const state=stateAt(age), pose=rig.roomActorPose(state,age)
      if (!pose.nightwear) continue
      for (const leg of pose.legs) {
        const {hip,knee}=rig.solveRoomKnee(leg,pose.drop)
        assert.ok(Math.abs(length(hip,knee)-leg.upper)<.05,`thigh at ${state.id} ${age}`)
        assert.ok(Math.abs(length(knee,leg.ankle)-leg.lower)<.05,`shin at ${state.id} ${age}`)
      }
      for (const [index,leg] of pose.legs.entries()) {
        const foot=rig.roomNightwearFoot(pose,index)
        assert.deepEqual(foot.joint,pose.trousers[index].ankle)
        if (!leg.freeAnkle) {
          const sole=rig.rotateArmPoint(-foot.pivot.x,-foot.pivot.y,foot.angle)
          assert.ok(length({x:foot.joint.x+sole.x,y:foot.joint.y+sole.y},leg.sole)<1e-6)
        } else if (leg.freeAnkle===1) {
          const shank=rig.roomNightwearSegment(pose.trousers[index].knee,foot.joint,leg.lower)
          const relative=Math.atan2(Math.sin(foot.angle-shank.angle),Math.cos(foot.angle-shank.angle))
          assert.ok(relative>=-.460001 && relative<=.680001)
        }
      }
      if (state.quiltGrip==='left') {
        const hand=rig.solveRoomArm(pose.shoulder(0),state.left,-1,pose.scale,state.grips.left,0,0,
          rig.roomNightArmSize,state.bedSupport.armPoles[0])
        assert.ok(Math.hypot(hand.contact.x-state.left.x,hand.contact.y-state.left.y)<.1,`grip at ${age}`)
      }
    }
  }
})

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

test('坐下时髋膝踝保持固定骨长', () => {
  const root = { x: 820, y: 839 }
  const poses = Array.from({ length: 21 }, (_, i) => ({ point: root, seat: i / 20 }))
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

test('坐稳后两膝抵达坐垫前沿，小腿从椅沿外垂下', () => {
  const contact = rig.deskWalkDuration + rig.deskSeatContactAt
  const moved = { ...rig.deskSet, chair:{ ...rig.deskSet.chair, x:1044, y:634 } }
  for (const objects of [rig.deskSet, moved]) {
    const seat = rig.deskSeatPose(objects)
    for (const state of [rig.deskApproach(contact, objects), rig.deskApproach(contact + 122, objects),
      seat, rig.deskActivity('draft', 11000, objects)]) {
      const pose = rig.roomActorPose(state, 0)
      for (const [i, uv] of [[.03,.574], [.047,.643]].entries()) {
        const lip = rig.deskChairPoint(objects.chair, ...uv, state.chairLoad)
        const { hip, knee, ankle } = pose.trousers[i]
        const front = pose.place(knee), bottom = pose.place(ankle)
        assert.ok(front.x >= lip.x - 26 && front.x <= lip.x + 6)
        assert.ok(front.y >= lip.y - 20 && front.y <= lip.y + 3)
        assert.ok(pose.place(hip).x - front.x > 110)
        assert.ok(bottom.y - front.y > 3 * Math.abs(bottom.x - front.x))
        assert.ok(length(pose.place(pose.legs[i].sole), seat.soles[i]) < 1e-8)
      }
    }
  }
})

test('毛巾步态的外袍与内衬绕开裤腿，俯身时布面也不翻折', () => {
  const region = rig.roomRigParts.walk_coat_outer
  const states = [
    ...[24400, 24804, 25100, 25350].map(at => [at, rig.roomWalkingState(rig.bathroomAction(at), 'washroom')]),
    ...[3700, 4733, 6250, 11000].map(at => [at, rig.deskActivity('draft', at)]),
  ]
  const cross = (a, b, c) => (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)
  for (const [at, state] of states) {
    const pose = rig.roomActorPose(state, at + 10000)
    const { vertices } = rig.roomProfileCoatMesh(pose, region)
    for (let i = 1; i < vertices.length; i++) {
      for (let j = 1; j < vertices[i].length; j++) {
        const [a, b] = vertices[i - 1].slice(j - 1, j + 1)
        const [c, d] = vertices[i].slice(j - 1, j + 1)
        assert.ok(cross(a, b, c) > 0 && cross(d, c, b) > 0, `frame ${at}, row ${i}, column ${j}`)
      }
    }
    if (at !== 24804) continue
    const leg = pose.trousers[1]
    const edge = vertices.map(row => row.at(-1))
    const i = edge.findIndex(point => point.y >= leg.knee.y)
    const a = edge[i - 1], b = edge[i]
    const edgeX = a.x + (b.x - a.x) * (leg.knee.y - a.y) / (b.y - a.y)
    assert.ok(edgeX - rig.roomTrouserFront(leg.vertices, leg.knee.y) > 4)
  }
})

test('走到椅前时髋部连续移动，收步和落座共用两处鞋底接触点', () => {
  const stop=rig.deskApproach(rig.deskWalkDuration-1,rig.deskSet)
  const sit=rig.deskApproach(rig.deskWalkDuration,rig.deskSet)
  assert.equal(sit.id,'desk-sit')
  assert.deepEqual(stop.soles,sit.soles)
  assert.equal(sit.seat,0)
  let previous, inMotion=0
  for (let age=0;age<=rig.deskWalkDuration;age+=10) {
    const state=rig.deskApproach(age,rig.deskSet)
    const pose=rig.roomActorPose(state.walk?rig.roomWalkingState(state,'desk'):state,age)
    const hip=pose.place(rig.roomHipPoint(pose,pose.bindPelvis))
    if (previous) assert.ok(length(hip,previous)<4.6,age)
    previous=hip
    if (!state.walk) continue
    inMotion++
    for (const leg of pose.legs) {
      const {hip,knee}=rig.solveRoomKnee(leg,pose.drop)
      assert.ok(Math.abs(length(hip,knee)-leg.upper)<1e-8)
      assert.ok(Math.abs(length(leg.ankle,knee)-leg.lower)<1e-8)
    }
  }
  assert.ok(inMotion>200)
})

test('翼根跟随上背，尾根随骨盆移动，弯折全过程保留同一尾长', () => {
  const states=[rig.bathroomAction(33300),rig.bathroomDoorAction({x:1490,y:881},true,.55),
    rig.deskSeatPose(rig.deskSet),rig.roomWalkingState(rig.deskApproach(1320,rig.deskSet),'desk')]
  for (const state of states) {
    const pose=rig.roomActorPose(state,340)
    const tail=rig.roomTailMesh(pose)
    const socket={x:pose.profile?330:280,y:316}
    assert.deepEqual(tail.root,rig.roomHipPoint(pose,socket))
    assert.deepEqual(tail.centers[0],tail.root)
    let span=0
    for (let i=1;i<tail.centers.length;i++) span+=length(tail.centers[i-1],tail.centers[i])
    assert.ok(Math.abs(span-226)<1e-8)
    for (const side of [0,1]) {
      const attachment=rig.roomWingAttachment(pose,side)
      if (attachment) assert.deepEqual(attachment.joint,rig.roomAxisPoint(pose.spine,attachment.bind,pose.rear))
    }
  }
})

test('手指在拨动门锁和转动门扇期间接触同一门把，双脚保持原位', () => {
  const foot={x:1490,y:881}
  for (const opening of [false,true]) {
    const stand=rig.bathroomDoorAction(foot,opening,0)
    for (let age=.26;age<=.86;age+=.015) {
      const state=rig.bathroomDoorAction(foot,opening,age)
      const pose=rig.roomActorPose(state,age)
      const grip=state.grips.right
      const hand=rig.solveRoomArm(pose.shoulder(1),state.right,1,pose.scale,grip,-.32*state.door.latch,1)
      const lever=rig.roomDoorHandle(state.door.open,state.door.latch)
      assert.ok(Math.hypot(hand.contact.x-lever.x,hand.contact.y-lever.y)<1e-8)
      assert.deepEqual(state.soles,stand.soles)
    }
  }
})

test('侧脸沿上颈转动，颈根在领内跟随上身', () => {
  const state = rig.deskSeatPose(rig.deskSet)
  const lower = { x: 334, y: 159 }, upper = { x: 334, y: 133 }
  const jaw = { x: 369, y: 146 }
  const low = rig.roomActorPose({ ...state, posture: { ...state.posture, head: -.16 } }, 0)
  const high = rig.roomActorPose({ ...state, posture: { ...state.posture, head: .22 } }, 0)
  assert.deepEqual(low.neck, high.neck)
  assert.deepEqual(low.head.joint, high.head.joint)
  for (const pose of [low, high]) {
    assert.deepEqual(rig.roomProfileNeckPoint(pose, lower), rig.roomAxisPoint(pose.spine, lower, false))
    assert.deepEqual(rig.roomProfileNeckPoint(pose, upper), rig.roomHeadPoint(pose.head, upper))
    assert.ok(rig.roomHeadPoint(pose.head,jaw).y < rig.roomProfileNeckPoint(pose,lower).y)
  }
})

test('空手走路时前摆的手臂对应另一侧脚，手指朝下且手肘轻弯', () => {
  const swings = new Set()
  for (let age=450;age<1950;age+=25) {
    const state = rig.deskApproach(age,rig.deskSet)
    const pose = rig.roomActorPose(rig.roomWalkingState(state,'desk'),age)
    const left = rig.roomWalkArmSwing(pose,state.walk,0)
    const right = rig.roomWalkArmSwing(pose,state.walk,1)
    assert.ok(Math.abs(left+right) < 1e-12)
    if (Math.abs(left)>.2) swings.add(Math.sign(left))
    for (const [i,swing] of [left,right].entries()) {
      const arm = rig.roomSwingArm(pose.shoulder(i),pose.scale,pose.facing,swing)
      assert.equal(arm.row,2)
      assert.ok(arm.contact.y > arm.wrist.y && arm.wrist.y > arm.elbow.y)
      assert.ok(Math.abs(length(arm.shoulder,arm.elbow)/pose.scale - rig.roomArmSize.upper) < 1e-8)
      assert.ok(Math.abs(length(arm.elbow,arm.wrist)/pose.scale - rig.roomArmSize.fore) < 1e-8)
    }
  }
  assert.deepEqual([...swings].sort(),[-1,1])
})

test('门边用该机位的地面作尺度，门把位于人物腰肘附近', () => {
  const foot = { x: 1442, y: 881 }
  const state = rig.bathroomDoorAction(foot,true,.49)
  const pose = rig.roomActorPose(state,0)
  const top = pose.place(rig.roomHeadPoint(pose.head,{ x: 342, y: 37 }))
  const handle = rig.roomDoorHandle(state.door.open,state.door.latch)
  const handleRatio = (foot.y-handle.y)/(foot.y-top.y)
  assert.ok(handleRatio > .57 && handleRatio < .65, handleRatio)
  assert.ok(rig.roomScaleAt('washroom',foot.y,foot.x) > rig.roomScaleAt('washroom',851,705)*1.36)
})

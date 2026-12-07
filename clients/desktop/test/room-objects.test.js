import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import vm from 'node:vm'

const room = ['room-motion.js', 'room-objects.js', 'room-arm.js', 'room-actor.js'].map(name =>
  readFileSync(new URL('../room/' + name, import.meta.url), 'utf8')).join('\n')
const props = vm.runInNewContext(room +
  ';({bathroomAction,deskActivity,bathroomSet,deskSet,objectGrip,roomObjectSets,bathroomMounts,bathroomTap,' +
  'bathroomReflection,bathroomReflectionFixtures,bathroomMirrorPoint,bathroomDepth,roomActorPose,' +
  'roomWashclothMesh,objectAnchor,objectAtAnchor,solveRoomArm,deskMeal,bedExitAction,' +
  'bedExitDuration,bedQuiltPoint,bedQuiltCorner,writingTip,deskApproach,deskSeat,deskSeatContactAt,deskSitDuration,' +
  'deskApproachDuration,deskChairPoint,solveRoomKnee,roomBowlLid,bedRestAction,bedsideSet,phoneCardAnchor,' +
  'dressingAction,wardrobeDuration,bedHeadContact,roomHeadPoint,roomNightArmSize,shirtDuration,' +
  'shirtDetachTime,shirtButtonTime,shirtButtonsStart,shirtNearSleeveStart,shirtFarSleeveStart,' +
  'shirtFastenings,roomNightShoulderBind,roomShirtPanelPoint,roomShirtSleeveJoints})')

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
  const write=sequence(ms=>props.deskActivity('draft',ms),21000)
  assert.equal(write.keys().next().value,'room-walk')
  assert.ok(write.has('desk-sit'))
  assert.ok(write.get('desk-sit').seat<write.get('writing').seat)
  assert.ok(write.get('slide-paper').placed.paper)
  assert.equal(write.get('writing').held[0].name,'pen')
  assert.equal(write.get('writing-done').held.length,0)
  const drink=sequence(ms=>props.deskActivity('drink_water',ms),18000)
  assert.equal(drink.get('pour-water').held[0].name,'kettle')
  assert.equal(props.deskActivity('drink_water',7310).pour,true)
  assert.equal(drink.get('sip').held[0].name,'deskCup')
  assert.equal(drink.get('drink-done').held.length,0)
  for(const row of [...write.values(),...drink.values()]) for(const item of row.held)
    assert.ok(Object.hasOwn(props.deskSet,item.name))
  assert.ok(props.roomObjectSets.full.chair && props.roomObjectSets.desk.chair)
})

test('先屈膝再加载坐垫，髋部和坐垫同动，脚底和椅轮保持支撑', () => {
  const {deskApproach,deskSet,deskSeat,deskSeatContactAt,deskSitDuration,deskApproachDuration,
    deskChairPoint,roomActorPose,solveRoomKnee} = props
  const sit = deskApproachDuration - deskSitDuration
  const contact = sit + deskSeatContactAt
  const initial = deskApproach(contact,deskSet)
  const maxLoad = deskApproach(contact+122,deskSet)
  const rest = props.deskActivity('seat',deskApproachDuration,deskSet)
  assert.ok(deskApproach(sit+600,deskSet).seat > 0 && deskApproach(sit+600,deskSet).seat < 1)
  assert.ok(maxLoad.point.y > rest.point.y && rest.point.y > initial.point.y)
  assert.ok(maxLoad.chairLoad.cushion > maxLoad.chairLoad.column)
  for (let age=sit;age<=deskApproachDuration;age+=12) {
    const state = deskApproach(age,deskSet)
    const pose = roomActorPose(state,age)
    const seat = deskChairPoint(deskSet.chair,...deskSeat.anchor,state.chairLoad)
    assert.deepEqual(state.soles,initial.soles)
    assert.deepEqual(deskChairPoint(deskSet.chair,.62,.975,state.chairLoad),
      props.objectAnchor(deskSet.chair,[.62,.975]))
    if (age>=contact) assert.ok(Math.abs(seat.y-state.point.y-deskSeat.hipPad*pose.scale)<1e-8)
    else assert.equal(state.chairLoad.cushion,0)
    for (const leg of pose.legs) {
      const {hip,knee}=solveRoomKnee(leg,pose.drop)
      assert.ok(Math.abs(Math.hypot(knee.x-hip.x,knee.y-hip.y,knee.z)-leg.upper)<1e-8)
      assert.ok(Math.abs(Math.hypot(knee.x-leg.ankle.x,knee.y-leg.ankle.y,knee.z-leg.ankle.z)-leg.lower)<1e-8)
    }
  }
})

test('入睡贴枕，掀被时手与布边同动，撑床与双脚落地后保持原位', () => {
  for (const roll of [0,-1,1]) {
    const rest=props.bedRestAction(200,props.bedsideSet,false,{roll},true,'underwear')
    const pose=props.roomActorPose(rest,200)
    const head=pose.place(props.roomHeadPoint(pose.head,props.bedHeadContact))
    assert.equal(rest.eyesClosed,1)
    assert.ok(Math.hypot(head.x-rest.bedSupport.pillow.x,head.y-rest.bedSupport.pillow.y)<.01)
  }
  for(let age=790;age<=1720;age+=30) {
    const state=props.bedExitAction(age), pose=props.roomActorPose(state,age)
    const grip=props.bedQuiltPoint(...props.bedQuiltCorner,state.quiltOpen)
    const joint=props.solveRoomArm(pose.shoulder(0),state.left,-1,pose.scale,state.grips.left,
      0,0,props.roomNightArmSize,state.bedSupport.armPoles[0])
    assert.ok(Math.hypot(joint.contact.x-grip.x,joint.contact.y-grip.y)<1)
  }
  const sitting=props.bedExitAction(3510), standing=props.bedExitAction(props.bedExitDuration)
  assert.deepEqual(sitting.soles,standing.soles)
  assert.equal(sitting.seat,1)
  assert.equal(standing.seat,0)
  assert.ok(standing.point.y < sitting.point.y - 25)
  assert.deepEqual(Array.from(sitting.bedSupport.feet),[true,true])
  const palm = props.bedExitAction(1410).right
  for (let age=1410;age<=3900;age+=20) {
    const state = props.bedExitAction(age)
    const pose = props.roomActorPose(state,age)
    assert.deepEqual(state.right,palm)
    const support = props.solveRoomArm(pose.shoulder(1),state.right,1,pose.scale,null,0,0,
      props.roomNightArmSize,state.bedSupport.armPoles[1]).contact
    assert.ok(Math.hypot(support.x-palm.x,support.y-palm.y)<1, `palm at ${age}`)
    for (const [index,landed] of state.bedSupport.feet.entries()) {
      if (landed) assert.deepEqual(state.soles[index],sitting.soles[index])
    }
  }
})

test('睡眠闭眼，降温时经过内搭换睡衣', () => {
  const {bedRestAction,bedsideSet,dressingAction,wardrobeDuration} = props;
  assert.equal(bedRestAction(200,bedsideSet,false,null,true,'underwear').eyesClosed,1);
  assert.equal(bedRestAction(200,bedsideSet,true,null,false,'underwear').eyesClosed,0);
  const outfits = (from,to) => [...new Set(Array.from({length:120},(_,i)=>
    dressingAction(wardrobeDuration(from,to)*i/119,from,to).outfit))];
  assert.deepEqual(outfits('coat','pajamas'),['coat','underwear','pajamas']);
  assert.deepEqual(outfits('coat','underwear'),['coat','underwear']);
  assert.deepEqual(outfits('pajamas','coat'),['pajamas','underwear','coat']);
});

test('脱完两只鞋才脱丝袜，晨起穿好两只丝袜才穿鞋', () => {
  const {dressingAction,wardrobeDuration} = props
  const takeOff = ['wardrobe-take-off-coat','wardrobe-take-off-shirt',
    'wardrobe-take-off-shoes','wardrobe-take-off-stockings']
  const steps = (from,to) => [...sequence(ms=>dressingAction(ms,from,to),wardrobeDuration(from,to)).keys()]
  assert.deepEqual(steps('coat','pajamas'),['wardrobe-door',...takeOff,'wardrobe-put-on-dress'])
  assert.deepEqual(steps('coat','underwear'),['wardrobe-door',...takeOff])
  assert.deepEqual(steps('pajamas','coat'),['wardrobe-door','wardrobe-take-off-dress',
    'wardrobe-put-on-stockings','wardrobe-put-on-shoes','wardrobe-put-on-shirt','wardrobe-put-on-coat'])
  assert.deepEqual(steps('underwear','coat'),['wardrobe-door',
    'wardrobe-put-on-stockings','wardrobe-put-on-shoes','wardrobe-put-on-shirt','wardrobe-put-on-coat'])

  const removeCoat = dressingAction(620+2300*.48,'coat','pajamas').wardrobeLayers
  assert.ok(removeCoat.coat>0 && removeCoat.coat<1 && removeCoat.shirt===1)
  const removeShirt = dressingAction(620+2300+props.shirtDuration*.5,'coat','pajamas').wardrobeLayers
  assert.equal(removeShirt.coat,0)
  assert.equal(removeShirt.shirt,1)
  const shoesStart = 620+2300+props.shirtDuration, oneShoe = 3640/2
  const boot = dressingAction(shoesStart+oneShoe*.59,'coat','pajamas')
  assert.equal(boot.garment.kind,'boot')
  assert.deepEqual(Array.from(boot.wardrobeLayers.boots),[true,false])
  const stockingsStart = shoesStart+3640, oneStocking = 4120/2
  const right = dressingAction(stockingsStart+oneStocking*.51,'coat','pajamas')
  const left = dressingAction(stockingsStart+oneStocking*1.51,'coat','pajamas')
  assert.equal(right.footwearSide,'right')
  assert.equal(left.footwearSide,'left')
  assert.ok(right.wardrobeLayers.stockings[1]>.1 && right.wardrobeLayers.stockings[1]<.9)
  assert.equal(right.wardrobeLayers.stockings[0],0)
  assert.ok(left.wardrobeLayers.stockings[0]>.1 && left.wardrobeLayers.stockings[0]<.9)
  assert.equal(left.wardrobeLayers.stockings[1],1)
  for (const [from,to] of [['coat','pajamas'],['underwear','coat']]) {
    for (let age=0;age<wardrobeDuration(from,to);age+=30) {
      const state=dressingAction(age,from,to)
      if (state.id.endsWith('-stockings')) assert.ok(state.wardrobeLayers.boots.every(boot=>!boot))
      if (state.id.endsWith('-shoes')) assert.ok(state.wardrobeLayers.stockings.every(edge=>edge===0))
    }
  }
  assert.equal(dressingAction(wardrobeDuration('coat','underwear'),'coat','underwear').outfit,'underwear')
})

test('脱衣和穿衣各阶段都面向衣柜，逐颗解扣并依次退出两袖', () => {
  const {
    dressingAction,roomActorPose,solveRoomArm,roomNightArmSize,shirtDuration,shirtDetachTime,
    shirtButtonTime,shirtButtonsStart,shirtNearSleeveStart,shirtFarSleeveStart,wardrobeDuration,
  } = props
  const takeOff = age=>dressingAction(620+2300+age,'coat','pajamas')
  const putOn = age=>dressingAction(wardrobeDuration('underwear','coat')-620-2300-shirtDuration+age,'underwear','coat')
  for (const [from,to] of [['coat','pajamas'],['pajamas','coat'],['coat','underwear'],['underwear','coat']]) {
    for (let age=0;age<=wardrobeDuration(from,to);age+=16) {
      const pose=roomActorPose(dressingAction(age,from,to),age)
      assert.equal(pose.profile,true)
      assert.equal(pose.facing,1)
    }
  }
  for (let button=0; button<5; button++) {
    const age=shirtButtonsStart+button*shirtButtonTime
    const held = takeOff(age+225), freed = takeOff(age+445)
    assert.equal(held.shirtStage.index,button)
    assert.ok(held.shirtWear.released.every((value,index)=>value===Number(index<button)))
    assert.ok(freed.shirtWear.released.every((value,index)=>value===Number(index<=button)))
    const pose = roomActorPose(held,age+225)
    const hand = solveRoomArm(pose.shoulder(1),held.right,1,pose.scale,held.grips.right,0,pose.facing,roomNightArmSize)
    assert.ok(Math.hypot(hand.contact.x-held.shirtStage.contact.x,hand.contact.y-held.shirtStage.contact.y)<.1)
    assert.ok(putOn(shirtDuration-age-225).shirtWear.released.every((value,index)=>value===Number(index<button)))
  }
  const near = takeOff((shirtNearSleeveStart+shirtFarSleeveStart)/2)
  const far = takeOff((shirtFarSleeveStart+shirtDetachTime)/2)
  assert.equal(near.shirtStage.side,'right')
  assert.ok(near.shirtWear.sleeves.right>0 && near.shirtWear.sleeves.left===0)
  assert.equal(far.shirtStage.side,'left')
  assert.ok(far.shirtWear.sleeves.right===1 && far.shirtWear.sleeves.left>0)
  for (let age=0;age<shirtDetachTime;age+=15) assert.equal(takeOff(age).garment??null,null)
  const detached = takeOff(shirtDetachTime+150)
  assert.equal(detached.wardrobeLayers.shirt,0)
  assert.equal(detached.garment.kind,'shirt')
  assert.equal(putOn(shirtDuration-shirtDetachTime-150).garment.kind,'shirt')
})

test('袖根牵着同侧肩缝和前襟，另一肩承托直到整件上衣离身', () => {
  const {dressingAction,roomActorPose,solveRoomArm,roomNightArmSize,roomShirtPanelPoint,
    roomShirtSleeveJoints,shirtFastenings,roomNightShoulderBind,shirtButtonsStart,shirtButtonTime,
    shirtNearSleeveStart,shirtFarSleeveStart,shirtDetachTime}=props
  const stateAt = age=>dressingAction(620+2300+age,'coat','pajamas')
  const start = stateAt(shirtNearSleeveStart), halfway = stateAt(shirtFarSleeveStart-40)
  const panel = (state,index,x,y)=>{
    const pose=roomActorPose(state,0)
    return roomShirtPanelPoint(pose,state.shirtWear,index,x,y)
  }
  const shoulder = (state,index)=>{
    const pose=roomActorPose(state,0)
    const bind=roomNightShoulderBind(pose.profile,index)
    return panel(state,index,bind.x-pose.bindPelvis.x,bind.y-pose.bindPelvis.y)
  }
  for (const [i,[x,y]] of shirtFastenings.entries()) {
    const age=shirtButtonsStart+i*shirtButtonTime
    const closed=stateAt(age+245), open=stateAt(age+420)
    assert.deepEqual(panel(closed,0,x,y),panel(closed,1,x,y))
    assert.ok(panel(open,0,x,y).x-panel(open,1,x,y).x>16)
  }
  const a=shoulder(start,1), b=shoulder(halfway,1)
  assert.ok(a.x-b.x>20 && b.y-a.y>52)
  assert.deepEqual(shoulder(start,0),shoulder(halfway,0))
  const [x,y] = shirtFastenings[3]
  assert.ok(panel(start,1,x,y).x-panel(halfway,1,x,y).x>30)
  for (let age=shirtNearSleeveStart;age<shirtDetachTime+800;age+=40) {
    const state=stateAt(age), pose=roomActorPose(state,age)
    for (const [index,name] of ['left','right'].entries()) {
      const arm=solveRoomArm(pose.shoulder(index),state[name],index===0?-1:1,pose.scale,null,0,pose.facing,roomNightArmSize)
      assert.deepEqual(roomShirtSleeveJoints(pose,state.shirtWear,index,arm).root,shoulder(state,index))
    }
    if (state.garment) {
      const collar=pose.place(roomShirtPanelPoint(pose,state.shirtWear,1,18,-166))
      assert.ok(Math.hypot(collar.x-state.right.x,collar.y-state.right.y)<.01)
    }
  }
})

test('汤面和干捞面坐在同一椅面，干捞沥掉水但碗里留面', () => {
  const product = {package:'bag',drain:true}
  const raw = props.deskMeal(0,props.deskSet,{key:'cake',age:2190,product})
  const draining=props.deskMeal(0,props.deskSet,{key:'drain',age:1390,product})
  const drained=props.deskMeal(0,props.deskSet,{key:'drain',age:2140,product})
  const soup=props.deskMeal(0,props.deskSet,{key:'eat',age:1470,product:{...product,drain:false}})
  assert.ok(raw.food.cake > 0)
  assert.ok(draining.drain && draining.food.covered && draining.food.water < 1 && draining.held[0].name==='bowl')
  const bowl = props.objectAtAnchor({...props.deskSet.bowl,angle:draining.held[0].angle},props.deskSet.bowl.grip,draining.left)
  const lid = props.roomBowlLid(bowl,props.deskSet.cover,draining.vent)
  assert.equal(drained.food.covered,true)
  assert.equal(draining.held.some(item=>item.name==='cover'),false)
  const pressing=props.objectAnchor(lid,[.70,.49])
  assert.ok(Math.hypot(pressing.x-draining.right.x,pressing.y-draining.right.y)<1e-8)
  const pose=props.roomActorPose(draining,1390)
  const contact=props.solveRoomArm(pose.shoulder(1),draining.right,1,pose.scale,draining.grips.right,0,-1).contact
  assert.ok(Math.hypot(pressing.x-contact.x,pressing.y-contact.y)<1)
  const gap=props.objectAnchor(bowl,bowl.lip), receiver=props.deskSet.catchBowl
  const opening=props.objectAnchor(receiver,receiver.opening)
  assert.ok(Math.abs(gap.x-opening.x)<8 && gap.y<opening.y-40)
  assert.ok(drained.food.cooked && drained.food.cake===1 && drained.food.water===0)
  const uncovered=props.deskMeal(0,props.deskSet,{key:'uncover',age:2100,product})
  assert.ok(!uncovered.food.covered && uncovered.food.water===0 && uncovered.food.cake===1)
  assert.ok(soup.food.cooked && soup.food.water > 0 && soup.held[0].name==='chopsticks')
  for (const state of [raw,draining,drained,soup]) {
    assert.equal(state.seat,1)
    assert.ok(state.soles.every(sole=>sole.x > props.deskSet.bin.x+props.deskSet.bin.w/2))
  }
})

test('杯沿贴嘴后抬杯底，纸张滑动时四角都在桌面内', () => {
  const {deskCup}=props.deskSet
  const state=props.deskActivity('drink_water',11450)
  const pose=props.roomActorPose(state,11450), angle=state.held[0].angle
  assert.equal(state.id,'sip')
  const hand=props.solveRoomArm(pose.shoulder(0),state.left,-1,pose.scale,state.grips.left,angle,-1)
  const tilted=props.objectAtAnchor({...deskCup,angle},deskCup.grip,hand.contact)
  const rim=props.objectAnchor(tilted,deskCup.rim)
  const upright=props.objectAtAnchor(deskCup,deskCup.rim,rim)
  assert.ok(Math.hypot(rim.x-pose.mouth.x,rim.y-pose.mouth.y)<3)
  assert.ok(props.objectAnchor(tilted,[.37,.96]).y < props.objectAnchor(upright,[.37,.96]).y)
  for (let ms=4860;ms<18000;ms+=40) {
    const state=props.deskActivity('draft',ms)
    const paper=state.placed?.paper||props.deskSet.paper
    for (const uv of [[0,0],[0,1],[1,0],[1,1]]) {
      const {x,y}=props.objectAnchor(paper,uv)
      assert.ok(y < 1015 - .53*x)
    }
  }
})

test('侧躺时手机屏幕法线朝向眼睛，抓握落在手机侧边', () => {
  const state=props.bedRestAction(3100,props.bedsideSet,true)
  const pose=props.roomActorPose(state,3100), card=state.phoneCard
  const local=props.phoneCardAnchor(card,{x:0,y:0})
  const center={x:state.left.x-local.x,y:state.left.y-local.y}
  const {normal}=card, length=Math.hypot(pose.eyes.x-center.x,pose.eyes.y-center.y,47)
  assert.ok(normal.z<0 && Math.abs(normal.x-(pose.eyes.x-center.x)/length)<1e-8)
  assert.ok(Math.abs(normal.y-(pose.eyes.y-center.y)/length)<1e-8)
  const hand=props.solveRoomArm(pose.shoulder(0),state.left,-1,pose.scale,state.grips.left)
  assert.ok(Math.hypot(hand.contact.x-state.left.x,hand.contact.y-state.left.y)<1e-8)
})

test('书桌倒水时壶嘴在杯口上方，笔尖与纸面笔迹共用锚点', () => {
  const {deskCup,kettle,pen}=props.deskSet
  const pose=props.deskActivity('drink_water',7310), held=pose.held[0]
  assert.ok(pose.pour && held.name==='kettle')
  const projected=props.objectAtAnchor({...kettle,angle:held.angle},kettle.grip,pose.left)
  const from=props.objectAnchor(projected,kettle.spout), to=props.objectAnchor(deskCup,deskCup.opening)
  assert.ok(Math.abs(from.x-to.x)<10 && from.y<to.y-30)
  const writing=props.deskActivity('draft',12100)
  const marker=props.objectAtAnchor({...pen,angle:writing.held[0].angle},pen.grip,writing.left)
  const tip=props.objectAnchor(marker,pen.tip), ink=props.writingTip(writing.placed.paper,writing.ink)
  assert.ok(Math.hypot(tip.x-ink.x,tip.y-ink.y)<1e-8)
  for (let age=7800;age<15600;age+=72) {
    const state=props.deskActivity('draft',age);
    if (state.id!=='writing') continue;
    const actor=props.roomActorPose(state,age);
    const penTip=props.writingTip(state.placed.paper,state.ink);
    assert.ok(Math.hypot(actor.eyes.x-penTip.x,actor.eyes.y-penTip.y)>140);
    const grip=props.solveRoomArm(actor.shoulder(0),state.left,-1,actor.scale,state.grips.left,.58,-1);
    assert.ok(Math.hypot(grip.contact.x-state.left.x,grip.contact.y-state.left.y)<2.5);
  }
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

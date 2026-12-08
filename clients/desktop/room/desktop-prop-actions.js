const desktopFloor = 214
const desktopActorScale = .277
const desktopBedScale = .319
const desktopBedSlope = .071
const desktopBedView = [desktopBedScale,desktopBedSlope,0,desktopBedScale,
  68-bedPillow.x*desktopBedScale, 105-bedPillow.x*desktopBedSlope-bedPillow.y*desktopBedScale]

function desktopDressedState(frame, state) {
  const outfit = frame.request.outfit
  return {...state, outfit:outfit.includes('-') ? 'underwear' : outfit,
    desktopWardrobe:outfit.includes('-') ? outfit : undefined}
}

function desktopActor(frame, {x = 123, seat = 0, spine = .025, profile = true} = {}) {
  const blink = Number(frame.age % 4600 > 4420)
  const posture = {hip:.04*seat, spine, head:-.03, knee:.08+.44*seat}
  const state = desktopDressedState(frame, {camera:'desktop', actorScale:desktopActorScale,
    point:objectPoint(x,desktopFloor), profile, seat, posture, eyesClosed:blink})
  if (seat) {
    state.point.y = desktopFloor-278*desktopActorScale+27*seat
    state.soles = [objectPoint(x+9+13*seat,desktopFloor-2),objectPoint(x+14+17*seat,desktopFloor)]
  }
  const pose = roomActorPose(state,frame.age)
  state.left = objectPoint(pose.shoulder(0).x+6,pose.shoulder(0).y+43)
  state.right = objectPoint(pose.shoulder(1).x+11,pose.shoulder(1).y+40)
  return state
}

function desktopEase(age, from, to) {
  return objectEase((age-from)/(to-from))
}

function desktopReach(frame, state, hand, point, amount = 1, grip) {
  state[hand] = objectBlend(state[hand],point,amount)
  if (grip) {
    state.grips ||= {}
    state.grips[hand] = gripHand(grip,amount)
  }
}

function desktopSteam(ctx, x, y, age, opacity = .7) {
  ctx.save()
  ctx.lineWidth = 1.1
  ctx.lineCap = 'round'
  for (let i=0; i<3; i++) {
    const rise = (age/56+i*4)%12
    const cx = x+(i-1)*4, wave = Math.sin(age/330+i)*2
    ctx.strokeStyle = `rgb(250 242 247 / ${opacity*(1-rise/14)})`
    ctx.beginPath()
    ctx.moveTo(cx,y-rise)
    ctx.quadraticCurveTo(cx+wave,y-rise-4,cx-wave,y-rise-8)
    ctx.stroke()
  }
  ctx.restore()
}

function desktopStream(ctx, from, to, age, coffee, opacity) {
  ctx.save()
  ctx.globalAlpha *= opacity
  ctx.strokeStyle = coffee ? '#a3694d' : '#b6e5f8'
  ctx.lineWidth = 1.7
  ctx.lineCap = 'round'
  ctx.beginPath()
  ctx.moveTo(from.x,from.y)
  ctx.quadraticCurveTo(from.x+(to.x-from.x)*.25,(from.y+to.y)/2,to.x,to.y)
  ctx.stroke()
  ctx.fillStyle = coffee ? '#d8af87' : '#e5f7ff'
  for (const offset of [-2.4,1.7]) {
    const dy = (age/38+offset)%4
    ctx.fillRect(to.x+offset,to.y-dy,1.2,1.2)
  }
  ctx.restore()
}

function desktopBedAction(frame) {
  const {request, ctx, prop, elapsed, closing, still, exit, exitPose, cover} = frame
  const sleeping = request.closeEyes
  const prone = ['prone_rest','short_rest','care_rest'].includes(request.action)
  const t = exit !== undefined ? objectClamp(exitPose+closing/desktopBedMovement) : desktopBedPoseAt(request,elapsed)
  const thermal = desktopThermalState(request.outfit,request.temperature)
  const motion = {roll:(thermal === 'cold' ? .18*Math.sin(frame.age/86) : .10*Math.sin(frame.age/1100))}
  let state = t <= .001 ? bedRestPosition('underwear',sleeping,motion)
    : bedExitAction(t*bedExitDuration,'underwear',sleeping,motion)
  if (prone) {
    state.profile = true
    state.facing = -1
    state.posture.hip *= -1
    state.posture.spine *= -1
    state.posture.head *= -1
  }
  if (prone && t < .43) {
    // Forearms settle on the pillow and mattress as the pelvis reaches the bed.
    const settle = objectEase(1-t/.43)
    state.left = objectBlend(state.left,objectPoint(609,458),settle)
    state.right = objectBlend(state.right,objectPoint(573,470),settle)
    if (state.bedSupport) {
      state.bedSupport.armPoles = state.bedSupport.armPoles.map((point,index) =>
        objectBlend(point,objectPoint(index ? 628 : 661,index ? 451 : 498),settle))
    }
    state.soles = state.soles.map((sole,index)=>objectPoint(sole.x,sole.y-(index ? 9 : 22)*settle))
    state.posture.head -= .14*settle
    state.posture.spine -= .13*settle
    state.eyesClosed = Number(still || frame.age%5000>4520)
  }
  state = desktopDressedState(frame,state)
  if (prone && state.bedSupport?.pillow) {
    const pose = roomActorPose(state,frame.age)
    const head = pose.place(roomHeadPoint(pose.head,objectPoint(336,82)))
    const lock = 1-objectEase(t/.25)
    const dx = (bedPillow.x-head.x)*lock, dy = (bedPillow.y-head.y)*lock
    const shift = point => objectPoint(point.x+dx,point.y+dy)
    state.point = shift(state.point)
    state.left = shift(state.left)
    state.right = shift(state.right)
    state.soles = state.soles.map(shift)
    state.bedSupport.armPoles = state.bedSupport.armPoles.map(shift)
  }
  prop('bed',126,151,229,177)
  prop('pillow',65,105,57,36,{angle:.13})
  return {state,view:desktopBedView,front:actor => {
    const across = cover*(1-objectEase(t/.46))
    if (across > .02) {
      const loose = prone ? 26 : 0
      const width = 134-loose
      // Unfold from the foot of the bed, leaving the face and pillow exposed.
      ctx.save()
      ctx.beginPath()
      ctx.rect(217-width*across,102,width*across+8,128)
      ctx.clip()
      prop('quilt',150+loose/2,166+loose*.30,143-loose,102-loose*.54,
        {angle:.065,alpha:Math.min(1,across*3),fixed:true})
      ctx.restore()
    }
    if (thermal === 'hot' && t < .04) {
      const view = desktopBedView, eye = actor.pose.eyes
      ctx.fillStyle = 'rgb(147 205 236 / .75)'
      ctx.beginPath()
      ctx.ellipse(view[0]*eye.x+view[4]+7,view[1]*eye.x+view[3]*eye.y+view[5],
        1.5,2.4,-.12,0,Math.PI*2)
      ctx.fill()
    }
  }}
}

function desktopSeating(frame) {
  return .88*desktopEase(frame.elapsed,190,650)*(1-desktopEase(frame.closing,0,desktopPropExit))
}

function desktopTable(prop) {
  prop('desk',183,173,128,85,{mirror:true})
}

function desktopDeskAction(frame) {
  const {request, ctx, prop, age, entry} = frame
  const office = request.group === 'work'
  const chair = request.group === 'chair'
  const sitting = desktopSeating(frame)*(request.action === 'rise_from_chair' ? 1-desktopEase(age,30,510) : 1)
  const pointer = office ? desktopEase(age%6300,2770,3160)*(1-desktopEase(age%6300,4150,4510)) : 0
  const state = desktopActor(frame,{x:116+7*pointer,seat:sitting,spine:office ? .06+.08*pointer : .045})
  prop('chair',104,166,56,97)
  if (chair) return {state}
  desktopTable(prop)
  if (office) {
    prop('monitor',201,112,65,56)
    prop('keyboard',146,146,38,16)
    prop('mouse',176,146,13,9,{angle:pointer*.12})
    const typing = Math.sin(age/87), response = Math.sin(age/104+1.3)
    desktopReach(frame,state,'left',objectPoint(138+typing*1.6,143+typing),sitting)
    desktopReach(frame,state,'right',objectPoint(152+24*pointer,143+response*(1-pointer)),sitting)
    state.posture.head -= .036*Math.sin(age/1150)
    return {state,front:() => {
      const blink = Math.floor(age/570)%2
      ctx.save()
      ctx.globalAlpha *= frame.reveal
      ctx.transform(1,-.14,0,1,177,101)
      ctx.fillStyle = 'rgb(176 209 242 / .57)'
      for (let line=0; line<3; line++) ctx.fillRect(0,line*4,13+(line*11+blink*7)%22,1)
      ctx.restore()
    }}
  }
  const writing = ['craft','assemble_model'].includes(request.action)
  const clean = request.action === 'clean'
  const turn = desktopEase(age%6200,3500,4080)*(1-desktopEase(age%6200,4470,4990))
  if (clean) {
    desktopReach(frame,state,'right',objectPoint(159+13*Math.sin(age/490),143),sitting,'towel')
    return {state,held:{right:{name:'washcloth',w:23,h:15,dx:3,dy:2}}}
  }
  prop('book',163,145,48,23,{angle:turn*.08})
  desktopReach(frame,state,'left',objectPoint(143,143),sitting)
  desktopReach(frame,state,'right',objectPoint(151+13*turn,142-turn*8),sitting,writing ? 'pen' : undefined)
  return writing ? {state,held:{right:{name:'pen',w:23,h:10,dx:3,dy:3,angle:-.55,alpha:entry}}} : {state}
}

function desktopDrinkAction(frame) {
  const {request, prop, ctx, age, entry, reveal} = frame
  const coffee = request.group === 'coffee'
  const water = request.group === 'water'
  const boiling = request.group === 'kettle'
  const drinking = ['drink_water','drink_coffee','drink_tea','drink_milk'].includes(request.action)
  const cycle = age%7200
  const needsPour = water || ['brew_coffee','brew_tea','drink_milk'].includes(request.action)
  const press = needsPour || request.action === 'grind_coffee'
    ? desktopEase(cycle,350,640)*(1-desktopEase(cycle,1000,1400)) : 0
  const lift = drinking ? desktopEase(cycle,2990,3690)*(1-desktopEase(cycle,4830,5500)) : 0
  const pickup = drinking && cycle >= 2990 && cycle < 5500
  const state = desktopActor(frame,{x:128+(coffee ? 10 : 7)*press,spine:.065+.09*press})
  desktopTable(prop)
  const machine = water ? 'dispenser' : coffee ? 'coffeeMachine' : 'kettle'
  const spout = water ? objectPoint(175,116) : coffee ? objectPoint(175,113) : objectPoint(181,119)
  const button = water ? objectPoint(176,111) : coffee ? objectPoint(188,94) : objectPoint(173,119)
  const placed = objectPoint(spout.x,137)
  const cup = water ? 'desk-glass' : 'cup'
  if (water) prop(machine,185,103,48,82)
  else if (coffee) prop(machine,187,108,58,71)
  else prop(machine,197,122,38,43,{angle:request.action === 'brew_tea' ? -.24*press : 0})
  if (boiling) {
    desktopReach(frame,state,'right',objectPoint(179,136),entry*.75)
    return {state,front:() => desktopSteam(ctx,200,107,age,reveal*.58)}
  }
  const pose = roomActorPose(state,age)
  const rimAtMouth = objectPoint(pose.mouth.x+8,pose.mouth.y+7)
  const gripAt = objectBlend(objectPoint(placed.x-8,placed.y+2),rimAtMouth,lift)
  desktopReach(frame,state,'right',objectBlend(gripAt,button,press),
    entry*(pickup ? 1 : .48+.52*press),press>.55 ? 'tap' : 'deskCup')
  if (!pickup) prop(cup,placed.x,placed.y,water ? 16 : 21,19)
  const stream = needsPour ? desktopEase(cycle,925,1130)*(1-desktopEase(cycle,2200,2510)) : 0
  const w = water ? 16 : 21
  return {state,held:pickup ? {right:{name:cup,w,h:19,dx:5-5*lift,dy:-2,angle:-.21*lift}} : {},
    front:() => {
      if (stream > .01) desktopStream(ctx,spout,objectPoint(placed.x,placed.y-7),age,coffee,reveal*stream)
      if (!water && !pickup) desktopSteam(ctx,placed.x,placed.y-10,age,.46*reveal)
    }}
}

function desktopBowlName(request, stage) {
  if (request.action === 'eat_meal') return 'riceBowl'
  if (request.action === 'order_food') return 'noodleCup'
  const {key, product} = stage || {}
  if (key === 'discard') return 'emptyCup'
  if (key === 'eat' || (!stage && request.action === 'eat_noodles')) {
    return product?.drain ? 'dryNoodles' : 'soupNoodles'
  }
  if (product?.package === 'cup' || product?.package === 'bowl') {
    return ['bowl','cover','vent'].includes(key) ? 'noodleCup' : 'openCup'
  }
  if (key === 'uncover' || key === 'season' && product?.drain) {
    return product?.drain ? 'dryNoodles' : 'soupNoodles'
  }
  return 'bowl'
}

function desktopMealAction(frame) {
  const {request, age, prop, ctx, world, reveal} = frame
  const noodle = ['prepare_noodles','eat_noodles'].includes(request.action)
  const phase = noodle ? noodlePhase({sleep_phase:'awake',activity:request.activity},world) : null
  const key = phase?.key
  const eating = request.action === 'eat_meal' || request.action === 'eat_noodles' && key !== 'discard'
  const actionAge = phase ? objectClamp((world-phase.since)/1500)*1500 : age
  const action = phase ? desktopEase(actionAge,100,1150) : 1
  const seat = eating ? desktopSeating(frame) : 0
  const state = desktopActor(frame,{x:eating ? 116 : 125,seat,spine:eating ? .10 : .075})
  const bowl = objectPoint(160,140)
  const bowlName = desktopBowlName(request,phase)
  const held = {}
  let lift = 0
  const tray = phase?.product.package === 'tray'
  if (eating) prop('chair',105,166,56,97)
  desktopTable(prop)
  if (key !== 'discard' && key !== 'drain') prop(bowlName,bowl.x,bowl.y,tray ? 42 : 38,tray ? 19 : 27)
  const front = (actor) => {
    const grip = actor.arms.find(arm => arm.name === 'right')?.joint.contact
    const item = held.right
    const offset = item && rotateArmPoint(-item.w*.4, key === 'water' ? -item.h*.18 : item.h*.34, item.angle)
    const tip = grip && item && objectPoint(grip.x+item.dx+offset.x,grip.y+item.dy+offset.y)
    if (eating || ['water','uncover'].includes(key)) desktopSteam(ctx,bowl.x,bowl.y-11,age,.5*reveal)
    if (key === 'water' && tip) desktopStream(ctx,tip,objectPoint(bowl.x,bowl.y-8),age,false,action*reveal)
    if (key === 'drain' && tip) desktopStream(ctx,tip,objectPoint(183,151),age,false,action*reveal)
    if (eating && noodle && tip && lift>.17 && lift<.92) {
      ctx.save()
      ctx.globalAlpha *= reveal
      ctx.strokeStyle = '#d9ac63'
      ctx.lineWidth = .85
      for (const x of [-.6,.6]) {
        ctx.beginPath()
        ctx.moveTo(tip.x+x,tip.y)
        ctx.quadraticCurveTo(tip.x+x+2,tip.y+3,tip.x+x,tip.y+6)
        ctx.stroke()
      }
      ctx.restore()
    }
  }
  if (eating) {
    const rhythm = age%5200
    lift = desktopEase(rhythm,800,1660)*(1-desktopEase(rhythm,2740,3570))
    const pose = roomActorPose(state,age)
    const to = objectBlend(objectPoint(151,131),objectPoint(pose.mouth.x+13,pose.mouth.y+4),lift)
    desktopReach(frame,state,'right',to,seat,'chopsticks')
    desktopReach(frame,state,'left',objectPoint(146,145),seat)
    held.right = {name:'chopsticks',w:29,h:24,dx:5-14*lift,dy:1+5*lift,angle:1.14-1.32*lift}
  } else if (key === 'discard') {
    prop('bin',205,189,36,51)
    const drop = desktopEase(actionAge,550,1280)
    const x = 156+48*drop, y = 112+44*drop
    const waste = phase?.product.package === 'bag' ? 'wrapper' : 'emptyCup'
    if (drop < .97) prop(waste,x,y,26,25,{angle:.8*drop,alpha:1-.30*drop})
    desktopReach(frame,state,'right',objectPoint(x-10,y),1-drop*.6)
  } else {
    const supplies = {
      bowl:['wrapper',190,137,27,31], tear:['wrapper',171,121,29,25],
      cake:['cake',bowl.x,117+16*action,21,16], season:['seasoning',bowl.x-5,113+6*action,25,19],
      water:['kettle',143,111,29,35], cover:['lid',bowl.x,119+13*action,36,20],
      vent:['lid',bowl.x+2,131,36,20], uncover:['lid',bowl.x+8*action,131-14*action,36,20],
    }
    const item = supplies[key]
    if (key === 'drain') {
      prop('bowl',185,151,30,16)
      desktopReach(frame,state,'right',objectPoint(156,124),.92,'bowlRim')
      held.right = {name:bowlName,w:34,h:25,dx:3,dy:4,angle:.47}
    } else if (item) {
      const [name,x,y,w,h] = item
      const moves = ['tear','cake','season','water','uncover'].includes(key)
      desktopReach(frame,state,'right',objectPoint(x-6,y),action*.93,moves ? name : undefined)
      if (moves) held.right = {name,w,h,dx:7,dy:2,angle:key === 'water' ? -.48*action : 0}
      else prop(name,x,y,w,h)
    }
  }
  return {state,held,front}
}

function desktopSmallAction(frame) {
  const {request, prop, ctx, age, entry} = frame
  const state = desktopActor(frame,{x:127,spine:.07,profile:request.group !== 'phone'})
  const move = Math.sin(age/245)
  if (request.group === 'phone') {
    desktopReach(frame,state,'right',objectPoint(140,123+move*.7),entry,'phone')
    desktopReach(frame,state,'left',objectPoint(135+2*move,125),entry)
    state.posture.head = .08
    return {state,held:{right:{name:'phone',w:24,h:24,dx:3,dy:-4,angle:-.31}}}
  }
  desktopTable(prop)
  if (request.group === 'cook') {
    prop('stove',183,122,58,48)
    desktopReach(frame,state,'right',objectPoint(156+4*move,116+2*move),entry,'chopsticks')
    return {state,held:{right:{name:'chopsticks',w:29,h:24,dx:10,dy:6,angle:1.53}},
      front:() => desktopSteam(ctx,179,111,age,.68*frame.reveal)}
  }
  prop('bath-basin',181,139,61,28)
  prop('bath-tap',195,122,19,25)
  prop('rinse-cup',165,131,12,15)
  const pose = roomActorPose(state,age)
  desktopReach(frame,state,'right',objectPoint(pose.mouth.x+9+2*move,pose.mouth.y+4),entry,'toothbrush')
  return {state,held:{right:{name:'toothbrush',w:24,h:12,dx:-4,dy:0,angle:-.15}}}
}

function desktopPropAction(frame) {
  switch (frame.request.group) {
    case 'bed': return desktopBedAction(frame)
    case 'work':
    case 'desk':
    case 'chair': return desktopDeskAction(frame)
    case 'water':
    case 'coffee':
    case 'tea':
    case 'kettle': return desktopDrinkAction(frame)
    case 'meal': return desktopMealAction(frame)
    default: return desktopSmallAction(frame)
  }
}

/* Render the staged actor and the same room objects under one camera transform. */
function startRoomSet(canvas, {actorOnly = false} = {}) {
  const { width, height } = objectSceneSize
  const ctx = canvas.getContext('2d')
  const root = document.documentElement
  const images = new Map()
  const overrides = new Map()
  let layout
  let request
  let lastPaint = -Infinity
  let clockKey
  let began
  let startingAge = 0
  let actorPoint
  let drag
  let draft
  let arranging = false

  const settings = document.getElementById('room-arrange')
  const reset = document.getElementById('room-arrange-reset')
  const view = document.querySelector('.view')
  const asset = name => 'assets/objects/' + name + '.webp'

  function picture(name) {
    if (!images.has(name)) {
      const image = new Image()
      image.src = asset(name)
      const decoded = image.decode().then(() => queue(true)).catch(() => {})
      images.set(name, { image, decoded })
    }
    return images.get(name)
  }

  function available(name) {
    const image = picture(name).image
    return image.complete && image.naturalWidth ? image : null
  }

  function ready(camera) {
    const names = Object.values(roomObjectSets[camera] || {}).map(item => item.art)
    if (camera === 'bed' || camera === 'full') names.push(camera === 'bed' ? 'bed-quilt' : 'wide-quilt',
      'rig-sleepwear','rig-nightwear-body','rig-bare-hands')
    if (camera === 'full') names.push('wardrobe-coat')
    names.push('rig-actor-parts', 'rig-hand-grips')
    if (camera === 'washroom') names.push('bath-mirror', 'bath-fixtures', 'faucet-lever', 'door-leaf','door-plate','door-lever',
      ...bathroomReflectionFixtures.map(fixture => fixture.art))
    return Promise.all(names.map(name => picture(name).decoded))
  }

  function sprite(name, x, y, w, h, angle = 0, flip = false) {
    const image = available(name)
    if (!image) return
    ctx.save()
    ctx.translate(x, y)
    if (angle) ctx.rotate(angle)
    if (flip) ctx.scale(-1,1)
    ctx.drawImage(image, -w / 2, -h / 2, w, h)
    ctx.restore()
  }

  function shadow(x, y, rx, ry, alpha = 0.19) {
    ctx.save()
    ctx.translate(x, y)
    ctx.scale(1, ry / rx)
    const tone = ctx.createRadialGradient(0, 0, 0, 0, 0, rx)
    tone.addColorStop(0, 'rgb(40 24 34 / ' + alpha + ')')
    tone.addColorStop(1, 'rgb(40 24 34 / 0)')
    ctx.fillStyle = tone
    ctx.fillRect(-rx, -rx, rx * 2, rx * 2)
    ctx.restore()
  }

  function rectPolygon(points) {
    ctx.beginPath()
    for (const [x,y] of points) ctx.lineTo(x,y)
    ctx.closePath()
    ctx.clip()
  }

  function propPose(item, hand, angle, scale) {
    const pose = { ...item, w: item.w * scale, h: item.h * scale, angle }
    return objectAtAnchor(pose, item.grip || [.5, .5], hand)
  }

  function paintPhoneInHand(card,contact) {
    const offset=phoneCardAnchor(card,objectPoint(0,0))
    const center=objectPoint(contact.x-offset.x,contact.y-offset.y)
    ctx.save()
    ctx.transform(card.u.x,card.u.y,card.v.x,card.v.y,center.x,center.y)
    ctx.fillStyle='#1a171e'
    ctx.strokeStyle='#797082'
    ctx.lineWidth=1.4
    ctx.beginPath()
    ctx.roundRect(-card.w/2,-card.h/2,card.w,card.h,3.4)
    ctx.fill()
    ctx.stroke()
    ctx.fillStyle='#383242'
    ctx.beginPath()
    ctx.roundRect(-card.w/2+2,-card.h/2+2,card.w-4,card.h-4,2.6)
    ctx.fill()
    ctx.fillStyle='#18161d'
    ctx.beginPath()
    ctx.roundRect(-card.w/2+4,-card.h/2+5,8,10,2)
    ctx.fill()
    ctx.fillStyle='#81778e'
    ctx.beginPath()
    ctx.arc(-card.w/2+8,-card.h/2+8,1.9,0,Math.PI*2)
    ctx.fill()
    ctx.restore()
  }

  function paintDeskChair(item,load) {
    const image=available(item.art)
    if (!image) return
    const [u,v]=deskSeat.anchor
    const columns=[0,.18,.34,u,.66,.84,1]
    const rows=[0,.42,.49,v,.622,.73,.81,.91,1]
    const vertices=rows.map(y=>columns.map(x=>deskChairPoint(item,x,y,load)))
    const { naturalWidth:w,naturalHeight:h }=image
    paintRoomGrid(ctx,image,[0,0,0,0,w,h],vertices,rows.map(y=>y*h),columns.map(x=>x*w),.5)
  }

  function paintDeskChairMast(chair, load, shift) {
    const x = chair.x + shift, y = chair.y
    const dx = x - deskSet.chair.x, dy = y - deskSet.chair.y + load
    // The near armrest meets this foreground section of the same center post.
    // Only the post is in front of the hanging fabric, not the seat behind it.
    const silhouette = [[1015,746],[1046,746],[1046,762],[1043,778],[1041,797],
      [1017,797],[1015,784],[1012,772],[1012,759]]
    ctx.save()
    rectPolygon(silhouette.map(([a,b])=>[a+dx,b+dy]))
    sprite(chair.art,x,y+load,chair.w,chair.h)
    ctx.restore()
  }

  function paintBowlFood(pose, { cake, water, cooked, sauce, covered }, at) {
    if (covered || Math.max(cake,water) <= 0) return
    const { x,y,w,h,angle }=pose
    ctx.save()
    ctx.translate(x,y)
    ctx.rotate(angle||0)
    ctx.beginPath()
    ctx.ellipse(0,-.16*h,.428*w,.255*h,0,0,Math.PI*2)
    ctx.clip()
    if (water > .015) {
      ctx.fillStyle='rgba(165,101,45,.73)'
      ctx.beginPath()
      ctx.ellipse(0,h*(.045-.16*water),w*.426,h*(.12+.105*water),0,0,Math.PI*2)
      ctx.fill()
    }
    if (!cooked && cake > 0) sprite('noodle-cake',0,-h*.13,w*.60,h*.46,-.11)
    if (cooked) {
      ctx.lineCap='round'
      ctx.lineWidth=Math.max(1.1,w*.019)
      ctx.strokeStyle=sauce > .25 ? '#dfac56' : '#f4d28c'
      for (let row=0;row<Math.ceil(12*cake);row++) {
        ctx.beginPath()
        const y=-h*.31+row*h*.027
        for(let col=0;col<=22;col++) {
          const x=(col/22-.5)*w*(.68-.014*(row%4))
          ctx.lineTo(x,y+Math.sin(col*.99+row*2.1+at/1700)*h*.026)
        }
        ctx.stroke()
      }
      if (sauce > .25) {
        ctx.fillStyle='#718248'
        for (const [u,v] of [[-.18,-.19],[.10,-.12],[.24,-.21],[-.05,-.27]]) ctx.fillRect(w*u,h*v,3,2)
      }
    }
    ctx.restore()
  }

  function paintOpenPackage(item,pose,open) {
    const { x,y,w,h,angle }=pose
    ctx.save()
    ctx.translate(x,y)
    ctx.rotate(angle||0)
    rectPolygon([[-.52*w,.60*h],[-.52*w,(-.51+.21*open)*h],[-.16*w,(-.50+.25*open)*h],
      [.15*w,(-.51+.07*open)*h],[.53*w,(-.54+.05*open)*h],[.53*w,.60*h]])
    sprite(item.art,0,0,w,h)
    ctx.restore()
    if (open < .12) return
    ctx.save()
    ctx.translate(x,y)
    ctx.rotate((angle||0)-.25)
    ctx.fillStyle=item.art==='tea'?'#6f3e35':'#443443'
    ctx.beginPath()
    ctx.ellipse(0,-h*.25,w*.35,h*.098*open,0,0,Math.PI*2)
    ctx.fill()
    ctx.strokeStyle='#d8aab5'
    ctx.lineWidth=1.2
    ctx.beginPath()
    ctx.ellipse(0,-h*.25,w*.35,h*.098*open,0,0,Math.PI)
    ctx.stroke()
    ctx.restore()
  }

  function prop(name, item, pose = item, state = {}, at = 0) {
    if (name === 'towel') {
      if (pose === item) {
        ctx.save()
        if (state.wet) ctx.filter = 'brightness(' + (1 - state.wet * .17) + ')'
        sprite(item.art, pose.x, pose.y, pose.w, pose.h)
        ctx.restore()
      } else {
        const image = available(item.art)
        if (image) paintRoomWashcloth(ctx, image, pose, at, state.clothMotion || 0, state.wet || 0)
      }
      return
    }
    const open = name === 'noodles' ? Number(state.packageOpen || 0) : name === 'tea' ? state.sachetOpen || 0 : 0
    if (open) paintOpenPackage(item,pose,open)
    else sprite(item.art, pose.x, pose.y, pose.w, pose.h, pose.angle, item.flip)
    if (name==='bowl' && state.food) {
      if (state.food.covered) {
        const lid=roomBowlLid(pose,state.lid,state.vent)
        sprite(lid.art,lid.x,lid.y,lid.w,lid.h,lid.angle)
        if (state.vent) {
          const gap=objectAnchor(pose,item.lip)
          ctx.save()
          ctx.translate(gap.x,gap.y)
          ctx.rotate(pose.angle||0)
          ctx.fillStyle='rgb(62 40 47 / .85)'
          ctx.beginPath()
          ctx.ellipse(4,0,pose.w*.089,2.1*state.vent,0,0,2*Math.PI)
          ctx.fill()
          ctx.restore()
        }
      } else paintBowlFood(pose,state.food,at)
    }
    if (name==='catchBowl' && state.wasteWater) paintBowlFood(pose,{water:state.wasteWater,cake:0},at)
    if (name === 'paper' && state.ink) {
      ctx.save()
      ctx.translate(pose.x, pose.y)
      ctx.rotate(pose.angle || 0)
      ctx.strokeStyle = '#6d505f'
      ctx.lineWidth = 1.6
      for (let line = 0; line < 3; line++) {
        const fraction = objectEase((state.ink * 3 - line) / .84)
        const {start,width,top,spacing}=deskWritingLine
        const x=(start-.5)*pose.w, y=(top-.5+line*spacing)*pose.h
        ctx.beginPath()
        ctx.moveTo(x, y)
        ctx.lineTo(x + width * pose.w * fraction, y)
        ctx.stroke()
      }
      ctx.restore()
    }
    if (name === 'noodles' && state.recipe) {
      const [base,ink,title]=noodlePackageStyle(state.recipe)
      ctx.save()
      ctx.translate(pose.x,pose.y)
      ctx.rotate((pose.angle||0)-.24)
      ctx.fillStyle=base
      ctx.fillRect(-pose.w*.32,-pose.h*.16,pose.w*.64,pose.h*.37)
      ctx.font='bold '+Math.max(7,pose.w*.13)+'px sans-serif'
      ctx.fillStyle=ink
      ctx.textAlign='center'
      ctx.textBaseline='middle'
      ctx.fillText(title,0,0,pose.w*.61)
      ctx.restore()
    }
    if ((name === 'deskCup' || name === 'rinseCup') && state.filled > .12 && Math.abs(pose.angle || 0) < .3) {
      const opening = objectAnchor(pose, item.opening || [.45, .113])
      ctx.fillStyle = 'rgb(138 183 189 / 0.64)'
      ctx.beginPath()
      ctx.ellipse(opening.x, opening.y, pose.w * .31, pose.h * .069, pose.angle || 0, 0, Math.PI * 2)
      ctx.fill()
    }
  }

  function waterLine(from, to, time, alpha = 0.95, scatter = true) {
    ctx.save()
    ctx.strokeStyle = 'rgb(229 249 245 / ' + alpha * 0.56 + ')'
    ctx.lineWidth = 5.1
    ctx.lineCap = 'round'
    ctx.beginPath()
    ctx.moveTo(from.x, from.y)
    ctx.quadraticCurveTo(from.x + (to.x - from.x) * 0.12, (from.y + to.y) / 2, to.x, to.y)
    ctx.stroke()
    for (let index = 0; scatter && index < 12; index++) {
      const p = (time / 400 + index / 12) % 1
      const f = p * p
      const x = from.x + (to.x - from.x) * f + Math.sin(time / 65 + index * 4) * 2.2
      const y = from.y + (to.y - from.y) * f
      ctx.fillStyle = 'rgb(224 249 249 / ' + (0.48 + index % 4 * 0.10) + ')'
      ctx.beginPath()
      ctx.ellipse(x, y, 1.1 + index % 3 * 0.28, 1.3 + f * 2.6, 0, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.restore()
  }

  function paintBathroomLever(state) {
    const tap = bathroomTap(state?.valve ?? Number(Boolean(state?.water)))
    sprite('faucet-lever', tap.center.x, tap.center.y, ...bathroomMounts.leverSize, tap.angle)
  }

  function paintBathroomWater({ state, pose, arms, objects }, at, reflected = false) {
    const project = reflected ? bathroomMirrorPoint : point => point
    if (state.water) {
      let destination = bathroomMounts.sink
      let depth = bathroomDepth.basin
      if (state.catchWater) {
        const cup = arms.find(arm => arm.propArgs?.[0] === 'rinseCup')
        if (cup) {
          destination = objectAnchor(cup.propArgs[2], objects.rinseCup.opening)
          depth = bathroomHandDepth(cup.joint.contact, 'rinseCup', objects, state.valve)
        } else destination = objectPoint(bathroomMounts.spout.x, state.left.y + 15)
      }
      waterLine(project(bathroomMounts.spout, bathroomDepth.tap), project(destination, depth), at)
    }
    if (state.spit) {
      waterLine(project(pose.mouth, bathroomDepth.actor), project(bathroomMounts.sink, bathroomDepth.basin),
        at, state.spit * .85, false)
    }
  }

  function bathroomMirrorArms({ state, arms, objects }, view) {
    const inActorView = (point, camera) => objectPoint(
      (point.x * camera.scale + camera.x - view.x) / view.scale,
      (point.y * camera.scale + camera.y - view.y) / view.scale,
    )
    return arms.map(arm => {
      const grip = state.grips?.[arm.name]
      if (!grip) return arm
      const { joint, propArgs } = arm
      const depth = bathroomHandDepth(joint.contact, grip.name, objects, state.valve)
      const hand = bathroomReflection(depth)
      const elbow = bathroomReflection(bathroomDepth.actor + .46 * (depth - bathroomDepth.actor))
      const scale = hand.scale / view.scale
      const reflectedJoint = { ...joint, elbow: inActorView(joint.elbow, elbow),
        wrist: inActorView(joint.wrist, hand), contact: inActorView(joint.contact, hand),
        handScale: joint.handScale * scale }
      if (!propArgs) return { ...arm, joint: reflectedJoint }
      const [name, item, position] = propArgs
      const reflectedProp = { ...position, ...inActorView(position, hand), w: position.w * scale, h: position.h * scale }
      return { ...arm, joint: reflectedJoint, propArgs: [name, item, reflectedProp] }
    })
  }

  function paintBathroomMirror(actor, state, objects, held, inReach, at) {
    const frame = bathroomMounts.mirrorFrame
    sprite('bath-mirror', frame.x, frame.y, frame.w, frame.h)
    const [x, y, w, h] = bathroomMounts.mirror
    ctx.save()
    rectPolygon([[x,y],[x+w,y],[x+w,y+h],[x,y+h]])
    if (actor) {
      const view = bathroomReflection()
      ctx.save()
      ctx.transform(view.scale, 0, 0, view.scale, view.x, view.y)
      paintActor({ ...actor, arms: bathroomMirrorArms(actor, view) }, true)
      ctx.restore()
    }
    for (const fixture of bathroomReflectionFixtures) {
      const { art, w: width, h: height, depth } = fixture
      const origin = bathroomMirrorPoint(fixture, depth)
      const { scale } = bathroomReflection(depth)
      if (origin.y - height * scale / 2 < y + h) sprite(art, origin.x, origin.y, width * scale, height * scale)
    }
    const tap = bathroomReflection(bathroomDepth.tap)
    ctx.save()
    ctx.transform(tap.scale, 0, 0, tap.scale, tap.x, tap.y)
    paintBathroomLever(state)
    ctx.restore()
    for (const [name, item] of Object.entries(objects)) {
      if (item.depth === undefined || held.has(name) || inReach.includes(name)) continue
      const view = bathroomReflection(item.depth)
      ctx.save()
      ctx.transform(view.scale, 0, 0, view.scale, view.x, view.y)
      prop(name, item, item, state || {}, at)
      ctx.restore()
    }
    if (actor) paintBathroomWater(actor, at, true)
    ctx.restore()
    ctx.fillStyle = 'rgb(218 213 233 / .09)'
    ctx.fillRect(x, y, w, h)
  }

  function paintHand(joint, front, bare = false, profile = false) {
    const atlas = (bare && available('rig-bare-hands')) || available('rig-hand-grips')
    if (!atlas) return
    const { width: w, height: h, wristX, wristY } = roomHandAtlas
    const { wrist, handMatrix, handScale, pinch, row, column, handAnchor } = joint
    ctx.save()
    ctx.translate(wrist.x, wrist.y)
    ctx.transform(...handMatrix, 0, 0)
    const fitted = bare ? available('rig-nightwear-body') : null
    if (fitted) {
      const scale=handScale/roomGloveScale
      ctx.scale(scale,scale)
      if (front) {
        const [x,y]=handAnchor.map(value=>value*roomGloveScale)
        ctx.beginPath()
        ctx.ellipse(x,y+1,6,8,-.18,0,2*Math.PI)
        ctx.clip()
      }
      paintFittedPart(ctx,fitted,(profile?'side':'front')+(row===2?'Hand':'Grip'))
      ctx.restore()
      return
    }
    ctx.scale(handScale, handScale)
    if (front) {
      const [x, y] = handAnchor
      ctx.beginPath()
      ctx.ellipse(x - 5, y + 6, pinch ? 12 : 16, pinch ? 19 : 23, -.17, 0, Math.PI * 2)
      ctx.clip()
    }
    ctx.drawImage(atlas, column * w, row * h, w, h, -wristX, -wristY, w, h)
    ctx.restore()
  }

  function stageActor(state, objects, at, inReach, camera = layout.camera) {
    const posed = state.walk ? roomWalkingState(state,camera) : {...state,camera}
    const pose = roomActorPose(posed,at)
    const armSize = pose.nightwear ? roomNightArmSize : roomArmSize
    const arms = []
    for (const [i, name] of ['left', 'right'].entries()) {
      const held = state.held?.find(item => item.hand === name)
      const shoulder = pose.shoulder(i)
      if (!held && (state.walk || state.relaxedArms)) {
        const swing = roomWalkArmSwing(pose,state.walk,i)
        const splay = pose.nightwear && !pose.profile ? (i===0?-.14:.22) : 0
        arms.push({ name,joint:roomSwingArm(shoulder,pose.scale,pose.facing,swing,armSize,splay),holdsTowel:false })
        continue
      }
      const target = state.walk ? roomWalkingCarry(pose,state,i) : state[name]
      if (!target) continue
      const item = held ? objects[held.name] : null
      const grip = state.grips?.[name]
      const turn = held ? held.angle - (item?.angle || 0) : grip?.name==='door' ? -.32*state.door.latch : 0
      const joint = solveRoomArm(shoulder, target, i ? 1 : -1,
        pose.scale, grip, turn, pose.profile ? pose.facing : 0,armSize,state.bedSupport?.armPoles[i])
      let propArgs
      if (item) propArgs = [held.name, item, propPose(item, joint.contact, held.angle, held.scale)]
      else if (grip && inReach.includes(grip.name)) {
        const fixture = objects[grip.name]
        propArgs = [grip.name, fixture, state.placed?.[grip.name] || fixture]
      }
      arms.push({ name, joint, propArgs, holdsTowel: Boolean(item && held.name === 'towel') })
    }
    if (pose.shirtWear?.visible) {
      pose.shirtArms = Object.fromEntries(arms.map(({name,joint})=>[name,joint]))
      if (pose.shirtWear.gather && pose.shirtArms.right) {
        pose.shirtWear = {...pose.shirtWear,anchor:pose.shirtArms.right.contact}
      }
    }
    return { state:posed, pose, arms, objects }
  }

  function paintActor(actor, reflected = false, shadows = true, drawHeld) {
    const { state, pose, arms, objects } = actor
    const body = available('rig-actor-parts')
    if (!body) return
    const bare = pose.nightwear
    const sleepwear = bare ? available('rig-sleepwear') : null
    const fitted = bare ? available('rig-nightwear-body') : null
    const connectedShirt = fitted && sleepwear && pose.shirtArms
    const sleeves = connectedShirt ? {...pose.wardrobeLayers,shirt:0} : pose.wardrobeLayers
    const { point, scale, at } = pose
    if (shadows && !reflected && state.bedSupport) {
      const {pillow,palm,feet} = state.bedSupport
      if (pillow) shadow(pillow.x+8,pillow.y+20,56*scale,25*scale,.28)
      if (palm) shadow(palm.x,palm.y+3,18*scale,8*scale,.27)
      for (const [i,foot] of state.soles.entries()) {
        if (feet?.[i]) shadow(foot.x,foot.y,27*scale,8*scale,.31)
      }
    } else if (shadows && !reflected) {
      if (state.walk) {
        for (const {ground,lift} of state.walk.feet) shadow(ground.x,ground.y,27*scale,8*scale,.31-lift*.004)
      } else if (!state.soles) shadow(point.x,point.y,83*scale,17*scale,.31)
      else if (state.soles.every(foot=>foot.y>=(state.camera==='bed'?bedFloor[0].y:0))) {
        for (const foot of state.soles) shadow(foot.x,foot.y,27*scale,8*scale,.31)
      }
    }
    const tailBehindChair = state.camera==='desk' && objects.chair
    const tailOnBack = pose.rear && !reflected
    if (!tailBehindChair && !tailOnBack) paintRoomRig(ctx,body,pose,'tail',reflected)
    paintRoomRig(ctx, body, pose, 'back', reflected,sleepwear,fitted)
    ctx.save()
    if (state.camera === 'desk' && pose.seat > .34) {
      rectPolygon([[696,941],[696,712],[1051,491],[1672,491],[1672,941]])
    }
    paintRoomRig(ctx, body, pose, 'lower', reflected,sleepwear,fitted)
    ctx.restore()

    const sleeveSide = name=>pose.profile || pose.facing > 0 ? name : name==='left'?'right':'left'
    const paintArm = ({ name, joint, propArgs, holdsTowel }, section = 'all') => {
      const side = sleeveSide(name)
      const held = state.held?.some(item=>item.hand===name)
      const frontProp = held && (state.camera==='desk' || state.camera==='bed')
      if (propArgs && !holdsTowel && !frontProp) prop(...propArgs, state, at)
      ctx.save()
      if (pose.desktopWardrobe?.id === 'coat-punk') ctx.filter = 'brightness(.23) saturate(.2)'
      paintHand(joint,false,bare,pose.profile)
      ctx.restore()
      paintRoomSleeve(ctx,body,joint,scale,side,pose.outfit,fitted,sleeves,pose.profile,section)
      paintDesktopArm(ctx,pose,joint)
      if (drawHeld?.(ctx,name,joint)) paintHand(joint,true,bare,pose.profile)
      const grip = state.grips?.[name]
      if (grip?.name==='door' && grip.curl>.12 && state.door) {
        const {x,y}=joint.contact
        ctx.save()
        ctx.beginPath()
        ctx.ellipse(x,y,13*scale,10*scale,0,0,2*Math.PI)
        ctx.clip()
        paintBathroomDoorLever(state.door.open,state.door.latch)
        ctx.restore()
        paintHand(joint,true)
      }
      if (!propArgs || holdsTowel) return
      if (frontProp && propArgs[0]==='phone' && state.phoneCard) paintPhoneInHand(state.phoneCard,joint.contact)
      else if (frontProp) prop(...propArgs,state,at)
      else if (propArgs[0] !== 'towel') {
        const { x, y } = joint.contact
        ctx.save()
        ctx.beginPath()
        ctx.arc(x, y, Math.min(6.5, propArgs[2].w * .22), 0, 2 * Math.PI)
        ctx.clip()
        prop(...propArgs, state, at)
        ctx.restore()
      }
      paintHand(joint,true,bare,pose.profile)
    }
    const paintArmLayer = (layer, section) => {
      for (const arm of layer) paintArm(arm,section)
      const holding = layer.find(arm => arm.holdsTowel)
      if (holding) {
        // The cloth hangs in front of the cuffs, with the pinching fingers over its hem.
        prop(...holding.propArgs, state, at)
        paintHand(holding.joint, true)
      }
    }

    const behind = ({ name }) => pose.rear ? !reflected
      : pose.profile && name !== pose.nearArm || Boolean(state.bedSupport && name==='right')
    const near = arms.filter(arm=>!behind(arm))
    paintArmLayer(arms.filter(behind))
    if (connectedShirt) paintRoomRig(ctx,body,pose,'shirt-far',reflected,sleepwear,fitted)
    if (fitted && sleepwear) {
      paintRoomRig(ctx,body,pose,'night-base',reflected,sleepwear,fitted)
      if (connectedShirt) paintArmLayer(near)
      else for (const {name,joint} of near) {
        paintRoomSleeve(ctx,body,joint,scale,sleeveSide(name),pose.outfit,fitted,
          pose.wardrobeLayers,pose.profile,'root')
      }
    }
    paintRoomRig(ctx, body, pose, 'torso', reflected,sleepwear,fitted)
    if (tailOnBack) paintRoomRig(ctx,body,pose,'tail')
    if (tailOnBack && sleepwear) paintRoomRig(ctx,body,pose,'wing-roots')
    paintRoomRig(ctx, body, pose, 'front', reflected,sleepwear,fitted)
    if (connectedShirt) {
      for (const arm of arms) {
        if (!behind(arm)) paintHand(arm.joint,false,bare,pose.profile)
        else if (state.grips?.[arm.name]?.curl>.35) paintHand(arm.joint,true,bare,pose.profile)
      }
    } else paintArmLayer(near,fitted && sleepwear?'distal':'all')
    if (state.garment && state.garment.kind!=='shirt') {
      const {kind,point,angle,grip} = state.garment
      const hand = arms.find(arm=>arm.name===grip)
      const fabric = {coat:[141,252],pajamas:[130,263],stocking:[43,94],boot:[63,62]}
      paintWardrobeGarment(kind,hand?.joint.contact || point,...fabric[kind],angle,true)
      if (hand) paintHand(hand.joint,true,bare,pose.profile)
    }
    if (state.camera === 'desk' && pose.seat >= .25 && objects.chairArm) {
      const arm = objects.chairArm
      const column = state.chairLoad?.column || 0
      if (objects.chair) paintDeskChairMast(objects.chair,column,state.chairShift||0)
      sprite(arm.art,arm.x+(state.chairShift||0),arm.y+column,arm.w,arm.h)
      const support = arms.find(arm => state.grips?.[arm.name]?.name === 'chair')
      if (support) {
        const pad = objectAnchor(arm,[.185,.057])
        ctx.save()
        ctx.beginPath()
        ctx.rect(0,0,width,pad.y+column+2)
        ctx.clip()
        paintHand(support.joint,false)
        ctx.restore()
      }
    }
    if (state.meal==='drain' && state.held.some(item=>item.name==='bowl')) {
      const pressing=arms.find(arm=>arm.name==='right')
      if (pressing) paintHand(pressing.joint,true)
    }
  }

  async function readyActor(wardrobe = false) {
    const textures = ['rig-actor-parts', 'rig-hand-grips', 'rig-bare-hands', 'rig-sleepwear', 'rig-nightwear-body']
    if (wardrobe) textures.push('rig-desktop-wardrobe')
    await Promise.all(textures.map(name => picture(name).decoded))
    return textures.every(available)
  }

  function isolatedPose(state, at) {
    const actor = stageActor(state, {}, at, [], state.camera)
    if (state.desktopWardrobe) {
      const parts = roomDesktopWardrobeRegions[state.desktopWardrobe]
      const art = available('rig-desktop-wardrobe')
      if (!parts || !art) throw new Error('missing_wardrobe_art')
      actor.pose.desktopWardrobe = {id:state.desktopWardrobe, parts, art}
    }
    return actor
  }

  function paintIsolated(actor, view, drawHeld) {
    ctx.setTransform(1,0,0,1,0,0)
    ctx.clearRect(0,0,canvas.width,canvas.height)
    ctx.setTransform(...view)
    paintActor(actor, false, false, drawHeld)
  }

  async function renderActorFrame(state, at) {
    await readyActor(Boolean(state.desktopWardrobe))
    const actor = isolatedPose(state, at)
    paintIsolated(actor,[canvas.width/width,0,0,canvas.height/height,0,0])
    return { image: canvas.toDataURL(), point: actor.pose.point, scale: actor.pose.scale }
  }

  function quiltStrip(wide, opening, movement, at, column) {
    const [x,y,w,h] = wide ? [1116,404,378,318] : [431,409,1039,413]
    const t = objectClamp(opening)
    const roll = movement?.roll || 0
    const f = column / 32
    const arc = Math.sin(Math.PI*t)*(68+32*(1-f))*(wide?0.56:1)
    const tug = (movement?.pull || 0)*Math.sin(f*Math.PI)*35
    const pleat = Math.sin(f*Math.PI*10)*11*t
    return {
      x: x+w*(0.65*t+f*(1-0.72*t)),
      y: y+y*0.09*t-arc*(1-f)-tug+pleat+roll*Math.sin(f*8+at/120)*3,
      w: w/32*(1-0.72*t)+0.5,
      h: h*(1-0.51*t),
    }
  }

  function paintQuilt(camera, opening, movement, at) {
    const wide = camera === 'full'
    const image = available(wide ? 'wide-quilt' : 'bed-quilt')
    if (!image) return
    if (!wide) {
      const columns = [0,bedQuiltCorner[0],.17,.32,.48,.64,.83,1], rows = [0,.16,bedQuiltCorner[1],.49,.70,1]
      const vertices = rows.map(v => columns.map(u => bedQuiltPoint(u,v,opening,movement)))
      const w = image.naturalWidth, h = image.naturalHeight
      paintRoomGrid(ctx,image,[0,0,0,0,w,h],vertices,rows.map(y=>y*h),columns.map(x=>x*w),.4)
      return
    }
    const sw = image.naturalWidth / 32
    for (let column = 0; column < 32; column++) {
      const {x,y,w,h} = quiltStrip(wide, opening, movement, at, column)
      ctx.drawImage(image, column*sw, 0, sw+0.4, image.naturalHeight, x,y,w,h)
    }
  }

  function paintWardrobeGarment(kind, point, width, height, angle = 0, held = false) {
    const coat = kind === 'coat'
    const image = available(coat ? 'wardrobe-coat' : 'rig-sleepwear')
    if (!image) return
    ctx.save()
    ctx.translate(point.x,point.y)
    ctx.rotate(angle)
    if (held && !coat) ctx.translate(0,height*.43)
    const draw = ([x,y,,,w,h],cx,cy,dw,dh,source=image) => ctx.drawImage(source,x,y,w,h,cx-dw/2,cy-dh/2,dw,dh)
    if (coat) {
      const ratio = image.naturalWidth/image.naturalHeight
      const h = Math.min(height,width/ratio)
      ctx.drawImage(image,-h*ratio/2,held ? -h*.045 : -h/2,h*ratio,h)
    }
    else if (kind === 'pajamas') {
      const h = Math.min(height,width*2.25)
      const fitted = available('rig-nightwear-body')
      if (fitted) draw(roomFittedNightwear.looseDress,0,0,h/2.25,h,fitted)
      else draw(roomNightwearRegion('dress','front'),0,0,h/2.25,h)
    } else if (kind === 'boot') {
      const rig = available('rig-actor-parts')
      if (rig) draw(roomRigParts.walk_boot_right,0,0,width,height,rig)
    } else if (kind === 'stocking') {
      const stocking = available('rig-nightwear-body')
      if (stocking) draw(roomFittedNightwear.stockings,0,0,width*.56,height,stocking)
      ctx.fillStyle='#524a51'
      ctx.fillRect(-width*.31,-height*.5,width*.62,6)
      ctx.fillRect(-width*.21,height*.37,width*.44,8)
    }
    ctx.restore()
  }

  function paintWardrobe(open, state) {
    if (open < .01) return
    const plate = document.getElementById('scene-image')
    if (!plate?.naturalWidth) return
    ctx.save()
    rectPolygon(wardrobePanel)
    const interior = ctx.createLinearGradient(1490,100,1566,110)
    interior.addColorStop(0,'#4d352e')
    interior.addColorStop(1,'#72503e')
    ctx.fillStyle=interior
    ctx.fillRect(1490,20,76,807)
    ctx.fillStyle='#a18165'
    ctx.fillRect(1490,228,76,5)
    ctx.fillRect(1490,608,76,11)
    const hanging = state.outfit === 'coat' ? 'pajamas' : 'coat'
    if (state.garment?.kind !== hanging && !(hanging==='coat' && state.wardrobeLayers?.coat > 0)) {
      paintWardrobeGarment(hanging,objectPoint(1523,369),65,233)
    }
    ctx.restore()
    const panelLeft=1490, panelTop=20, panelWidth=76, panelHeight=800
    const src = [panelLeft,panelTop,0,0,panelWidth,panelHeight]
    const rows = [0,170,350,560,800], cols=[0,38,76]
    const vertices=rows.map(y=>cols.map(x=>wardrobeDoorPoint(x+panelLeft,y+panelTop,open)))
    ctx.save()
    rectPolygon(wardrobePanel.map(([x,y])=>{
      const point=wardrobeDoorPoint(x,y,open)
      return [point.x,point.y]
    }))
    paintRoomGrid(ctx,plate,src,vertices,rows,cols,.7)
    ctx.restore()
  }

  function paintDoorHardware(name, project) {
    const img=available(name)
    if (!img) return
    const vertices=[-.5,.5].map(v=>[-.5,.5].map(u=>project(u,v)))
    const w=img.naturalWidth,h=img.naturalHeight
    paintRoomGrid(ctx,img,[0,0,0,0,w,h],vertices,[0,h],[0,w],.35)
  }

  function paintBathroomDoorLever(opening,latch) {
    paintDoorHardware('door-lever',(u,v)=>roomDoorLeverPoint(-12+u*66,2+v*19,opening,latch))
  }

  function paintBathroomDoor({open:opening, latch=0, active}) {
    if (!active && opening < .002 && latch < .002) return
    ctx.save()
    rectPolygon(bathDoorOpening)
    const shade=ctx.createLinearGradient(1533,400,1672,400)
    shade.addColorStop(0,'#6b5149')
    shade.addColorStop(1,'#3e3339')
    ctx.fillStyle=shade
    ctx.fillRect(1533,0,139,941)
    ctx.beginPath()
    ctx.moveTo(1533,808)
    ctx.lineTo(1672,799)
    ctx.lineTo(1672,941)
    ctx.lineTo(1533,868)
    ctx.closePath()
    ctx.save()
    ctx.clip()
    const plate=document.getElementById('scene-image')
    if (plate?.complete && plate.naturalWidth) ctx.drawImage(plate,1385,848,135,91,1533,795,139,146)
    ctx.fillStyle='rgb(78 52 52 / .49)'
    ctx.fillRect(1533,795,139,146)
    ctx.restore()

    const leaf=available('door-leaf')
    if (leaf) {
      const {naturalWidth:w,naturalHeight:h}=leaf
      const columns=[0,16,47,82,113,w], rows=[0,h*.27,h*.55,h*.82,h]
      const vertices=rows.map(v=>columns.map(u=>roomDoorPoint(1530+u,v,opening)))
      paintRoomGrid(ctx,leaf,[0,0,0,0,w,h],vertices,rows,columns,.42)
    }
    paintDoorHardware('door-plate',(u,v)=>roomDoorPoint(1626+u*27,482+v*66,opening))
    paintBathroomDoorLever(opening,latch)
    ctx.restore()
  }

  function setInteraction(state) {
    const id = state?.id || ''
    if (root.dataset.roomInteraction !== id) root.dataset.roomInteraction = id
  }

  function paint(now) {
    request = undefined
    if (!layout) return
    const { camera, motion, paused, snapshot, bedPose, quilt, loaded, sleepOutfit } = layout
    if (!loaded) return
    const elapsed = (paused ? 0 : now - (began ?? now)) + startingAge
    const id = snapshot?.activity?.status === 'running' ? snapshot.activity.kind : null
    const objects = positions(camera)
    const onSet = Boolean(snapshot?.scene?.bedroom)
    let puppet = motion?.puppet || (motion?.clip === 'walk' ? motion.walk : null)
    if (puppet && motion.outfit && !puppet.outfit) puppet = {...puppet,outfit:motion.outfit}
    if (!motion && camera === 'washroom' && id === 'wash_up') puppet = bathroomAction(elapsed,objects)
    const wideBed = !motion && camera === 'full' && Boolean(bedPose)
    if (!motion && (wideBed || camera === 'bed' && (id === 'use_phone' || bedPose))) {
      const sleeping = snapshot.scene?.bedroom?.pose === 'bed_sleep'
        || ['sleeping','forced_sleep'].includes(snapshot.sleep_phase)
      puppet = bedRestAction(elapsed,wideBed ? bedsideSet : objects,!sleeping && id === 'use_phone',quilt,sleeping,sleepOutfit)
    }
    if (!motion && camera === 'desk' && (roomFixtureActions.has(id) || layout.previewSeat)) {
      let noodle = null
      if (id && snapshot.activity?.noodle_timeline) {
        const world = Date.parse(snapshot.world_time)+Math.max(0,now-layout.sampledAt)
        noodle = noodlePhase(snapshot,world)
        if (noodle) noodle.age=Math.max(0,world-noodle.since)
      }
      puppet = deskActivity(layout.previewSeat ? 'seat' : id,elapsed,objects,noodle)
    }
    if (!puppet && onSet && !id && !bedPose && snapshot.sleep_phase === 'awake' && layout.anchor) {
      const point = objectPoint(layout.anchor.x * width / 100, layout.anchor.y * height / 100)
      puppet = { point, left: objectPoint(point.x - 46, point.y - 158),
        right: objectPoint(point.x + 38, point.y - 158) }
    }
    const actors = Boolean(puppet)
    const animated = !paused && puppet
    const movingHands = Object.values(puppet?.grips || {}).some(grip =>
      grip.stage === 'reach' || grip.stage === 'grasp' || grip.stage === 'release' && grip.curl > 0)
    const hz = movingHands || puppet?.walk || (puppet?.posture && !puppet.finished) || motion?.quiltGrip || ['brush', 'writing'].includes(puppet?.id) ? 60 : 30
    if (animated && now-lastPaint < 1000/hz-3.1) {
      queue()
      return
    }
    lastPaint = now
    ctx.setTransform(canvas.width/width,0,0,canvas.height/height,0,0)
    ctx.clearRect(0,0,width,height)
    // Furniture, mounting hardware and loose fixtures all share the same layer order.
    const held = new Set(puppet?.held?.map(item => item.name))
    const inReach = Object.entries(puppet?.grips || {}).filter(([side,grip])=>{
      const item=objects[grip.name]
      return item && !held.has(grip.name) && ['grasp','release'].includes(grip.stage)
        && objectDistance(puppet[side],objectGrip(puppet.placed?.[grip.name]||item))<16
    }).map(([,grip])=>grip.name)
    const actor = puppet && stageActor(puppet,wideBed ? bedsideSet : objects,now,inReach,wideBed ? 'bed' : camera)
    if (camera === 'washroom') {
      paintBathroomMirror(actor, puppet, objects, held, inReach, now)
      sprite('bath-fixtures', width / 2, height / 2, width, height)
      paintBathroomLever(puppet)
    }
    if (actor && camera==='desk' && objects.chair) {
      const body=available('rig-actor-parts')
      if (body) paintRoomRig(ctx,body,actor.pose,'tail')
    }
    const meal = puppet?.meal || ['prepare_noodles','eat_noodles','eat_meal','cook'].includes(id)
    for (const [name,item] of Object.entries(objects)) {
      if (held.has(name) || inReach.includes(name) || wideBed && name === 'phone' || name === 'chairArm' || (name==='noodles'&&puppet?.throwAway)
        || (name==='cover'&&puppet?.food?.covered)) continue
      if (!meal && ['bowl','noodles','chopsticks','cover','catchBowl','tea'].includes(name)) continue
      if (meal && camera==='desk' && ['paper','pen','book'].includes(name)) continue
      if (name==='noodleCake' && !puppet?.placed?.noodleCake) continue
      if (camera==='desk' && meal && (
        name === 'catchBowl' && !['drain','season','uncover'].includes(puppet.meal) ||
        name === 'chopsticks' && puppet.meal !== 'eat' ||
        name === 'kettle' && puppet.meal !== 'water' ||
        name === 'tea' && puppet.meal !== 'season'
      )) continue
      if (name === 'catchBowl' && !puppet?.recipe?.drain) continue
      if (name === 'chair') {
        const x = item.x + (puppet?.chairShift || 0)
        shadow(x,item.y+item.h*.45,item.w*.53,25,0.26)
        if (camera==='desk' && puppet?.chairLoad?.cushion) paintDeskChair({...item,x},puppet.chairLoad)
        else sprite(item.art,x,item.y,item.w,item.h)
      } else prop(name,item,puppet?.placed?.[name] || item,puppet || {},now)
    }
    const opening = puppet?.quiltOpen ?? layout.quiltOpen ?? 0
    const movement = puppet?.quiltMovement ?? quilt
    if (['bed','full'].includes(camera) && !puppet?.quiltInFront) {
      paintQuilt(camera, opening, movement, now)
    }
    if (camera==='washroom' && motion?.door) paintBathroomDoor(motion.door)
    if (camera === 'full' && puppet?.wardrobeOpen) paintWardrobe(puppet.wardrobeOpen,puppet)
    if (actor) {
      if (camera === 'washroom') paintBathroomWater(actor, now)
      ctx.save()
      if (camera==='washroom' && motion?.threshold) rectPolygon([[0,0],[1665,0],[1665,914],[1636,height],[0,height]])
      // Match the pillow and the mattress direction in the wide plate.
      if (wideBed) ctx.transform(.46,.13,0,.55,951,76)
      paintActor(actor)
      ctx.restore()
      if (['bed','full'].includes(camera) && puppet.quiltInFront) {
        paintQuilt(camera,opening,movement,now)
        const hand = actor.arms.find(arm => arm.name === puppet.quiltGrip)
        if (hand) paintHand(hand.joint,true,actor.pose.outfit !== 'coat')
      }
    }
    if (puppet) {
      if (puppet.pour && camera === 'desk') {
        const heldKettle = actor?.arms.find(arm=>arm.propArgs?.[0]==='kettle')?.propArgs[2]
        if (heldKettle) {
          const tip = objectAnchor(heldKettle, objects.kettle.spout)
          const target = puppet.meal ? puppet.placed?.bowl || objects.bowl : objects.deskCup
          const opening = objectAnchor(target,target.opening)
          if (tip.y < opening.y) waterLine(tip,opening,now)
        }
      }
      if (camera==='desk' && puppet.meal && actor) paintMealContact(actor,now)
    }
    if (arranging) outline(objects)
    setInteraction(puppet)
    if (puppet) root.dataset.outfit = actor.pose.outfit
    else delete root.dataset.outfit
    root.dataset.handAction=Object.entries(puppet?.grips||{})
      .map(([side,grip])=>side+':'+grip.name+':'+grip.stage+':'+grip.curl.toFixed(2)).join('|')
    actorPoint = puppet?.point
    root.dataset.objectActor = String(actors)
    canvas.hidden = false
    if (animated) queue()
  }

  function paintMealContact({ state,arms,objects }, at) {
    const propInHand = name => arms.find(arm=>arm.propArgs?.[0]===name)?.propArgs[2]
    if (state.drain) {
      const bowl=propInHand('bowl'), catchBowl=objects.catchBowl
      if (bowl) {
        const gap=objectAnchor(bowl,objects.bowl.lip), opening=objectAnchor(catchBowl,catchBowl.opening)
        if (gap.y<opening.y) waterLine(gap,opening,at,.82)
      }
    }
    if (state.tornStrip) {
      const tip=arms.find(arm=>arm.name==='right')?.joint.contact
      if (tip) {
        const [color]=noodlePackageStyle(state.recipe || defaultNoodleProduct)
        ctx.save()
        ctx.translate(tip.x,tip.y)
        ctx.rotate(-.45)
        ctx.fillStyle=color
        ctx.fillRect(-16,-3,22,6)
        ctx.restore()
      }
    }
    if (state.seasoning > 0 && state.seasoning < 1) {
      const sachet=propInHand('tea'), bowl=state.placed.bowl
      if (sachet) {
        const from=objectAnchor(sachet,[.72,.60]), to=objectAnchor(bowl,bowl.opening)
        ctx.fillStyle='#a26237'
        for (let i=0;i<11;i++) {
          const drop=objectBlend(from,to,((at/340+i/11)%1)**2)
          ctx.fillRect(drop.x+Math.sin(i*4)*5,drop.y,2.8,2)
        }
      }
    }
    if (state.bite > 0) {
      const sticks=propInHand('chopsticks')
      if (sticks) {
        const start=objectAnchor(sticks,objects.chopsticks.tip)
        ctx.lineWidth=2.1
        ctx.strokeStyle='#e4b66e'
        for (let i=0;i<5;i++) {
          const x=start.x+i*1.7, y=start.y+2
          ctx.beginPath()
          ctx.moveTo(x,y)
          ctx.quadraticCurveTo(x-6,y+14*state.bite,x+2.8,y+(20+i*2)*state.bite)
          ctx.stroke()
        }
      }
    }
  }

  function queue(force = false) {
    if (force) lastPaint = -Infinity
    if (layout && request === undefined) request = requestAnimationFrame(paint)
  }

  function show(next) {
    layout = next
    if (!layout) {
      if (request !== undefined) cancelAnimationFrame(request)
      request = undefined
      canvas.hidden = true
      settings.hidden = reset.hidden = true
      root.dataset.objectActor = 'false'
      root.dataset.roomInteraction = ''
      root.dataset.handAction = ''
      delete root.dataset.outfit
      clockKey = undefined
      began = undefined
      return
    }
    const ac = layout.snapshot?.activity
    const key = [layout.camera, layout.snapshot?.character_id, ac?.started_at, ac?.kind, layout.previewSeat].join('|')
    if (clockKey !== key || layout.restart) {
      clockKey = key
      began = undefined
      startingAge = layout.activityAge
    }
    if(layout.loaded&&began===undefined) began=performance.now()
    if (!layout.loaded) {
      canvas.hidden = true
      root.dataset.objectActor = 'false'
    }
    settings.hidden = root.dataset.surface !== 'room'
    reset.hidden = settings.hidden || !arranging
    queue(true)
  }

  function storageKey() {
    return 'digital-life-room-layout-2:' + (layout?.snapshot?.character_id || 'default')
  }

  function changes() {
    const key = storageKey()
    if (!overrides.has(key)) {
      let values = {}
      try { values = JSON.parse(localStorage.getItem(key)) || {} } catch {}
      overrides.set(key,values)
    }
    return overrides.get(key)
  }

  function positions(camera) {
    const deltas=changes()
    return Object.fromEntries(Object.entries(roomObjectSets[camera] || {}).map(([name,item])=>{
      const owner=name==='chairArm'?'chair':name
      const delta=draft?.key === owner && draft.camera === camera ? draft : deltas[owner]
      const scale=camera === 'full' ? 0.43 : 1
      return [name,{...item,x:item.x+(delta?.dx||0)*scale,y:item.y+(delta?.dy||0)*scale}]
    }))
  }

  const movable = new Set(['chair','toothbrush','rinseCup','deskCup','paper','pen','book','kettle','bowl','noodles','chopsticks','tea','phone','cover'])
  function outline(objects) {
    ctx.save()
    ctx.strokeStyle='#f9dc93'
    ctx.lineWidth=2
    ctx.setLineDash([5,3])
    for(const [name,o] of Object.entries(objects)) if(movable.has(name))
      ctx.strokeRect(o.x-o.w/2-3,o.y-o.h/2-3,o.w+6,o.h+6)
    ctx.restore()
  }

  if (actorOnly) return {readyActor, isolatedPose, paintIsolated}

  function pointer(event) {
    const box=canvas.getBoundingClientRect()
    return objectPoint((event.clientX-box.left)*width/box.width,(event.clientY-box.top)*height/box.height)
  }
  settings.addEventListener('click',()=>{
    arranging=!arranging
    settings.setAttribute('aria-pressed',String(arranging))
    root.dataset.arrangingObjects=String(arranging)
    reset.hidden=!arranging
    queue(true)
  })
  reset.addEventListener('click',()=>{
    overrides.set(storageKey(),{})
    try { localStorage.removeItem(storageKey()) } catch {}
    queue(true)
  })
  view.addEventListener('pointerdown',event=>{
    if(!arranging || event.button!==0 || !layout || layout.motion || layout.snapshot?.activity?.status==='running') return
    const p=pointer(event)
    const objects=positions(layout.camera)
    const pick=Object.keys(objects).reverse().find(name=>{
      const {x,y,w,h}=objects[name]
      return movable.has(name)&&Math.abs(p.x-x)<w/2+6&&Math.abs(p.y-y)<h/2+6
    })
    if(!pick) return
    const offset=changes()[pick]||{dx:0,dy:0}
    drag={ key:pick,camera:layout.camera,p,x:offset.dx,y:offset.dy }
    view.setPointerCapture(event.pointerId)
    event.preventDefault()
  })
  view.addEventListener('pointermove',event=>{
    if(!drag) return
    const p=pointer(event)
    const scale=drag.camera==='full'?0.43:1
    draft={...drag,dx:objectClamp(drag.x+(p.x-drag.p.x)/scale,-75,75),
      dy:objectClamp(drag.y+(p.y-drag.p.y)/scale,-20,20)}
    queue(true)
  })
  function release(commit) {
    if(commit&&draft) {
      const {key,dx,dy}=draft
      const values=changes()
      values[key]={dx,dy}
      try { localStorage.setItem(storageKey(),JSON.stringify(values)) } catch {}
    }
    drag=draft=null
    queue(true)
  }
  view.addEventListener('pointerup',()=>release(true))
  view.addEventListener('pointercancel',()=>release(false))
  return { show,ready,queue,renderActorFrame,get actorPoint(){return actorPoint} }
}

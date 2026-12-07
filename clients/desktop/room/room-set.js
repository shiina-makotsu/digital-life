/* Render the staged actor and the same room objects under one camera transform. */
function startRoomSet(canvas, avatar, label) {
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
  let lastLabel
  let lastActor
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
    names.push('door-leaf','door-plate','door-lever')
    if (camera === 'bed' || camera === 'full') names.push(camera === 'bed' ? 'bed-quilt' : 'wide-quilt')
    names.push('rig-actor-parts', 'rig-hand-grips')
    if (camera === 'washroom') names.push('bath-mirror', 'bath-fixtures', 'faucet-lever',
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
    sprite(item.art, pose.x, pose.y, pose.w, pose.h, pose.angle, item.flip)
    if (name === 'paper' && state.ink) {
      ctx.save()
      ctx.translate(pose.x, pose.y)
      ctx.rotate(pose.angle || 0)
      ctx.strokeStyle = '#6d505f'
      ctx.lineWidth = 1.6
      for (let line = 0; line < 3; line++) {
        const fraction = objectEase((state.ink * 3 - line) / .82)
        ctx.beginPath()
        ctx.moveTo(-32, -7 + line * 8)
        ctx.lineTo(-32 + 61 * fraction, -7 + line * 8)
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

  function paintHand(joint, front) {
    const atlas = available('rig-hand-grips')
    if (!atlas) return
    const { width: w, height: h, wristX, wristY } = roomHandAtlas
    const { wrist, handMatrix, handScale, pinch, column, handAnchor } = joint
    ctx.save()
    ctx.translate(wrist.x, wrist.y)
    ctx.transform(...handMatrix, 0, 0)
    ctx.scale(handScale, handScale)
    if (front) {
      const [x, y] = handAnchor
      ctx.beginPath()
      ctx.ellipse(x - 5, y + 6, pinch ? 12 : 16, pinch ? 19 : 23, -.17, 0, Math.PI * 2)
      ctx.clip()
    }
    ctx.drawImage(atlas, column * w, pinch ? 0 : h, w, h, -wristX, -wristY, w, h)
    ctx.restore()
  }

  function stageActor(state, objects, at, inReach) {
    const pose = roomActorPose(state, at)
    const arms = []
    for (const [i, name] of ['left', 'right'].entries()) {
      const target = state[name]
      if (!target && !pose.walking) continue
      const held = state.held?.find(item => item.hand === name)
      const item = held ? objects[held.name] : null
      const grip = state.grips?.[name]
      const turn = held ? held.angle - (item?.angle || 0) : 0
      const joint = pose.walking ? roomWalkJoint(pose, i) : solveRoomArm(pose.shoulder(i), target, i ? 1 : -1,
        pose.scale, grip, turn, pose.profile ? pose.facing : 0)
      let propArgs
      if (item) propArgs = [held.name, item, propPose(item, joint.contact, held.angle, held.scale)]
      else if (grip && inReach.includes(grip.name)) {
        const fixture = objects[grip.name]
        propArgs = [grip.name, fixture, state.placed?.[grip.name] || fixture]
      }
      arms.push({ name, joint, propArgs, holdsTowel: Boolean(item && held.name === 'towel') })
    }
    return { state, pose, arms, objects }
  }

  function paintActor({ state, pose, arms, objects }, reflected = false) {
    const body = available('rig-actor-parts')
    if (!body) return
    const { point, scale, at } = pose
    if (!reflected) shadow(point.x, point.y, 59, 12, .31)
    paintRoomRig(ctx, body, pose, 'back', reflected)
    ctx.save()
    if (layout.camera === 'desk' && pose.seat > .34) {
      rectPolygon([[682,941],[678,743],[798,676],[925,601],[1026,501],[1665,491],[1665,941]])
    }
    paintRoomRig(ctx, body, pose, 'lower', reflected)
    ctx.restore()

    const paintArm = ({ name, joint, propArgs, holdsTowel }) => {
      const side = pose.profile || pose.facing > 0 ? name : name === 'left' ? 'right' : 'left'
      if (propArgs && !holdsTowel) prop(...propArgs, state, at)
      paintHand(joint, false)
      paintRoomSleeve(ctx, body, joint, scale, side)
      if (!propArgs || holdsTowel) return
      if (propArgs[0] !== 'towel') {
        const { x, y } = joint.contact
        ctx.save()
        ctx.beginPath()
        ctx.arc(x, y, Math.min(6.5, propArgs[2].w * .22), 0, 2 * Math.PI)
        ctx.clip()
        prop(...propArgs, state, at)
        ctx.restore()
      }
      paintHand(joint, true)
    }
    const paintArmLayer = layer => {
      for (const arm of layer) paintArm(arm)
      const holding = layer.find(arm => arm.holdsTowel)
      if (holding) {
        // The cloth hangs in front of the cuffs, with the pinching fingers over its hem.
        prop(...holding.propArgs, state, at)
        paintHand(holding.joint, true)
      }
    }

    const behind = ({ name }) => pose.rear ? !reflected : pose.profile && name !== pose.nearArm
    paintArmLayer(arms.filter(behind))
    paintRoomRig(ctx, body, pose, 'torso', reflected)
    paintRoomRig(ctx, body, pose, 'front', reflected)
    paintArmLayer(arms.filter(arm => !behind(arm)))
    if (layout.camera === 'desk' && pose.seat >= .52 && objects.chairArm) {
      const arm = objects.chairArm
      sprite(arm.art, arm.x + (state.chairShift || 0), arm.y, arm.w, arm.h)
    }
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
    const sw = image.naturalWidth / 32
    for (let column = 0; column < 32; column++) {
      const {x,y,w,h} = quiltStrip(wide, opening, movement, at, column)
      ctx.drawImage(image, column*sw, 0, sw+0.4, image.naturalHeight, x,y,w,h)
    }
  }

  function oldActor(point, angle) {
    if (!point || avatar.hidden) return
    const size = roomAvatarWidth(height)
    ctx.save()
    ctx.translate(point.x*width/100,point.y*height/100)
    ctx.rotate((angle || 0)*Math.PI/180)
    ctx.drawImage(avatar,-size/2,-(210.5/256)*size,size,size)
    ctx.restore()
  }

  function paintDoor(camera, opening, latch = 0) {
    if (!['full','washroom'].includes(camera)) return
    const bath = camera === 'washroom'
    const width = bath ? 142 : 153
    const hinge = bath ? 1672 : 4
    const scale = Math.max(0.16,Math.cos(opening*1.35))
    if (bath && opening < 0.002 && latch < 0.002) return
    ctx.save()
    const area = bath ? [[1530,62],[1620,0],[1672,0],[1672,941],[1549,872],[1531,798]]
      : [[0,0],[132,46],[135,865],[0,941]]
    rectPolygon(area)
    const grad = ctx.createLinearGradient(hinge,0,bath?1530:139,0)
    grad.addColorStop(0,'#322836')
    grad.addColorStop(0.7,'#4e3d44')
    grad.addColorStop(1,'#746054')
    ctx.fillStyle = grad
    ctx.fillRect(bath?1528:0,0,160,941)
    ctx.fillStyle = '#856858'
    ctx.fillRect(bath?1534:0,867,150,74)
    ctx.translate(hinge,0)
    ctx.scale(bath ? scale : -scale,1)
    sprite('door-leaf',-width/2,470,width,941)
    sprite('door-plate',-30,484,27,66)
    ctx.translate(-31,479)
    ctx.rotate(-0.32*latch)
    sprite('door-lever',-31,3,66,19)
    ctx.restore()
  }

  function setLabel(state) {
    const next = state?.label || ''
    const id = state?.id || ''
    if (lastLabel === next && root.dataset.roomInteraction === id) return
    lastLabel = next
    root.dataset.roomInteraction = id
    if (next || root.dataset.baseActivity) label.textContent = next || root.dataset.baseActivity
  }

  function paint(now) {
    request = undefined
    if (!layout) return
    const { camera, motion, paused, snapshot, bedPose, quilt, loaded } = layout
    if (!loaded) return
    const elapsed = (paused ? 0 : now - (began ?? now)) + startingAge
    const id = snapshot?.activity?.status === 'running' ? snapshot.activity.kind : null
    const objects = positions(camera)
    const onSet = Boolean(snapshot?.scene?.bedroom)
    let puppet = motion?.puppet || (motion?.clip === 'walk' ? motion.rigWalk : null)
    if (!motion && camera === 'washroom' && id === 'wash_up') puppet = bathroomAction(elapsed,objects)
    if (!motion && camera === 'bed' && id === 'use_phone') puppet = bedsidePhone(elapsed,objects)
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
    const standingBehindQuilt = Boolean(onSet && bedPose && id !== 'use_phone' && ['bed','full'].includes(camera))
    const actors = Boolean(puppet || standingBehindQuilt)
    const animated = !paused && (puppet || standingBehindQuilt && quilt?.pull)
    const movingHands = Object.values(puppet?.grips || {}).some(grip =>
      grip.stage === 'reach' || grip.stage === 'grasp' || grip.stage === 'release' && grip.curl > 0)
    const hz = movingHands || (puppet?.posture && !puppet.finished) || motion?.quiltGrip || ['brush', 'writing', 'room-walk'].includes(puppet?.id) ? 60 : 30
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
    const actor = puppet && stageActor(puppet, objects, now, inReach)
    if (camera === 'washroom') {
      paintBathroomMirror(actor, puppet, objects, held, inReach, now)
      sprite('bath-fixtures', width / 2, height / 2, width, height)
      paintBathroomLever(puppet)
    }
    for (const [name,item] of Object.entries(objects)) {
      if (held.has(name) || inReach.includes(name) || name === 'chairArm' || (name==='noodles'&&puppet?.throwAway)) continue
      if (name === 'chair') {
        const x = item.x + (puppet?.chairShift || 0)
        shadow(x,item.y+item.h*.45,item.w*.53,25,0.26)
        sprite(item.art,x,item.y,item.w,item.h)
      } else prop(name,item,puppet?.placed?.[name] || item,puppet || {},now)
    }
    if (standingBehindQuilt && !puppet) oldActor(bedPose,bedPose.angle)
    if (camera === 'bed' || camera === 'full') {
      const opening = motion?.quiltOpen ?? layout.quiltOpen
      let handAtEdge
      if (camera === 'bed' && motion?.frame?.clip === 'bed_raise' && motion.bedProgress > .04 && opening < .29) {
        const strip = quiltStrip(false, opening, quilt, now, 8)
        const shoulder = objectPoint(687 + opening * 140, 468 - 38 * motion.bedProgress)
        const palm = objectPoint(strip.x + strip.w * .5, strip.y + strip.h * .067)
        const grip = gripHand('quilt', motion.quiltGrip * (1 - objectEase((opening - .16) / .13)),
          opening < .16 ? 'grasp' : 'release')
        const scale = height * 0.40 / 570
        handAtEdge = solveRoomArm(shoulder, palm, -1, scale, grip)
        const atlas = available('rig-actor-parts')
        if (atlas) paintRoomSleeve(ctx, atlas, handAtEdge, scale)
        paintHand(handAtEdge, false)
      }
      paintQuilt(camera, opening, quilt, now)
      if (handAtEdge) paintHand(handAtEdge, false)
    }
    if (puppet?.meal && puppet.cake > 0 && !held.has('bowl')
      && !(puppet.meal === 'cover' && puppet.placed?.cover)) {
      const bowl = puppet.placed?.bowl || objects.bowl
      if (puppet.soup) {
        ctx.fillStyle='rgb(162 104 59 / .55)'
        ctx.beginPath()
        ctx.ellipse(bowl.x,bowl.y-bowl.h*.24,bowl.w*.38,bowl.h*.17,0,0,Math.PI*2)
        ctx.fill()
      }
      const source=objectPoint(puppet.left.x,puppet.left.y)
      const item=objectBlend(source,objectPoint(bowl.x,bowl.y-bowl.h*.22),puppet.cake)
      sprite('noodle-cake',item.x,item.y,58,32,-.1)
    }
    paintDoor(camera,motion?.door?.open || 0,motion?.door?.latch || 0)
    if (actor) {
      if (camera === 'washroom') paintBathroomWater(actor, now)
      paintActor(actor)
    }
    if (puppet) {
      if (puppet.pour && camera === 'desk') {
        const heldKettle = puppet.held.find(item=>item.name==='kettle')
        if (heldKettle) {
          const kettle = objects.kettle
          const pose = propPose(kettle,puppet.left,heldKettle.angle,heldKettle.scale)
          const sx=pose.w*.46,sy=-pose.h*.23
          const tip=objectPoint(pose.x+sx*Math.cos(pose.angle)-sy*Math.sin(pose.angle),
            pose.y+sx*Math.sin(pose.angle)+sy*Math.cos(pose.angle))
          const target = puppet.meal ? puppet.placed?.bowl || objects.bowl : objects.deskCup
          waterLine(tip,objectPoint(target.x,target.y-target.h*.42),now)
        }
      }
      if (puppet.drain && camera === 'desk') {
        const target = objects.catchBowl
        waterLine(objectPoint(puppet.left.x-38,puppet.left.y+9),
          objectPoint(target.x,target.y-target.h*.18),now,.74)
      }
    }
    if (arranging) outline(objects)
    setLabel(puppet)
    root.dataset.handAction=Object.entries(puppet?.grips||{})
      .map(([side,grip])=>side+':'+grip.name+':'+grip.stage+':'+grip.curl.toFixed(2)).join('|')
    lastActor = actors
    actorPoint = puppet?.point
    root.dataset.objectActor = String(actors)
    canvas.hidden = false
    if (animated) queue()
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
      lastLabel = ''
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
  new MutationObserver(()=>{
    if(lastActor && layout?.bedPose) queue(true)
  }).observe(avatar,{attributes:true,attributeFilter:['data-frame','data-clip']})
  return { show,ready,queue,get caption(){return lastLabel},get actorPoint(){return actorPoint} }
}

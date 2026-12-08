const desktopActivities = {
  draft:'work', use_computer:'work', maintain_server:'work', game:'work',
  read:'desk', craft:'desk', assemble_model:'desk', clean:'desk',
  drink_water:'water', drink_milk:'tea', grind_coffee:'coffee', brew_coffee:'coffee', drink_coffee:'coffee',
  brew_tea:'tea', drink_tea:'tea', boil_water:'kettle',
  prepare_noodles:'meal', eat_noodles:'meal', eat_meal:'meal', cook:'cook',
  order_food:'meal', use_phone:'phone', consult_clinic:'phone', wash_up:'wash',
  short_rest:'bed', care_rest:'bed',
}

function desktopPropRequest(snapshot, clip, outfit, night) {
  if (snapshot?.environment !== 'desktop') return null
  const temperature = snapshot.desktop_temperature_c
  const context = {outfit, temperature, cover:!(temperature >= 24)}
  const boiling = Boolean(snapshot.background?.includes('boil_water'))
  if (['sleeping','forced_sleep'].includes(snapshot.sleep_phase)) {
    return {...context, group:'bed', action:'sleep', closeEyes:true, settled:night?.phase === 'rest'}
  }
  const activity = snapshot.activity?.status === 'running' ? snapshot.activity : null
  const action = activity?.kind === 'write_diary' ? 'draft' : activity?.kind === 'read_diary' ? 'read' : activity?.kind
  const group = action && Object.hasOwn(desktopActivities,action) ? desktopActivities[action] : null
  if (group) return {...context, group, action, activity,
    spareKettle:boiling && ['work','desk','phone','meal'].includes(group) && action !== 'prepare_noodles'}
  if (['prone_rest','side_lying','leaning'].includes(clip)) {
    return {...context, group:'bed', action:clip}
  }
  if (['sit_down','chair_rest','rise_from_chair'].includes(clip)) {
    return {...context, group:'chair', action:clip}
  }
  if (boiling) return {...context, group:'kettle', action:'boil_water'}
  if (snapshot.background?.includes('order_food')) return {...context, group:'meal', action:'order_food'}
  return null
}

const desktopPropEntrance = 320
const desktopBedMovement = 2680
const desktopPropExit = 300
const desktopIdentityView = [1,0,0,1,0,0]
const desktopLooseProps = ['bath-basin', 'bath-tap', 'toothbrush', 'washcloth', 'bowl', 'rinse-cup', 'desk-glass']

function desktopBedPoseAt(request, elapsed) {
  return request.settled ? 0 : 1-objectClamp((elapsed-desktopPropEntrance*.58)/desktopBedMovement)
}

function startDesktopPropStage(canvas, setActive) {
  const ctx = canvas.getContext('2d')
  const figure = document.createElement('canvas')
  figure.width = canvas.width
  figure.height = canvas.height
  const figureContext = figure.getContext('2d', {willReadFrequently:true})
  let painter
  let art
  let loaded
  const loose = new Map()
  let scene
  let wanted
  let pending
  let visible = false
  let still = false
  let worldTime
  let lastPaint = 0
  let previousFrame = 0

  function decode(url) {
    const image = new Image()
    image.src = 'assets/objects/' + url + '.webp'
    return image.decode().then(() => image).catch(() => null)
  }

  function load() {
    if (!loaded) {
      painter = startRoomSet(figure,{actorOnly:true})
      loaded = Promise.all([painter.readyActor(true), decode('desktop-props'),
        ...desktopLooseProps.map(async name => loose.set(name,await decode(name)))])
        .then(([actorReady, sheet]) => {
          if (!actorReady || !sheet) return
          art = sheet
          advance(performance.now())
        })
    }
  }

  function showVisible(value) {
    if (value === visible) return
    visible = value
    setActive(value)
    if (!value) {
      delete canvas.dataset.desktopStage
      delete canvas.dataset.stagePhase
      delete canvas.dataset.stageProps
      delete canvas.dataset.bedCover
    } else {
      canvas.hidden = false
      canvas.previousElementSibling.hidden = true
    }
  }

  function drawSprite(target, name, x, y, w, h, alpha, angle = 0, appearing = 1, mirror = false) {
    const region = desktopPropRegions[name]
    const image = region ? art : loose.get(name)
    if (!image || alpha < .012) return false
    target.save()
    target.globalAlpha *= alpha
    target.translate(x,y+(1-appearing)*4)
    target.rotate(angle)
    const scale = .84 + .16*appearing
    target.scale(mirror ? -scale : scale,scale)
    if (name === 'desk-glass') target.filter = 'grayscale(.93) brightness(1.47)'
    if (region) target.drawImage(image,...region,-w/2,-h/2,w,h)
    else target.drawImage(image,-w/2,-h/2,w,h)
    target.restore()
    return true
  }

  function render(now) {
    const {request, start, actionAt, exit} = scene
    const age = still ? 3100 : Math.max(0,now-actionAt)
    const entry = still ? 1 : objectEase((now-start)/desktopPropEntrance)
    const closing = exit === undefined ? 0 : now-exit
    const fade = objectEase((closing - (scene.exitMove || 0))/desktopPropExit)
    const reveal = entry*(1-fade)
    const delta = previousFrame ? Math.min(60, now-previousFrame) : 0
    const targetCover = Number(Boolean(request.cover))
    scene.cover += (targetCover-scene.cover)*(still ? 1 : Math.min(1,delta/130))
    const targetKettle = Number(Boolean(request.spareKettle))
    scene.kettle += (targetKettle-scene.kettle)*(still ? 1 : Math.min(1,delta/110))
    previousFrame = now
    const props = new Set()
    ctx.clearRect(0,0,canvas.width,canvas.height)
    function prop(name, x, y, w, h, {angle = 0, alpha = 1, fixed = false, mirror = false} = {}) {
      if (drawSprite(ctx,name,x,y,w,h,alpha*reveal,angle,fixed ? 1 : reveal,mirror)) props.add(name)
    }
    if (scene.kettle > .02) {
      const alpha = scene.kettle
      // A background task keeps its own place beside the work surface.
      prop('desk',37,198,52,36,{alpha})
      prop('kettle',38,168,25,32,{alpha})
      desktopSteam(ctx,39,151,age,.43*alpha*reveal)
    }
    const frame = {request, age, entry, exit, closing, reveal, cover:scene.cover, still,
      exitPose:scene.exitPose, elapsed:still ? 4300 : now-start, world:worldTime(), ctx, prop}
    const {state, view = desktopIdentityView, front, held = {}} = desktopPropAction(frame)
    const actor = painter.isolatedPose(state,age)
    painter.paintIsolated(actor,view,(handCtx,hand,joint) => {
      const item = held[hand]
      if (!item) return false
      const at = joint.contact
      const {name,w,h,dx = 0,dy = 0,angle = 0,alpha = 1} = item
      const drawn = drawSprite(handCtx,name,at.x+dx,at.y+dy,w,h,alpha*reveal,angle)
      if (drawn) props.add(name)
      return drawn
    })
    ctx.drawImage(figure,0,0)
    front?.(actor)
    if (!still && reveal > .02 && reveal < .98) desktopPropGlints(ctx,reveal,request.group === 'bed' ? 125 : 195)
    canvas.dataset.clip = 'desktop_' + request.action
    canvas.dataset.desktopStage = request.group
    canvas.dataset.stagePhase = exit !== undefined ? 'leaving' : entry < .99 ? 'arriving' : 'active'
    canvas.dataset.stageProps = [...props].join(' ')
    canvas.dataset.bedCover = String(props.has('quilt'))
  }

  function advance(now) {
    cancelAnimationFrame(pending)
    pending = undefined
    if (!art) return
    const exitTime = (scene?.exitMove || 0)+desktopPropExit
    if (scene?.exit !== undefined && now-scene.exit >= exitTime) scene = undefined
    if (!scene && wanted) {
      scene = {request:wanted,start:now,actionAt:now,cover:Number(Boolean(wanted.cover)),kettle:0}
      previousFrame = 0
    }
    if (!scene) {
      showVisible(false)
      return
    }
    showVisible(true)
    if (still || now-lastPaint >= 38) {
      render(now)
      lastPaint = now
    }
    if (!still) pending = requestAnimationFrame(advance)
  }

  function sync(request, {paused, interrupt, currentWorldTime}) {
    wanted = request
    worldTime = currentWorldTime
    still = paused
    if (interrupt) {
      wanted = scene = undefined
      cancelAnimationFrame(pending)
      pending = undefined
      showVisible(false)
      return
    }
    const now = performance.now()
    if (scene && request?.group === scene.request.group) {
      if (request.action !== scene.request.action || request.activity?.id !== scene.request.activity?.id) {
        scene.actionAt = now
      }
      scene.request = request
      scene.exit = undefined
      scene.exitMove = 0
    } else if (still) {
      scene = undefined
    } else if (scene && scene.exit === undefined) {
      scene.exit = now
      if (scene.request.group === 'bed') {
        scene.exitPose = desktopBedPoseAt(scene.request,now-scene.start)
        scene.exitMove = (1-scene.exitPose)*desktopBedMovement
      }
    }
    if (request) load()
    advance(now)
    if (request) return loaded
  }

  return {
    sync,
    active:() => visible,
    hit(x,y) {
      return visible && figureContext.getImageData(x,y,1,1).data[3] > 40
    },
  }
}

function desktopPropGlints(ctx, visibility, x) {
  ctx.save()
  ctx.globalAlpha = Math.sin(visibility*Math.PI)*.65
  ctx.fillStyle = '#ffeaf4'
  for (const [dx,y] of [[-29,183],[39,166],[-12,151]]) {
    const at = x+dx
    const radius = 1.6+1.3*visibility
    ctx.beginPath()
    ctx.moveTo(at,y-radius*2)
    ctx.lineTo(at+radius,y)
    ctx.lineTo(at,y+radius*2)
    ctx.lineTo(at-radius,y)
    ctx.closePath()
    ctx.fill()
  }
  ctx.restore()
}

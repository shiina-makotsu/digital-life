/* The coordinates are authored on the original 1672 × 941 camera plates.
 * Fixtures have a fixed mount. Loose things have one home and one pose. */
const objectSceneSize = { width: 1672, height: 941 }
const roomPlates = {
  full: 'full-plate', bed: 'bed-plate', desk: 'desk-plate', washroom: 'bath-plate',
}

const bathroomSet = {
  brushStand: { art: 'brush-stand', x: 560, y: 640, w: 38, h: 49, depth: 16 },
  toothbrush: { art: 'toothbrush', x: 564, y: 619, w: 20, h: 58, grip: [.72, .74], depth: 16 },
  rinseCup: { art: 'rinse-cup', x: 818, y: 654, w: 25, h: 22,
    grip: [.076, .47], rim: [.46, .17], opening: [.60, .115], depth: 32 },
  towelRack: { art: 'washcloth-rail', x: 1036, y: 569, w: 76, h: 15 },
  towel: { art: 'washcloth', x: 1036, y: 605, w: 56, h: 78, grip: [.18, .14], depth: 8 },
  bathTowel: { art: 'face-towel', x: 1214, y: 623, w: 101, h: 151 },
}
const bathroomMounts = {
  mirror: [439, 278, 531, 306],
  mirrorFrame: { x: 710, y: 400, w: 600, h: 450 },
  counterY: 671,
  faucetTop: 568,
  lever: { x: 806, y: 628 },
  leverSize: [8.2, 22],
  spout: { x: 708, y: 605 },
  sink: { x: 705, y: 648 },
  station: { x: 705, y: 851 },
  exit: { x: 1534, y: 873 },
  handle: { x: 1595, y: 481 },
}
const bathroomDepth = { actor: 83, tap: 18, basin: 22, vanity: 39 }
const bathroomReflectionFixtures = [
  { art: 'bath-vanity', x: 656.5, y: 744.5, w: 725, h: 195, depth: bathroomDepth.vanity },
  { art: 'bath-basin', x: 667.5, y: 645.5, w: 229, h: 57, depth: bathroomDepth.basin },
  { art: 'bath-tap', x: 756, y: 615, w: 126, h: 106, depth: bathroomDepth.tap },
]

function bathroomReflection(depth = bathroomDepth.actor) {
  const [x, , width] = bathroomMounts.mirror
  const distance = 1200
  const scale = (distance - depth) / (distance + depth)
  return { scale, x: (x + width / 2) * (1 - scale), y: -262 * (1 - scale) }
}

function bathroomMirrorPoint(point, depth) {
  const camera = bathroomReflection(depth)
  return objectPoint(point.x * camera.scale + camera.x, point.y * camera.scale + camera.y)
}

function bathroomTap(open = 0) {
  const angle = objectClamp(open) * 1.02
  const [, height] = bathroomMounts.leverSize
  const root = bathroomMounts.lever
  const at = distance => objectPoint(root.x + Math.sin(angle) * distance, root.y - Math.cos(angle) * distance)
  return { angle, center: at(height / 2), grip: at(height * .80) }
}

const deskSet = {
  chair: { art: 'desk-chair', x: 1065, y: 575, w: 476, h: 669 },
  chairArm: { art: 'chair-arm', x: 1024, y: 648, w: 183, h: 180 },
  penPot: { art: 'pen-pot', x: 228, y: 548, w: 114, h: 152 },
  paper: { art: 'notes', x: 765, y: 617, w: 138, h: 43, grip: [0.88, 0.63] },
  pad: { art: 'notepad', x: 528, y: 648, w: 154, h: 49 },
  pen: { art: 'pencil', x: 805, y: 606, w: 20, h: 52, angle: -1.25, grip: [0.56, 0.59] },
  book: { art: 'desk-book', x: 695, y: 658, w: 188, h: 78, grip: [0.92, 0.53] },
  deskCup: { art: 'desk-mug', x: 908, y: 548, w: 99, h: 83, grip: [0.92, 0.57] },
  glass: { art: 'desk-glass', x: 822, y: 455, w: 45, h: 51 },
  kettle: { art: 'kettle', x: 818, y: 557, w: 116, h: 93, grip: [0.10, 0.35] },
  bowl: { art: 'bowl', x: 720, y: 682, w: 123, h: 73, grip: [0.83, 0.56] },
  noodles: { art: 'packet', x: 639, y: 674, w: 79, h: 56, grip: [0.78, 0.52] },
  chopsticks: { art: 'chopsticks', x: 774, y: 641, w: 111, h: 22, grip: [0.78, 0.53] },
  cover: { art: 'bowl-cover', x: 618, y: 729, w: 101, h: 49, grip: [0.82, 0.38] },
  catchBowl: { art: 'bowl', x: 660, y: 630, w: 83, h: 51 },
  tea: { art: 'tea', x: 630, y: 602, w: 44, h: 34, grip: [0.66, 0.55] },
  bin: { art: 'bin', x: 759, y: 866, w: 101, h: 123 },
}
const wideSet = {
  chair: { art: 'wide-chair', x: 515, y: 549, w: 251, h: 476 },
  penPot: { art: 'wide-pen-pot', x: 209, y: 470, w: 49, h: 76 },
  paper: { art: 'wide-notes', x: 347, y: 521, w: 96, h: 43 },
  pen: { art: 'pencil', x: 345, y: 527, w: 13, h: 39, angle: -1.36 },
  book: { art: 'wide-book', x: 248, y: 552, w: 149, h: 62 },
  deskCup: { art: 'wide-mug', x: 293, y: 483, w: 57, h: 56 },
  kettle: { art: 'kettle', x: 244, y: 516, w: 70, h: 58 },
  bowl: { art: 'bowl', x: 321, y: 561, w: 66, h: 39 },
  noodles: { art: 'packet', x: 234, y: 525, w: 44, h: 35 },
  chopsticks: { art: 'chopsticks', x: 321, y: 571, w: 61, h: 12 },
  cover: { art: 'bowl-cover', x: 218, y: 568, w: 62, h: 26 },
  catchBowl: { art: 'bowl', x: 269, y: 565, w: 39, h: 25 },
  tea: { art: 'tea', x: 261, y: 569, w: 27, h: 20 },
  bin: { art: 'bin', x: 384, y: 758, w: 57, h: 67 },
  phone: { art: 'phone', x: 1097, y: 426, w: 30, h: 23 },
}
const bedsideSet = {
  phone: { art: 'phone', x: 408, y: 519, w: 57, h: 37, grip: [0.73, 0.66] },
}

const roomObjectSets = { full: wideSet, bed: bedsideSet, desk: deskSet, washroom: bathroomSet }
const roomFixtureActions = new Set([
  'draft', 'read', 'craft', 'assemble_model', 'use_computer', 'game', 'maintain_server',
  'drink_water', 'drink_tea', 'drink_coffee', 'boil_water', 'brew_tea', 'brew_coffee', 'grind_coffee',
  'prepare_noodles', 'eat_noodles', 'eat_meal', 'cook', 'clean',
])
const objectClamp = (value, low = 0, high = 1) => Math.max(low, Math.min(high, value))
const objectEase = value => { const t = objectClamp(value); return t * t * (3 - 2 * t) }
const objectPoint = (x, y) => ({ x, y })
const objectBlend = (a, b, t) => objectPoint(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t)
const objectDistance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y)

function objectAnchor(object, [u, v]) {
  const dx = (u - .5) * object.w, dy = (v - .5) * object.h
  const angle = object.angle || 0
  return objectPoint(object.x + dx * Math.cos(angle) - dy * Math.sin(angle),
    object.y + dx * Math.sin(angle) + dy * Math.cos(angle))
}

function objectGrip(object) {
  return objectAnchor(object, object.grip || [.5, .5])
}

function objectAtAnchor(object, anchor, point) {
  const from = objectAnchor(object, anchor)
  return { ...object, x: object.x + point.x - from.x, y: object.y + point.y - from.y }
}

function bathroomHandDepth(contact, grip, objects, valve) {
  const basin = objectPoint(bathroomMounts.spout.x, bathroomMounts.spout.y + 24)
  const near = (point, depth, radius) => bathroomDepth.actor
    - (bathroomDepth.actor - depth) * objectEase(1 - objectDistance(contact, point) / radius)
  if (grip === 'tap') return near(bathroomTap(valve).grip, bathroomDepth.tap, 64)
  const item = objects[grip]
  const sink = near(basin, bathroomDepth.basin, 53)
  return item?.depth === undefined ? sink : Math.min(sink, near(objectGrip(item), item.depth, 59))
}

function roomWashclothMesh(pose, motion, at, wet = 0) {
  const [u, v] = pose.grip
  const grip = objectGrip(pose)
  const rows = [0, v, .41, .69, 1], columns = [0, u, .54, 1]
  const bend = row => motion * ((pose.angle || 0) * (.82 - .66 * row)
    + .21 * (1 - .45 * wet) * Math.sin(at / 216 - row * 6))
  const step = (from, to) => {
    const angle = bend((from + to) / 2)
    const travel = (to - from) * pose.h
    return objectPoint(Math.sin(angle) * travel, Math.cos(angle) * travel)
  }
  const top = step(v, 0)
  const centers = [objectPoint(grip.x + top.x, grip.y + top.y), grip]
  for (let i = 2; i < rows.length; i++) {
    const previous = centers.at(-1)
    const next = step(rows[i - 1], rows[i])
    centers.push(objectPoint(previous.x + next.x, previous.y + next.y))
  }
  const vertices = rows.map((row, i) => {
    const center = centers[i], angle = bend(row)
    const gather = 1 - .38 * motion * Math.max(0, 1 - Math.abs(row - v) * 1.5) ** 2
    // Draw the hem into the pinch and let it open back out below the fingers.
    const pinch = 1 - .84 * motion * (1 - objectEase((row - v) / (.69 - v)))
    return columns.map(column => {
      const across = (column - u) * (column < u ? pinch : 1)
      const fold = Math.sin(column * 12 - row * 4 + at / 260)
      const length = across * pose.w * gather
      return objectPoint(center.x + Math.cos(angle) * length,
        center.y - Math.sin(angle) * length + across * fold * motion * 5)
    })
  })
  return { columns, rows, vertices }
}

function handProp(name, hand, angle = 0, scale = 1) {
  return { name, hand, angle, scale }
}

const gripProfiles = {
  toothbrush:'pinch', pen:'pinch', paper:'pinch', tea:'pinch', chopsticks:'pinch',
  rinseCup:'hook', deskCup:'hook', kettle:'hook', door:'hook', tap:'pinch',
  towel:'cloth', quilt:'cloth',
}
const grippedNames = {
  toothbrush:'牙刷', rinseCup:'牙杯', towel:'毛巾', pen:'笔', paper:'纸',
  deskCup:'水杯', kettle:'水壶', book:'书', phone:'手机',
}

function gripHand(name, curl, stage = 'hold') {
  return { name, curl: objectClamp(curl), stage, profile: gripProfiles[name] || 'palm' }
}

function handsForProps(state, aboutToReach) {
  const grips = Object.fromEntries((state.held || []).map(item=>[item.hand,gripHand(item.name,1)]))
  for(const held of aboutToReach || []) {
    if(!grips[held.hand]) grips[held.hand]=gripHand(held.name,0,'reach')
  }
  return {...state,grips:{...grips,...state.grips}}
}

function gripChange(previous,next) {
  if(!previous) return null
  const entering=(next.held||[]).find(item=>!(previous.held||[]).some(old=>old.name===item.name))
  if(entering) return {item:entering,pickup:true}
  const leaving=(previous.held||[]).find(item=>!(next.held||[]).some(newItem=>newItem.name===item.name))
  return leaving ? {item:leaving,pickup:false} : null
}

function graspBeat(previous,next,change,progress) {
  const {item,pickup}=change
  const amount=objectEase(progress)
  const pose=pickup ? next : previous
  const held=pickup ? progress>=.98 ? next.held : previous.held
    : progress>=.55 ? next.held : previous.held
  const intent=pickup?'grasp':'release'
  return handsForProps({
    ...pose, held, finished:false,
    id:intent+'-'+item.name, label:(pickup?'收拢手指，握住':'放稳后松开')+(grippedNames[item.name]||'物件'),
    grips:{...pose.grips,[item.hand]:gripHand(item.name,pickup?amount:1-amount,intent)},
  })
}

function roomObjectTimeline(rows, elapsed) {
  let at = Math.max(0, elapsed)
  let previous
  for (let index = 0; index < rows.length; index++) {
    const [ms, action] = rows[index]
    const first=action(0,0)
    const change=gripChange(previous,first)
    if(change) {
      const beat=change.pickup?250:230
      if(at<beat) return graspBeat(previous,first,change,at/beat)
      at-=beat
    }
    if (at < ms || index === rows.length - 1) {
      const state=action(objectClamp(at/ms),Math.min(at,ms))
      const target=rows[index+1]?.[1](0,0)
      return handsForProps(state,at>ms*.40?target?.held:null)
    }
    at -= ms
    previous=action(1,ms)
  }
}

const bathroomPostures = {
  upright: { hip: 0, spine: 0, head: 0, knee: .055 },
  look: { hip: .035, spine: .065, head: .18, knee: .065 },
  brush: { hip: .095, spine: .10, head: .08, knee: .085 },
  tap: { hip: .19, spine: .12, head: .15, knee: .115 },
  basin: { hip: .27, spine: .16, head: .15, knee: .155 },
  cup: { hip: .105, spine: .09, head: -.11, knee: .075 },
  bow: { hip: .40, spine: .255, head: .13, knee: .23 },
}

function bathroomAction(elapsed, objects = bathroomSet) {
  const basin = bathroomMounts
  const station = basin.station
  const brushItem = objects.toothbrush, cupItem = objects.rinseCup
  const brush = objectGrip(brushItem), cup = objectGrip(cupItem), towel = objectGrip(objects.towel)
  const rest = (foot, hand) => objectPoint(foot.x + (hand === 'left' ? -42 : 42), foot.y - 149)
  const restL = rest(station, 'left'), restR = rest(station, 'right')
  const brushTurn = 1.43, brushDown = 1.08, towelWashTurn = .71
  const brushAside = objectPoint(station.x - 45, station.y - 172)
  const wetBrush = objectPoint(basin.spout.x - 38, basin.spout.y + 21)
  const cupGripAt = (point, anchor, angle = 0) => objectGrip(objectAtAnchor({ ...cupItem, angle }, anchor, point))
  const fillCup = cupGripAt(objectPoint(basin.spout.x, basin.spout.y + 18), cupItem.opening)
  const towelInBasin = objectPoint(basin.spout.x - 46, basin.sink.y - 5)
  const towelUnderTap = objectPoint(basin.spout.x - 24, basin.sink.y - 19)
  const rack = objectPoint(1070, 850), restRack = rest(rack, 'left')
  const move = (a, b, t) => objectBlend(a, b, objectEase(t))
  const tilt = (from, to, t) => {
    const start = bathroomPostures[from], end = bathroomPostures[to]
    const rising = end.hip < start.hip
    const blend = (joint, phase) => start[joint] + (end[joint] - start[joint]) * objectEase(phase)
    return {
      hip: blend('hip', rising ? t / .86 : (t - .12) / .88),
      spine: blend('spine', rising ? (t - .10) / .90 : t / .93),
      head: blend('head', rising ? (t - .16) / .84 : t / .76),
      knee: blend('knee', rising ? (t - .08) / .92 : t / .88),
    }
  }
  const valveAt = t => objectEase((t - .72) / .28)
  const lips = (rig, x = 0, y = 0) => objectPoint(rig.mouth.x + x, rig.mouth.y + y)
  const brushAtFace = (rig, x = 0, y = 0) => objectGrip(objectAtAnchor(
    { ...brushItem, angle: brushTurn }, [.49, .14], lips(rig, x, y)))
  const sipAngle = -.28
  const cupAtFace = (rig, angle = sipAngle) => cupGripAt(lips(rig, -1, 2), cupItem.rim, angle)
  const towelLow = objectPoint(station.x - 58, station.y - 159)
  const cupLow = objectPoint(station.x + 64, station.y - 174)
  const aboveCup = objectPoint(cup.x, cup.y - 22)
  const stage = (id, label, point, posture, left, right, held = [], extras = {}) => {
    const state = { id, label, point, posture, rear: true, held, valve: 0, ...extras }
    const leftSocket = typeof left === 'function', rightSocket = typeof right === 'function'
    const rig = leftSocket || rightSocket ? roomActorPose(state, 0) : null
    return { ...state, water: state.valve > .05,
      left: leftSocket ? left(rig) : left, right: rightSocket ? right(rig) : right }
  }
  return roomObjectTimeline([
    [850, t => stage('reach-brush', '低头，伸手拿洗漱台上的牙刷', station,
      tilt('upright', 'look', t), move(restL, brush, t), restR)],
    [590, t => stage('lift-brush', '从牙刷筒里拿起牙刷', station,
      tilt('look', 'brush', t), rig => move(brush, brushAtFace(rig), t), restR,
      [handProp('toothbrush', 'left', brushTurn * objectEase(t))])],
    [10_800, (_, ms) => stage('brush', '刷牙', station, bathroomPostures.brush,
      rig => brushAtFace(rig, 4 * Math.sin(ms * Math.PI / 250), Math.sin(ms * Math.PI / 125)), restR,
      [handProp('toothbrush', 'left', brushTurn)])],
    [970, t => stage('open-faucet', '低头伸手，捏住开关拨开水龙头', station,
      tilt('brush', 'tap', t / .74), rig => move(brushAtFace(rig), brushAside, t / .62),
      move(restR, bathroomTap(valveAt(t)).grip, t / .56),
      [handProp('toothbrush', 'left', brushTurn + (brushDown - brushTurn) * objectEase(t))],
      { valve: valveAt(t), grips: { right: gripHand('tap', objectEase((t - .54) / .18), t < .54 ? 'reach' : 'grasp') } })],
    [1050, t => stage('take-cup', '冲洗牙刷，伸手取牙杯', station,
      tilt('tap', 'look', t), move(brushAside,
        objectPoint(wetBrush.x - 12 * objectEase(t), wetBrush.y + 5 * Math.sin(t * Math.PI * 2)), t / .54),
      move(bathroomTap(1).grip, cup, t), [handProp('toothbrush', 'left', brushDown)], { valve: 1 })],
    [1300, t => {
      const approach = t / .72
      return stage('fill-cup', '屈身把牙杯放到水流下接水', station,
        tilt('look', 'basin', approach), move(objectPoint(wetBrush.x - 12, wetBrush.y), wetBrush, approach),
        move(cup, fillCup, approach), [handProp('toothbrush', 'left', brushDown), handProp('rinseCup', 'right')],
        { valve: 1, filled: objectEase((t - .72) / .28), catchWater: t >= .72 })
    }],
    [900, t => stage('return-brush', '把冲净的牙刷放回牙刷筒', station,
      tilt('basin', 'tap', t), move(wetBrush, brush, t), fillCup,
      [handProp('toothbrush', 'left', brushDown * (1 - objectEase(t))), handProp('rinseCup', 'right')],
      { valve: 1, filled: 1, catchWater: true })],
    [840, t => {
      const angle = sipAngle * objectEase((t - .30) / .49)
      return stage('drink-rinse', '举牙杯含水', station,
        tilt('tap', 'cup', t / .83), move(brush, restL, t),
        rig => move(fillCup, cupAtFace(rig, angle), t / .79), [handProp('rinseCup', 'right', angle)],
        { valve: 1, filled: 1 - objectEase((t - .79) / .21) })
    }],
    [1300, t => stage('rinse', '含水漱口，放低牙杯', station,
      tilt('cup', 'look', t), restL, rig => move(cupAtFace(rig), cupLow, t),
      [handProp('rinseCup', 'right', sipAngle * (1 - objectEase(t)))], { valve: 1 })],
    [960, t => {
      const posture = t < .50 ? tilt('look', 'bow', t * 2) : tilt('bow', 'tap', (t - .65) / .35)
      return stage('spit', '屈髋俯身，把漱口水吐进洗手盆', station, posture, restL, cupLow,
        [handProp('rinseCup', 'right')], { valve: 1, spit: Math.max(0, 1 - Math.abs(t - .59) / .17) })
    }],
    [1210, t => {
      const up = move(cupLow, objectPoint(cupLow.x, aboveCup.y), t / .38)
      const over = move(up, aboveCup, (t - .20) / .49)
      return stage('return-cup', '端稳牙杯，从上方放到台面', station,
        tilt('tap', 'look', t), restL, move(over, cup, (t - .69) / .31),
        [handProp('rinseCup', 'right')], { valve: 1 })
    }],
    [1940, t => {
      const walk = (t - .16) / .68, foot = move(station, rack, walk)
      return stage('reach-towel', '走到小毛巾架，伸手拿洗脸巾', foot, tilt('look', 'upright', t),
        move(rest(foot, 'left'), towel, (t - .74) / .26), move(cup, rest(foot, 'right'), t / .20), [],
        { valve: 1, gait: roomRigSteps(station, rack, walk), profile: t > .16 && t < .84, facing: 1 })
    }],
    [2090, t => {
      const phase = (t - .14) / .74, walk = objectEase(phase)
      const foot = objectBlend(rack, station, walk)
      const carry = objectPoint(foot.x - 54, foot.y - 171)
      const heldAt = move(move(towel, carry, t / .29), towelInBasin, (t - .78) / .22)
      return stage('take-towel', '取下洗脸巾，转身走回洗漱台', foot, tilt('upright', 'tap', walk),
        heldAt, rest(foot, 'right'), [handProp('towel', 'left', towelWashTurn * objectEase(t / .32))],
        { valve: 1, clothMotion: objectEase(t / .30), gait: roomRigSteps(rack, station, phase),
          profile: t > .14 && t < .88, facing: -1 })
    }],
    [1330, t => stage('wet-towel', '俯身，把洗脸巾在水流下打湿', station,
      tilt('tap', 'basin', t), move(towelInBasin, towelUnderTap, t), restR,
      [handProp('towel', 'left', towelWashTurn)], { valve: 1, wet: objectEase((t - .24) / .76),
        clothMotion: 1, catchWater: t > .24 })],
    [930, t => {
      const valve = 1 - valveAt(t)
      return stage('close-faucet', '低头关上水龙头', station, tilt('basin', 'tap', t),
        towelUnderTap, move(restR, bathroomTap(valve).grip, t / .54), [handProp('towel', 'left', towelWashTurn)],
        { wet: 1, valve, clothMotion: 1,
          grips: { right: gripHand('tap', objectEase((t - .54) / .18), t < .54 ? 'reach' : 'grasp') } })
    }],
    [2930, (t, ms) => {
      const lift = objectEase((t - .04) / .25), lower = objectEase((t - .72) / .28)
      const headPitch = (.34 + .018 * Math.sin(ms / 260)) * objectEase(t / .25)
        * (1 - objectEase((t - .79) / .21))
      const tiltCloth = .75 + Math.sin(ms / 270) * .18
      const angle = (towelWashTurn * (1 - lift) + tiltCloth * lift) * (1 - lower)
      return stage('wipe', '用湿洗脸巾擦过脸颊', station, tilt('tap', 'look', t / .35),
        rig => {
          const wipe = objectPoint(rig.cheek.x - 18 + Math.sin(ms / 235) * 9,
            rig.cheek.y + 1 + Math.sin(ms / 291) * 7)
          return objectBlend(objectBlend(towelUnderTap, wipe, lift), towelLow, lower)
        }, move(bathroomTap(0).grip, restR, t * 3),
        [handProp('towel', 'left', angle)], { wet: 1, clothMotion: 1 - lower * .35, headPitch })
    }],
    [2130, t => {
      const walk = (t - .13) / .63, foot = move(station, rack, walk)
      const carried = objectPoint(foot.x - 58, foot.y - 159)
      return stage('hang-towel', '走回小毛巾架，把洗脸巾挂回原处', foot, tilt('look', 'upright', t),
        move(carried, towel, (t - .70) / .30), rest(foot, 'right'),
        [handProp('towel', 'left', .48 * Math.sin(t * Math.PI))],
        { wet: 1, clothMotion: .65 * (1 - objectEase((t - .68) / .32)),
          gait: roomRigSteps(station, rack, walk), profile: t > .13 && t < .76, facing: 1 })
    }],
    [800, t => stage('wash-done', '洗漱完毕，物品已归位', rack, bathroomPostures.upright,
      move(towel, restRack, t), rest(rack, 'right'), [], { wet: 1, finished: t >= 1 })],
  ], elapsed)
}

function roomRigSteps(from, to, time) {
  const origin = objectEase(time)
  const dx = to.x - from.x, dy = to.y - from.y
  const count = Math.max(2, Math.ceil(Math.hypot(dx, dy) / 70) + 1)
  const cycle = origin * count
  const step = Math.min(count - 1, Math.floor(cycle))
  const phase = cycle - step
  const support = Math.min(1, (step + .55) / count)
  const swing = Math.max(0, (step - .45) / count)
  const landing = Math.min(1, (step + 1.55) / count)
  const soften = objectEase(Math.min(cycle, count - cycle) * 2.5)
  const foot = (position, lift, pitch) => {
    const offset = (position - origin) * soften
    return { x: dx * offset, y: dy * offset - lift * soften, groundY: dy * offset, pitch: pitch * soften }
  }
  const planted = foot(support, 0, 0)
  const moving = foot(swing + (landing - swing) * objectEase(phase),
    14 * Math.sin(phase * Math.PI), .17 * Math.sign(dx) * Math.sin(phase * 2 * Math.PI))
  return step % 2 ? [moving, planted] : [planted, moving]
}

const deskSeat = {
  base: objectPoint(862, 842), arrival: objectPoint(1098, 862),
  left: objectPoint(858, 623), right: objectPoint(971, 637), mouth: objectPoint(949, 594),
}

function deskActivity(kind, elapsed, objects = deskSet, noodle = null) {
  if (noodle || kind === 'eat_meal' || kind === 'cook') return deskMeal(elapsed, objects, noodle)
  const leftIdle = deskSeat.left
  const rightIdle = deskSeat.right
  const path = (a, b, t) => objectBlend(a, b, objectEase(t))
  const chairApproach = objectEase(elapsed/410)
  const chairGrasp = objectEase((elapsed-410)/220)
  const chairPull = objectEase((elapsed-630)/480)
  const settle = objectEase((elapsed-1110)/710)
  const chairShift = chairPull*28*(1-settle)
  const offset = objectPoint(objects.chair.x-deskSet.chair.x,objects.chair.y-deskSet.chair.y)
  const base = objectPoint(deskSeat.base.x+offset.x,deskSeat.base.y+offset.y)
  const arrival = objectPoint(deskSeat.arrival.x+offset.x,deskSeat.arrival.y+offset.y)
  const foot = objectBlend(arrival,base,settle)
  const chairGrip=objectPoint(objects.chairArm.x-24+chairShift,objects.chairArm.y-58)
  const approached=objectBlend(objectPoint(arrival.x-45,arrival.y-184),chairGrip,chairApproach)
  const rightRest = objectPoint(arrival.x + 43, arrival.y - 166)
  const ready = { point:foot,seat:settle,chairShift,left:objectBlend(approached,leftIdle,settle),
    right:objectBlend(rightRest,rightIdle,settle),held:[],
    label:elapsed<630?'张开手指，握住原有椅子的扶手':'拉开椅子，坐到书桌前',id:'desk-sit' }
  if (elapsed < 1820) return {...ready,grips:{left:gripHand('chair',chairGrasp*(1-settle),
    elapsed<410?'reach':elapsed<630?'grasp':elapsed>1500?'release':'hold')}}
  if (kind === 'seat') return {...ready,label:'坐在房间原有的椅子上',finished:true}
  const tick = elapsed - 1820
  const stage = (id, label, left, right, held = [], changes = {}) =>
    ({ ...ready, id, label, left, right, held, ...changes })
  if (kind === 'draft' || kind === 'craft' || kind === 'assemble_model') {
    const paper = objectGrip(objects.paper)
    const pen = objectGrip(objects.pen)
    const work = { ...objects.paper, x: objects.paper.x+40, y: objects.paper.y+11 }
    const steady = objectGrip(work)
    const writingAngle = -2.37
    const writingPose = t => {
      const row = Math.min(2, Math.floor(t * 3))
      const phase = t * 3 - row
      const travel = objectEase(phase / .82)
      const lift = objectEase((phase - .82) / .18)
      const nibX = work.x - 32 + 61 * (travel - lift)
      const nibY = work.y - 7 + 8 * (row + lift) - 5 * Math.sin(Math.PI * lift)
      return objectPoint(nibX + 20, nibY - 20)
    }
    return roomObjectTimeline([
      [650, t => stage('reach-paper', '伸手够桌上的纸', leftIdle,path(rightIdle, paper, t))],
      [540, t => stage('slide-paper', '捏住纸边，把纸移到面前', leftIdle,path(paper, steady, t),
        [handProp('paper','right')], { placed:{ paper:{...work,...path(objects.paper,work,t)} } })],
      [680, t => stage('take-pen', '拿起桌上的笔', path(leftIdle,pen,t),steady, [], {placed:{paper:work}})],
      [480, t => stage('start-writing', '笔尖落到原有纸面上', path(pen,writingPose(0),t),steady,
        [handProp('pen', 'left', -1.25 + objectEase(t) * (writingAngle + 1.25))], {placed:{paper:work}})],
      [7600, t => stage('writing', '在书桌上写字', writingPose(t), steady,
        [handProp('pen','left',writingAngle)], {ink:t,placed:{paper:work}})],
      [680, t => stage('return-pen', '把笔放回桌上', path(writingPose(1),pen,t),steady,
        [handProp('pen', 'left', writingAngle + (-1.25 - writingAngle) * objectEase(t))],
        {ink:1,placed:{paper:work}})],
      [240, t => stage('reach-paper-edge','伸手整理原有纸张',path(pen,leftIdle,t),steady,[],
        {ink:1,placed:{paper:work}})],
      [700, t => stage('organize-paper', '捏住纸边，把纸整理回原位', leftIdle,path(steady,paper,t),
        [handProp('paper','right')], {ink:1,placed:{paper:{...work,...path(work,objects.paper,t)}}})],
      [420, t => stage('writing-done','纸笔都已放回',leftIdle,path(paper,rightIdle,t),[],{ink:1,finished:t>=1})],
    ], tick)
  }
  if (['drink_water','drink_coffee','drink_tea','boil_water','brew_tea','brew_coffee','grind_coffee'].includes(kind)) {
    const kettle = objectGrip(objects.kettle)
    const cup = objectGrip(objects.deskCup)
    const pour = objectPoint(cup.x - 100, cup.y - 63)
    const drink = deskSeat.mouth
    return roomObjectTimeline([
      [730, t => stage('reach-kettle', '伸手拿书桌上的水壶', path(leftIdle, kettle, t), rightIdle)],
      [920, t => stage('lift-kettle', '提起原来的水壶', path(kettle, pour, t), rightIdle,
        [handProp('kettle', 'left', 0.34 * objectEase(t))])],
      [1250, t => stage('pour-water', '把水倒进桌上的杯子', pour, rightIdle,
        [handProp('kettle', 'left', 0.34 + 0.38 * Math.sin(t * Math.PI))], { pour: true, filled: t })],
      [920, t => stage('return-kettle', '将水壶放回原位', path(pour, kettle, t), rightIdle,
        [handProp('kettle','left',0.34 * (1 - objectEase(t)))], { filled: 1 })],
      [680, t => stage('reach-desk-cup', '拿桌上的水杯', path(kettle, leftIdle, t), path(rightIdle, cup, t), [], { filled: 1 })],
      [740, t => stage('lift-desk-cup', '举杯喝水', leftIdle, path(cup, drink, t),
        [handProp('deskCup', 'right', -0.62 * objectEase(t))], { filled: 1 })],
      [940, t => stage('sip', '喝水', leftIdle, drink,
        [handProp('deskCup', 'right', -0.62 - 0.15 * Math.sin(Math.PI * t))], { filled: 1 - t })],
      [860, t => stage('return-desk-cup', '把杯子放回桌面的原位', leftIdle, path(drink, cup, t),
        [handProp('deskCup', 'right', -0.62 * (1 - objectEase(t)))])],
      [550, t => stage('drink-done', '杯壶都已归位', leftIdle, path(cup, rightIdle, t), [], { finished:t>=1 })],
    ], tick)
  }
  if (kind === 'read') {
    const book = objectGrip(objects.book)
    const reading = objectPoint(833, 552)
    return roomObjectTimeline([
      [780, t => stage('reach-book', '伸手拿桌上的书', path(leftIdle, book, t), rightIdle)],
      [870, t => stage('lift-book', '拿起书', path(book, reading, t), rightIdle,
        [handProp('book', 'left', 0.65 * objectEase(t))])],
      [7900, (t, ms) => stage('read-book', '看书', reading,
        objectPoint(reading.x + 38 + Math.sin(ms / 460) * 10, reading.y + 12),
        [handProp('book', 'left', 0.65 + Math.sin(ms / 650) * 0.05)])],
      [900, t => stage('return-book', '把书放回桌面', path(reading, book, t), rightIdle,
        [handProp('book', 'left', 0.65 * (1 - objectEase(t)))])],
      [700, t => stage('read-done', '书已放回原处', path(book, leftIdle, t), rightIdle, [], {finished:t>=1})],
    ], tick)
  }
  return stage('desk-computer', '在原有书桌上使用电脑',
    objectPoint(853 + Math.sin(tick / 99) * 13, 519 + Math.sin(tick / 81) * 4),
    objectPoint(936 + Math.sin(tick / 187) * 6, 508))
}

function deskMeal(elapsed, objects, noodle) {
  const point = objectPoint(755, 897)
  const left = objectPoint(713, 729)
  const right = objectPoint(788, 729)
  const key = noodle?.key || 'eat'
  const phaseAge = noodle?.age ?? elapsed
  const progress = key === 'eat' ? (phaseAge % 2250) / 2250 : objectClamp(phaseAge / 1750)
  const reach = objectEase(progress / .19)
  const pass = objectEase((progress - .33) / .30)
  const returnHome = objectEase((progress - .65) / .17)
  const leave = objectEase((progress - .88) / .12)
  const work = { ...objects.bowl, x: 766, y: 626 }
  const coverAtBowl = { ...objects.cover, x: work.x, y: work.y - 20 }
  const picked = progress >= .33 && progress < .84
  const pack = noodle?.product
  const placed = {}
  if (key !== 'bowl' || progress >= .84) placed.bowl = work
  if (key === 'cover' && progress >= .84 || key === 'uncover' && progress < .33) placed.cover = coverAtBowl
  const state = {
    id: 'meal-' + key, label: noodle?.label || '用房间里的碗筷吃饭', point, left, right, held: [],
    recipe: pack, meal: key, placed,
    cake: key === 'cake' ? pass : ['water','cover','uncover','drain','season','eat'].includes(key) ? 1 : 0,
    soup: ['eat','cover','uncover'].includes(key) && !pack?.drain,
  }
  const grabbed = {
    bowl:'bowl', tear:'noodles', cake:'noodles', season:'tea', water:'kettle',
    cover:'cover', uncover:'cover', eat:'chopsticks', drain:'bowl', discard:'noodles',
  }[key]
  if (!grabbed) return state

  const home = objectGrip(key === 'drain' ? work : key === 'uncover' ? coverAtBowl : objects[grabbed])
  const target = {
    bowl: objectGrip(work),
    water: objectPoint(work.x - 94, work.y - 65),
    cover: objectGrip(coverAtBowl),
    uncover: objectGrip(objects.cover),
    drain: objectPoint(objects.catchBowl.x + 54, objects.catchBowl.y - 64),
    eat: objectPoint(705, 594),
    discard: objectPoint(objects.bin.x, 727),
  }[key] || objectPoint(work.x - 25, work.y - 48)
  const stay = ['bowl','cover','uncover','discard'].includes(key)
  const use = objectBlend(home,target,pass)
  const settle = stay ? use : objectBlend(use,home,returnHome)
  const hand = progress < .33 ? objectBlend(left,home,reach) : objectBlend(settle,left,leave)
  const tilt = (key === 'drain' ? .61 : key === 'water' ? .36 : 0) * pass * (1 - returnHome)
  const curl = objectEase((progress - .19) / .14) * (1 - objectEase((progress - .82) / .08))
  if (key === 'discard' && progress >= .84) {
    const fall = objectClamp((progress - .84) / .13) ** 2
    placed.noodles = { ...objects.noodles, ...objectBlend(target, objectPoint(objects.bin.x, objects.bin.y-35),fall),
      angle: fall * .43 }
    state.throwAway = fall >= 1
  }
  return {
    ...state, left: hand, held: picked ? [handProp(grabbed,'left',tilt)] : [],
    pour: key === 'water' && picked && pass > .74 && returnHome < .25,
    drain: key === 'drain' && picked && pass > .74 && returnHome < .25,
    grips:{ left:gripHand(grabbed,curl,progress<.19?'reach':progress<.33?'grasp':progress<.82?'hold':'release') },
  }
}

function dressingAction(elapsed) {
  const foot = objectPoint(789, 801)
  const p = Math.min(elapsed / 2050, 1)
  const left = p < 0.48 ? objectPoint(765, 589 - Math.sin(Math.PI * p / 0.48) * 24)
    : objectPoint(761 + Math.sin(Math.PI * (p - 0.48) / 0.52) * 20, 645)
  const right = p < 0.48 ? objectPoint(814, 586 - Math.sin(Math.PI * p / 0.48) * 21)
    : objectPoint(813 - Math.sin(Math.PI * (p - 0.48) / 0.52) * 28, 628)
  const closure = p < .48 ? Math.sin(p/.48*Math.PI) : Math.sin((p-.48)/.52*Math.PI)
  const grip = gripHand('quilt',closure,'grasp')
  return { id: 'dress', label: p < 0.48 ? '理好领口' : '整理袖口和下摆', point: foot, left, right,
    held: [], grips:{left:grip,right:grip} }
}

function bedsidePhone(elapsed, objects) {
  const point=objectPoint(522,776)
  const home=objectGrip(objects.phone)
  const rest=objectPoint(495,605)
  const near=objectPoint(517,560)
  const right=objectPoint(569,571)
  const blend=(a,b,t)=>objectBlend(a,b,objectEase(t))
  const pose=(id,label,left,held=[],finished=false)=>({id,label,point,seat:1,left,right,held,finished})
  return roomObjectTimeline([
    [870,t=>pose('reach-phone','伸手拿床头柜上的手机',blend(rest,home,t))],
    [840,t=>pose('lift-phone','拿起手机',blend(home,near,t),[handProp('phone','left',0.34*objectEase(t))])],
    [10500,(_,ms)=>pose('view-phone','在床边看手机',objectPoint(near.x+Math.sin(ms/220)*3,near.y),
      [handProp('phone','left',0.34)])],
    [940,t=>pose('return-phone','把手机放回床头柜',blend(near,home,t),[handProp('phone','left',0.34*(1-objectEase(t)))])],
    [580,t=>pose('phone-done','手机已放回',blend(home,rest,t),[],t>=1)],
  ],elapsed)
}

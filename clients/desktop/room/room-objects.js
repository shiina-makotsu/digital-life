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
  chair: { art: 'desk-chair', x: 1064, y: 625, w: 405, h: 569 },
  chairArm: { art: 'chair-arm', x: 1029, y: 687, w: 156, h: 153 },
  penPot: { art: 'pen-pot', x: 235, y: 565, w: 89, h: 119 },
  paper: { art: 'notes', x: 741, y: 587, w: 105, h: 30, angle: -.18, grip: [.86, .65] },
  pad: { art: 'notepad', x: 514, y: 685, w: 145, h: 43 },
  pen: { art: 'pencil', x: 802, y: 576, w: 16, h: 44, angle: 1.10, grip: [.38, .68], tip: [.14, .96] },
  book: { art: 'desk-book', x: 774, y: 585, w: 137, h: 56, grip: [.89, .53] },
  deskCup: { art: 'desk-mug', x: 884, y: 517, w: 73, h: 63, grip: [.89, .38], opening: [.35, .12], rim: [.64, .16] },
  glass: { art: 'desk-glass', x: 941, y: 453, w: 38, h: 44 },
  kettle: { art: 'kettle', x: 940, y: 480, w: 91, h: 69, flip:true, grip: [.84, .28], spout: [.025, .27] },
  bowl: { art: 'bowl', x: 720, y: 601, w: 105, h: 62, grip: [.89, .62], support: [.37, .67],
    opening: [.50, .31], lip: [.11, .29] },
  noodles: { art: 'packet', x: 681, y: 627, w: 57, h: 33, grip: [.80, .64] },
  chopsticks: { art: 'chopsticks', x: 821, y: 551, w: 85, h: 20, angle: -.28, grip: [.72, .50], tip: [.065, .50] },
  cover: { art: 'bowl-cover', x: 679, y: 636, w: 95, h: 37, angle:-.18, grip: [.57, .25] },
  catchBowl: { art: 'bowl', x: 672, y: 559, w: 73, h: 42, opening: [.50, .30] },
  tea: { art: 'tea', x: 713, y: 619, w: 33, h: 23, grip: [.68, .51] },
  noodleCake: { art: 'noodle-cake', x: 0, y: 0, w: 59, h: 36, grip: [.76,.42] },
  bin: { art: 'bin', x: 789, y: 871, w: 90, h: 112, opening: [.50, .22] },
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
  bin: { art: 'bin', x: 441, y: 827, w: 57, h: 67 },
  phone: { art: 'phone', x: 1097, y: 426, w: 30, h: 23 },
}
const bedsideSet = {
  phone: { art: 'phone', x: 704, y: 560, w: 54, h: 32, angle:-.21, grip: [.77, .65] },
}

const roomObjectSets = { full: wideSet, bed: bedsideSet, desk: deskSet, washroom: bathroomSet }
const roomFixtureActions = new Set([
  'draft', 'read', 'write_diary', 'read_diary', 'craft', 'assemble_model', 'use_computer', 'game', 'maintain_server',
  'drink_water', 'drink_tea', 'drink_coffee', 'drink_milk', 'boil_water', 'brew_tea', 'brew_coffee', 'grind_coffee',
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
  toothbrush:'pinch', pen:'pinch', paper:'pinch', tea:'pinch', chopsticks:'pinch', noodles:'pinch',
  noodleCake:'pinch', packetSeam:'pinch', sachetSeam:'pinch', cover:'pinch',
  rinseCup:'hook', deskCup:'hook', kettle:'hook', door:'hook', chair:'hook', tap:'pinch',
  towel:'cloth', quilt:'cloth', button:'pinch', 'shirt-cuff':'cloth',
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
    const state = { id, label, point, posture, camera: 'washroom', rear: true, held, valve: 0, ...extras }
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
      const {point:foot,walk} = roomFixtureWalk(station,rack,(t-.16)/.68,'washroom')
      return stage('reach-towel', '走到小毛巾架，伸手拿洗脸巾', foot, tilt('look', 'upright', t),
        move(rest(foot, 'left'), towel, (t - .84) / .16), move(cup, rest(foot, 'right'), t / .20), [],
        { valve:1, walk, facing:1 })
    }],
    [2090, t => {
      const phase = (t - .18) / .66
      const {point:foot,walk} = roomFixtureWalk(rack,station,phase,'washroom')
      const carry = objectPoint(foot.x - 54, foot.y - 171)
      const heldAt = move(move(towel, carry, t / .25), towelInBasin, (t - .84) / .16)
      return stage('take-towel', '取下洗脸巾，转身走回洗漱台', foot, tilt('upright', 'tap', objectEase(phase)),
        heldAt, rest(foot, 'right'), [handProp('towel', 'left', towelWashTurn * objectEase(t / .32))],
        { valve:1, clothMotion:objectEase(t / .30), walk, facing:-1 })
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
      const {point:foot,walk} = roomFixtureWalk(station,rack,(t-.13)/.63,'washroom')
      const carried = objectPoint(foot.x - 58, foot.y - 159)
      return stage('hang-towel', '走回小毛巾架，把洗脸巾挂回原处', foot, tilt('look', 'upright', t),
        move(carried, towel, (t - .76) / .24), rest(foot, 'right'),
        [handProp('towel', 'left', .48 * Math.sin(t * Math.PI))],
        { wet:1, clothMotion:.65*(1-objectEase((t-.68)/.32)), walk, facing:1 })
    }],
    [800, t => stage('wash-done', '洗漱完毕，物品已归位', rack, bathroomPostures.upright,
      move(towel, restRack, t), rest(rack, 'right'), [], { wet: 1, finished: t >= 1 })],
  ], elapsed)
}

function roomFloorPercent({x,y}) {
  const {width,height} = objectSceneSize
  return objectPoint(x/width*100,y/height*100)
}

function roomWalkPlanOnPlate(from, waypoints, camera) {
  const {width,height} = objectSceneSize
  return planRoomWalk(roomFloorPercent(from),waypoints.map(roomFloorPercent),height/width,camera)
}

function roomFixtureWalk(from,to,phase,camera) {
  if (phase<=0) return { point:from }
  if (phase>=1) return { point:to }
  const plan = roomWalkPlanOnPlate(from,[to],camera)
  const uprightFeet = point => [-26,26].map(offset=>roomFloorPercent(
    objectPoint(point.x+offset*roomScaleAt(camera,point.y,point.x),point.y)))
  const sample = sampleRoomWalk(plan,phase*plan.steps*roomStepDuration,Math.sign(to.x-from.x)||1,0,
    {start:uprightFeet(from),end:uprightFeet(to)})
  return sample ? roomWalkActor(sample) : { point:to }
}

function bathroomDoorAction(foot, opening, age, feet) {
  const moved=objectEase((age-.40)/.46)
  const open=opening ? moved : 1-moved
  const reach=objectEase(age/.24)*(1-objectEase((age-.92)/.08))
  const latch=objectEase((age-.24)/.16)*(1-objectEase((age-.86)/.12))
  const stage=age<.24 ? 'reach' : age<.40 ? 'grasp' : age<.86 ? 'hold' : 'release'
  const scale=roomScaleAt('washroom',foot.y,foot.x)
  const lowered=objectPoint(foot.x+31*scale,foot.y-198*scale)
  return {id:opening?'open-door':'close-door',label:opening?'握住门把手，开门':'穿过门口，回手关门',
    point:objectPoint(foot.x,foot.y-271*scale),floorY:foot.y,
    soles:feet||[objectPoint(foot.x-12*scale,foot.y-10*scale),objectPoint(foot.x+12*scale,foot.y+10*scale)],
    profile:true,facing:1,camera:'washroom',
    posture:{hip:.035+.055*reach,spine:.025+.06*reach,head:-.045*reach},held:[],
    left:objectPoint(foot.x-17*scale,foot.y-200*scale),
    right:objectBlend(lowered,roomDoorHandle(open,latch),reach),
    door:{open,latch,active:true},grips:{right:gripHand('door',latch,stage)}}
}

// Register the hip and foot contacts to the cushion and the floor in front of it.
const deskSeat = {
  anchor:[.355,.596], hipPad:27, floor:854,
  feet:[objectPoint(875,831),objectPoint(909,880)], shinDepth:[30,70],
}
const deskWalkDuration = 2850
const deskSitDuration = 2010
const deskApproachDuration = deskWalkDuration + deskSitDuration
const deskSeatContactAt = 1020

function deskChairLoad(age) {
  if (age <= 0) return { column:0, cushion:0 }
  const peak = objectEase(age / 122)
  const rebound = objectEase((age - 122) / 198)
  return { column:2.8*peak - 1.5*rebound, cushion:9*peak - 5.1*rebound }
}

function deskChairPoint(chair,u,v,load) {
  const at = objectAnchor(chair,[u,v])
  const [seatU,seatV]=deskSeat.anchor
  const support = 1 - objectEase((v - .73) / .18)
  const cushion = (1 - objectEase(Math.abs(u - seatU) / .37)) * (1 - objectEase(Math.abs(v - seatV) / .081))
  return objectPoint(at.x,at.y + load.column*support + load.cushion*cushion)
}

function deskSeatPose(objects, amount = 1, loadAge = amount === 1 ? Infinity : 0) {
  const dx = objects.chair.x - deskSet.chair.x, dy = objects.chair.y - deskSet.chair.y
  const offset = point => objectPoint(point.x + dx, point.y + dy)
  const soles = deskSeat.feet.map(offset)
  const feetFloor = soles[1].y
  const floorY = feetFloor + (deskSeat.floor + dy - feetFloor) * amount
  const scale = roomScaleAt('desk',floorY)
  const standing = objectPoint(soles[1].x - 10, feetFloor - 271 * roomScaleAt('desk',feetFloor))
  const soleDepth = soles.map((foot,i) => {
    const standingDepth = (foot.y - feetFloor) * .72 / (roomFloorDepth * scale)
    return standingDepth * (1 - amount) + deskSeat.shinDepth[i] * amount
  })
  const chairLoad = deskChairLoad(loadAge)
  const seat = deskChairPoint(objects.chair,...deskSeat.anchor,chairLoad)
  const hip = objectPoint(seat.x,seat.y - deskSeat.hipPad * scale)
  const rearShift = objectEase(amount * 1.16)
  const point = objectPoint(standing.x + (hip.x - standing.x)*rearShift,
    standing.y + (hip.y - standing.y)*amount)
  const lean = objectEase(amount / .36) * (1 - objectEase(loadAge / 280))
  const fromWalk = 1 - objectEase(amount / .38)
  return { point, soles, soleDepth, floorY, seat:amount, chairLoad, profile:true, facing:-1, camera:'desk',
    posture:{ hip:.09 + .22*lean + .17*fromWalk, spine:.045 + .15*lean + .07*fromWalk,
      head:-.12*lean - .17*fromWalk },
    left:objectPoint(point.x - 66 - 23*amount, point.y + (57 - 24*amount)*scale),
    right:objectPoint(point.x - 41 - 53*amount, point.y + (58 - 33*amount)*scale), held:[] }
}

function deskApproach(elapsed, objects) {
  const sit = elapsed - deskWalkDuration
  if (sit >= 0) {
    const loadAge = sit - deskSeatContactAt
    const pose = deskSeatPose(objects,objectEase((sit-135)/(deskSeatContactAt-135)),loadAge)
    const rest = objectAnchor(objects.chairArm,[.185,.057])
    const support = objectPoint(rest.x,rest.y+pose.chairLoad.column)
    const reach = objectEase(sit / 390) * (1 - objectEase((sit - 1080) / 260))
    const label = loadAge < 0 ? '双脚踩稳，屈髋屈膝坐下' : '重心落到坐垫，椅面回弹'
    return { ...pose, id:'desk-sit', label,
      left:objectBlend(pose.left,support,reach),grips:{left:gripHand('chair',reach,reach>.96?'hold':'reach')} }
  }
  const standing = deskSeatPose(objects,0)
  const floor = objectPoint(standing.point.x,standing.floorY)
  const start = objectPoint(1288,916)
  // Pass in front of the middle caster before turning into the opening
  // between the two wheels. Short steps keep both planted shoes in the aisle.
  const plan = roomWalkPlanOnPlate(start,[objectPoint(floor.x+39,929),objectPoint(floor.x+10,909),floor],'desk')
  plan.steps = Math.max(5,plan.steps)
  const travel = Math.min(deskWalkDuration-340,Math.max(2440,plan.steps*roomStepDuration*1.18))
  if (elapsed>=travel) return {...standing,id:'room-walk',label:'收步，站稳后准备坐下',relaxedArms:true}
  const sample = sampleRoomWalk(plan,Math.max(0,elapsed)*plan.steps*roomStepDuration/travel,-1,0,
    { end:standing.soles.map(roomFloorPercent), facing:-1 })
  const walking=roomWalkActor(sample)
  return {...walking,walk:{...walking.walk,rest:standing},camera:'desk',label:'从过道走到椅子前',held:[]}
}

function gripAt(item, feature, point, angle = item.angle || 0) {
  return objectGrip(objectAtAnchor({ ...item, angle }, feature, point))
}

const deskWritingLine = { start:.32, width:.48, top:.33, spacing:.18 }

function writingTip(paper, progress) {
  const line = Math.min(2, Math.floor(progress * 3))
  const phase = progress * 3 - line
  const travel = objectEase(phase / .84), lift = objectEase((phase - .84) / .16)
  const {start,width,top,spacing}=deskWritingLine
  return objectAnchor(paper,[start + width * (travel - lift), top + (line + lift) * spacing - .08 * Math.sin(lift * Math.PI)])
}

function deskPourGrip(kettle, destination, angle, gap) {
  return gripAt(kettle,kettle.spout,objectPoint(destination.x + 5,destination.y - gap),angle)
}

function deskLean(seated, amount) {
  return { ...seated.posture, hip:seated.posture.hip + amount, spine:seated.posture.spine + .61*amount,
    head:seated.posture.head - .42*amount }
}

function deskActivity(kind, elapsed, objects = deskSet, noodle = null) {
  const eating = ['prepare_noodles','eat_noodles','eat_meal','cook'].includes(kind) || Boolean(noodle)
  if (elapsed < deskApproachDuration && kind !== 'eat_noodles') return deskApproach(elapsed, objects)
  const tick = Math.max(0, elapsed - deskApproachDuration)
  if (eating) {
    if (!noodle && kind === 'prepare_noodles') {
      const phases=['bowl','tear','cake','season','water','cover','uncover']
      const index=Math.min(phases.length-1,Math.floor(tick/3500))
      noodle={key:phases[index],age:tick-index*3500,product:defaultNoodleProduct}
    }
    return deskMeal(tick,objects,noodle?.key==='bowl'?{...noodle,age:Math.min(noodle.age,tick)}:noodle)
  }
  const ready = deskSeatPose(objects)
  const leftIdle = ready.left
  const rightIdle = ready.right
  const path = (a, b, t) => objectBlend(a, b, objectEase(t))
  if (kind === 'seat') return {...ready,id:'desk-seated',label:'坐在书桌前',finished:true}
  const stage = (id, label, left, right, held = [], changes = {}) =>
    ({ ...ready, id, label, left, right, held, ...changes })
  if (kind === 'draft' || kind === 'write_diary' || kind === 'craft' || kind === 'assemble_model') {
    const paper = objectGrip(objects.paper)
    const pen = objectGrip(objects.pen)
    const work = { ...objects.paper, x: objects.paper.x+20, y: objects.paper.y-10 }
    const steady = objectGrip(work)
    const writingAngle = .58
    const writingPose = t => gripAt(objects.pen, objects.pen.tip, writingTip(work,t), writingAngle)
    const posture=deskLean(ready,.23*objectEase(tick/700)*(1-objectEase((tick-13070)/380)))
    const write=(...args)=>({ ...stage(...args),posture })
    return roomObjectTimeline([
      [650, t => write('reach-paper', '伸手够桌上的纸', leftIdle,path(rightIdle, paper, t))],
      [540, t => write('slide-paper', '捏住纸边，把纸移到面前', leftIdle,path(paper, steady, t),
        [handProp('paper','right')], { placed:{ paper:{...work,...path(objects.paper,work,t)} } })],
      [680, t => write('take-pen', '拿起桌上的笔', path(leftIdle,pen,t),steady, [], {placed:{paper:work}})],
      [480, t => write('start-writing', '笔尖落到原有纸面上', path(pen,writingPose(0),t),steady,
        [handProp('pen', 'left', objects.pen.angle + objectEase(t) * (writingAngle - objects.pen.angle))], {placed:{paper:work}})],
      [7600, t => write('writing', '在书桌上写字', writingPose(t), steady,
        [handProp('pen','left',writingAngle)], {ink:t,placed:{paper:work}})],
      [680, t => write('return-pen', '把笔放回桌上', path(writingPose(1),pen,t),steady,
        [handProp('pen', 'left', writingAngle + (objects.pen.angle - writingAngle) * objectEase(t))],
        {ink:1,placed:{paper:work}})],
      [240, t => write('reach-paper-edge','伸手整理原有纸张',path(pen,leftIdle,t),steady,[],
        {ink:1,placed:{paper:work}})],
      [700, t => write('organize-paper', '捏住纸边，把纸整理回原位', leftIdle,path(steady,paper,t),
        [handProp('paper','right')], {ink:1,placed:{paper:{...work,...path(work,objects.paper,t)}}})],
      [420, t => write('writing-done','纸笔都已放回',leftIdle,path(paper,rightIdle,t),[],{ink:1,finished:t>=1})],
    ], tick)
  }
  if (['drink_water','drink_coffee','drink_tea','drink_milk','boil_water','brew_tea','brew_coffee','grind_coffee'].includes(kind)) {
    const kettle = objectGrip(objects.kettle)
    const cup = objectGrip(objects.deskCup)
    const opening = objectAnchor(objects.deskCup,objects.deskCup.opening)
    const pour = angle => deskPourGrip(objects.kettle, opening,angle,34)
    const posture=deskLean(ready,.14*objectEase(tick/580)*(1-objectEase((tick-4820)/1840)))
    const { mouth } = roomActorPose({...ready,posture},0)
    const drink = angle => gripAt(objects.deskCup,objects.deskCup.rim,objectPoint(mouth.x-2,mouth.y+2),angle)
    const fullTilt = -.67, sipTilt = .76
    const use=(...args)=>({ ...stage(...args),posture })
    return roomObjectTimeline([
      [730, t => use('reach-kettle', '伸手拿书桌上的水壶', path(leftIdle, kettle, t), rightIdle)],
      [920, t => use('lift-kettle', '提壶到杯口旁', path(kettle, pour(0), t), rightIdle,
        [handProp('kettle', 'left')])],
      [1250, t => {
        const angle = fullTilt * objectEase(t/.22) * (1-objectEase((t-.75)/.25))
        return use('pour-water', '把水倒进桌上的杯子', pour(angle), rightIdle,
          [handProp('kettle', 'left', angle)], { pour: angle < -.27, filled: objectEase((t-.12)/.78) })
      }],
      [920, t => use('return-kettle', '将水壶放回原位', path(pour(0), kettle, t), rightIdle,
        [handProp('kettle','left')], { filled: 1 })],
      [680, t => use('reach-desk-cup', '拿桌上的水杯', path(kettle, cup, t), rightIdle, [], { filled: 1 })],
      [740, t => use('lift-desk-cup', '举杯到嘴边', path(cup, drink(0), t), rightIdle,
        [handProp('deskCup', 'left')], { filled: 1 })],
      [940, t => {
        const angle = sipTilt * objectEase(t/.28) * (1-objectEase((t-.68)/.32))
        return use('sip', '喝水', drink(angle), rightIdle,[handProp('deskCup','left',angle)],{ filled:1-t })
      }],
      [860, t => use('return-desk-cup', '把杯子放回桌面', path(drink(0), cup, t), rightIdle,
        [handProp('deskCup', 'left')])],
      [550, t => use('drink-done', '杯壶都已归位', path(cup, leftIdle, t), rightIdle, [], { finished:t>=1 })],
    ], tick)
  }
  if (kind === 'read' || kind === 'read_diary') {
    const book = objectGrip(objects.book)
    const reading = objectPoint(931, 516)
    const posture=deskLean(ready,.47*objectEase(tick/750)*(1-objectEase((tick-10960)/580)))
    const read=(...args)=>({ ...stage(...args),posture })
    return roomObjectTimeline([
      [780, t => read('reach-book', '伸手拿桌上的书', path(leftIdle, book, t), rightIdle)],
      [870, t => read('lift-book', '拿起书', path(book, reading, t), rightIdle,
        [handProp('book', 'left', .65*objectEase(t))])],
      [7900, (t, ms) => read('read-book', '看书', reading,
        objectPoint(reading.x+38+Math.sin(ms/460)*10,reading.y+12),
        [handProp('book','left',.65+Math.sin(ms/650)*.05)])],
      [900, t => read('return-book','把书放回桌面',path(reading,book,t),rightIdle,
        [handProp('book','left',.65*(1-objectEase(t)))])],
      [700, t => read('read-done','书已放回原处',path(book,leftIdle,t),rightIdle,[],{finished:t>=1})],
    ],tick)
  }
  return stage('desk-computer', '在原有书桌上使用电脑',
    objectPoint(853 + Math.sin(tick / 99) * 13, 519 + Math.sin(tick / 81) * 4),
    objectPoint(936 + Math.sin(tick / 187) * 6, 508),[],
    {posture:deskLean(ready,.32*objectEase(tick/670))})
}

function roomBowlLid(bowl, lid, vent = 0) {
  const pivot = objectAnchor(bowl,[.90,.25])
  return objectAtAnchor({...lid,angle:(bowl.angle||0)+.08*vent},[.93,.81],pivot)
}

function deskMeal(elapsed, objects, noodle) {
  const key = noodle?.key || 'eat'
  const age = noodle?.age ?? elapsed
  const p = objectClamp(age / 2200)
  const ease = (start,end) => objectEase((p-start)/(end-start))
  const arc = (from,to,t,lift) => objectPoint(from.x+(to.x-from.x)*t,
    from.y+(to.y-from.y)*t-lift*Math.sin(t*Math.PI))
  const seated = deskSeatPose(objects)
  // The tray is in the open left-front area of the desk. The peripherals
  // are painted into the plate and occupy the back-right polygon.
  const work = { ...objects.bowl, x:objects.bowl.x+39, y:objects.bowl.y-16 }
  const pack = { ...objects.noodles, x:objects.noodles.x+9, y:objects.noodles.y-29, angle:.08 }
  const kettleScale = .78
  const mealKettle = {...objects.kettle,x:671,y:566,w:objects.kettle.w*kettleScale,h:objects.kettle.h*kettleScale}
  const recipe = noodle?.product
  const dry = Boolean(recipe?.drain)
  const food = { cake:0, water:0, cooked:false, sauce:0, covered:false }
  const placed = { bowl:work, noodles:pack, kettle:mealKettle,
    deskCup:{...objects.deskCup,x:505,y:591}, glass:{...objects.glass,x:559,y:535} }
  const state = { ...seated, id:'meal-'+key, label:noodle?.label || '在桌前用餐', meal:key, recipe,
    placed, food, lid:objects.cover, packageOpen:key !== 'bowl' && key !== 'tear', held:[], grips:{} }
  const lean={bowl:.40,tear:.64,cake:.55,season:.61,water:.62-.29*ease(.34,.58)*(1-ease(.77,.93)),
    cover:.63,vent:.38,drain:.51,uncover:.63,eat:.29,discard:.54}
  state.posture=deskLean(seated,(lean[key]||0)*ease(0,.24)*(key==='eat'?1:1-ease(.90,1)))
  const seatHand = { left:seated.left, right:seated.right }
  const use = (side,name,point,angle,hold,curl=1) => {
    state[side]=point
    if (hold) state.held.push(handProp(name,side,angle))
    state.grips[side]=gripHand(name,curl,hold ? 'hold' : p < .27 ? 'reach' : 'release')
  }
  const reach = ease(0,.25), move = ease(.31,.67), withdraw = ease(.84,1)
  const holding = p >= .27 && p < .83
  const curl = ease(.16,.27) * (1-ease(.76,.91))
  const carry = (name, home, goal, lift=24, angle=0, side='left') => {
    const from = objectGrip(home), to = objectGrip(goal)
    const hand = p < .27 ? objectBlend(seatHand[side],from,reach)
      : objectBlend(arc(from,to,move,lift),seatHand[side],withdraw)
    use(side,name,hand,(home.angle||0)*(1-move)+angle*move,holding,curl)
  }

  if (key === 'bowl') {
    if (p < .83) placed.bowl=objects.bowl
    carry('bowl',objects.bowl,work,25)
    const farRim = bowl => objectAnchor(bowl,bowl.support)
    state.right = p < .27 ? objectBlend(seated.right,farRim(objects.bowl),reach)
      : objectBlend(arc(farRim(objects.bowl),farRim(work),move,25),seated.right,withdraw)
    state.grips.right=gripHand('bowl',curl,holding?'hold':'reach')
  } else if (key === 'tear') {
    if (p < .83) placed.noodles=objects.noodles
    carry('noodles',objects.noodles,pack,20,.08)
    const seam = objectAnchor(pack,[.62,.20])
    const tear = ease(.55,.76)
    state.right = objectBlend(objectBlend(seated.right,seam,ease(.21,.54)),
      objectPoint(seam.x+18*tear,seam.y-30*tear),ease(.54,.62))
    state.right = objectBlend(state.right,seated.right,withdraw)
    state.packageOpen=tear
    state.tornStrip=tear > .12 && p < .93
    state.grips.right=gripHand('packetSeam',ease(.37,.52)*(1-withdraw),p<.54?'grasp':'hold')
  } else if (key === 'cake') {
    const item = objects.noodleCake
    const source = { ...item, x:pack.x, y:pack.y-16, angle:.18 }
    const up = { ...item, x:work.x, y:work.y-47, angle:-.10 }
    carry('noodleCake',source,up,38,-.10)
    if (p >= .13 && p < .27) placed.noodleCake=source
    const settle = ease(.83,.96)
    if (p >= .83 && settle < 1) {
      placed.noodleCake={ ...up, y:up.y+(work.y-12-up.y)*settle, angle:-.10+.06*settle }
    }
    food.cake=settle === 1 ? 1 : 0
    state.right=objectBlend(seated.right,objectAnchor(pack,[.78,.47]),reach*(1-withdraw))
    state.grips.right=gripHand('noodles',curl,holding?'hold':'reach')
  } else if (key === 'season') {
    const sachet = objects.tea
    const out = { ...sachet, x:work.x-25, y:work.y-54, angle:.88 }
    carry('tea',sachet,out,22,.88)
    const tear = ease(.34,.53), fall = ease(.60,.79)
    state.right=objectBlend(seated.right,objectPoint(out.x-16-22*tear,out.y-3-14*tear),ease(.19,.34)*(1-ease(.60,.82)))
    state.grips.right=gripHand('sachetSeam',curl,holding?'hold':'reach')
    state.sachetOpen=tear
    state.seasoning=fall
    food.cake=1
    food.cooked=dry
    food.sauce=fall
    if (dry) state.wasteWater=1
    if (p >= .83) placed.tea={ ...sachet, x:sachet.x-22, y:sachet.y+12, angle:.42 }
  } else if (key === 'water') {
    const kettle = mealKettle
    const to = objectAnchor(work,work.opening)
    const tilt = -.67 * ease(.49,.66) * (1-ease(.76,.90))
    const pourGrip = deskPourGrip(kettle,to,tilt,36)
    const go = ease(.27,.57)*(1-ease(.78,.96))
    placed.noodles=objects.noodles
    use('left','kettle',p<.27?objectBlend(seated.left,objectGrip(kettle),reach)
      : arc(objectGrip(kettle),pourGrip,go,9),tilt,p>=.27&&p<.96,curl)
    if (state.held.length) state.held[0].scale=kettleScale
    state.pour=p>=.59&&p<.81
    food.cake=1
    food.water=ease(.59,.81)
    food.sauce=dry?0:.8
  } else if (key === 'cover' || key === 'uncover') {
    const uncover = key === 'uncover'
    const lid=roomBowlLid(work,objects.cover,uncover&&dry?1:0)
    carry('cover',uncover?lid:objects.cover,uncover?objects.cover:lid,43,uncover?0:lid.angle,'right')
    food.covered=uncover?p<.27:p>=.83
    state.vent=uncover&&dry&&food.covered?1:0
    food.cake=1
    food.water=uncover&&dry?0:1
    state.wasteWater=uncover&&dry?1:0
    food.cooked=uncover
    food.sauce=dry?0:.8
  } else if (key === 'vent') {
    state.vent=ease(.33,.55)
    const lid=roomBowlLid(work,objects.cover,state.vent)
    const hand=objectAnchor(lid,[.24,.72])
    use('left','cover',objectBlend(seated.left,hand,reach*(1-withdraw)),0,false,curl)
    food.covered=true
    food.cake=1
    food.water=1
    food.cooked=true
  } else if (key === 'drain') {
    const target = objectAnchor(objects.catchBowl,objects.catchBowl.opening)
    const lift = ease(.27,.45)*(1-ease(.78,.93))
    const tilt = -.68*ease(.44,.61)*(1-ease(.76,.90))
    const atCatch = objectAtAnchor({ ...work, angle:tilt },work.lip,objectPoint(target.x+5,target.y-56))
    const moving = { ...work,...arc(work,atCatch,lift,12),angle:tilt }
    const lid=roomBowlLid(moving,objects.cover,1)
    const held = p>=.27&&p<.93
    const hand = (point,side) => p<.27?objectBlend(seatHand[side],point,reach)
      : objectBlend(point,seatHand[side],ease(.93,1))
    use('left','bowl',hand(objectGrip(moving),'left'),tilt,held,curl)
    state.right=hand(objectAnchor(lid,[.70,.49]),'right')
    state.grips.right=gripHand('cover',curl,held?'hold':'reach')
    state.vent=1
    state.drain=p>=.59&&p<.79
    state.wasteWater=ease(.59,.79)
    food.cooked=true
    food.cake=1
    food.covered=true
    food.water=1-state.wasteWater
  } else if (key === 'eat') {
    const chopsticks = objects.chopsticks
    const { mouth } = roomActorPose(state,0)
    const dip = gripAt(chopsticks,chopsticks.tip,objectAnchor(work,[.54,.36]),-.47)
    const bite = gripAt(chopsticks,chopsticks.tip,objectPoint(mouth.x-2,mouth.y+2),.12)
    const cycle = Math.max(0,age-1020)%2370 / 2370
    const lift = objectEase((cycle-.12)/.40)*(1-objectEase((cycle-.66)/.34))
    const pickup = objectEase(age/550), dipStart=objectEase((age-550)/470)
    const hand = age<550 ? arc(seated.left,objectGrip(chopsticks),pickup,9)
      : age<1020 ? arc(objectGrip(chopsticks),dip,dipStart,13) : arc(dip,bite,lift,15)
    use('left','chopsticks',hand,chopsticks.angle+(-.47-chopsticks.angle)*dipStart+.59*lift,age>=550,
      .75+.21*Math.sin(cycle*Math.PI*2))
    state.right=objectBlend(seated.right,objectAnchor(work,work.support),pickup)
    state.grips.right=gripHand('bowl',.99)
    state.bite=cycle>.14&&cycle<.61 ? 1-objectEase((cycle-.49)/.12) : 0
    food.cooked=true
    food.cake=1-.76*objectClamp(age/(noodle?.duration || 36000))
    food.water= dry ? 0 : 1-.52*objectClamp(age/(noodle?.duration || 36000))
    food.sauce=dry ? 1 : .8
  } else if (key === 'discard') {
    const opening = objectAnchor(objects.bin,objects.bin.opening)
    const releaseFrom = objectPoint(opening.x+112,641)
    const destination = objectAtAnchor(pack,pack.grip,releaseFrom)
    carry('noodles',pack,destination,27,.08)
    const flight=ease(.83,1)
    if (p >= .83) {
      placed.noodles={ ...destination,x:destination.x+(opening.x-destination.x)*flight,
        y:destination.y+(opening.y-destination.y)*flight**2-17*Math.sin(flight*Math.PI),angle:.08+.76*flight }
      state.throwAway=flight>.97
    }
    food.water=dry?0:.12
    food.cooked=true
    food.cake=.09
  }
  return state
}

const wardrobePanel = [[1490,49],[1566,24],[1566,820],[1490,751]]
const wardrobeGrip = objectPoint(1560,431)
const wardrobeDoorDuration = 620
// The opening and the fasteners follow the same profile placket.
const shirtFastenings = [[27,-144],[34,-127],[40,-101],[37,-68],[37,-41]]
const shirtPlacket = [[17,-179], [17,-161], ...shirtFastenings, [44,-18], [50,9], [44,23], [42,27]]
const shirtButtonsStart = 500
const shirtButtonTime = 570
const shirtNearSleeveStart = shirtButtonsStart+shirtButtonTime*shirtFastenings.length+360
const shirtSleeveTime = 1320
const shirtFarSleeveStart = shirtNearSleeveStart+shirtSleeveTime
const shirtDetachTime = shirtFarSleeveStart+shirtSleeveTime
const shirtDuration = shirtDetachTime+1250
const wardrobeSteps = [['coat',2300], ['shirt',shirtDuration], ['shoes',3640], ['stockings',4120], ['dress',2800]]

function wardrobeDoorPoint(x, y, open) {
  const turn = 1.18 * open, offset = x - wardrobePanel[0][0]
  const depth = 890 / (890 - offset * Math.sin(turn))
  return objectPoint(1490 + offset * Math.cos(turn) * depth, 414+(y-414)*depth)
}

function wardrobePlan(from,to) {
  const reachedDayWear = from === 'coat' || to === 'coat'
  const reachedDress = from === 'pajamas' || to === 'pajamas'
  if (from === to) return []
  const steps = wardrobeSteps.filter(([kind])=>kind === 'dress' ? reachedDress : reachedDayWear)
  return to === 'coat' ? steps.reverse() : steps
}

function wardrobeLayers(coat = 0, shirt = 0, stockings = 1, dress = 0, shoes = false) {
  return {coat,shirt,stockings:[stockings,stockings],boots:[shoes,shoes],dress}
}

function wardrobePlanDuration(plan) {
  return plan.reduce((duration,[,length])=>duration+length,0)
}

function roomShirtPlacketX(y) {
  const [a,b,t] = roomMeshInterval(shirtPlacket.map(([,height])=>height),y)
  return shirtPlacket[a][0]+(shirtPlacket[b][0]-shirtPlacket[a][0])*t
}

function roomShirtPanelPoint(pose, wear, index, x, y) {
  const [a,b,t] = roomMeshInterval(shirtFastenings.map(([,height])=>height),y)
  const open = wear.released[a]+(wear.released[b]-wear.released[a])*objectEase(t)
  const direction = index===1?-1:1
  const off = wear.sleeves[roomRigSides[index]]
  const weight = objectEase(1-Math.abs(x-roomShirtPlacketX(y))/37)
  const {x:hipX,y:hipY} = pose.bindPelvis
  const root = roomAxisPoint(pose.spine,roomNightShoulderBind(pose.profile,index),false)
  const worn = roomAxisPoint(pose.spine,objectPoint(hipX+x+direction*open*11*weight,hipY+y),false)
  const hanging = rotateArmPoint((worn.x-root.x)*(1-.28*off),(worn.y-root.y)*(1-.24*off),-direction*.30*off)
  const peeled = objectPoint(root.x+direction*29*off+hanging.x,root.y+62*off+hanging.y)
  if (!wear.gather) return peeled
  const held = roomShirtLocalPoint(pose,wear.anchor)
  const strip = rotateArmPoint((x-18)*.77,(y+166)*.77,-.13)
  return objectBlend(peeled,objectPoint(held.x+strip.x,held.y+strip.y),wear.gather)
}

function roomShirtLocalPoint(pose, point) {
  return objectPoint(pose.origin.x+(point.x-pose.point.x)/(pose.facing*pose.scale),
    pose.origin.y+(point.y-pose.point.y)/pose.scale)
}

function roomShirtSleeveRoot(pose, wear, index) {
  const bind = roomNightShoulderBind(pose.profile,index)
  return roomShirtPanelPoint(pose,wear,index,bind.x-pose.bindPelvis.x,bind.y-pose.bindPelvis.y)
}

function roomShirtSleeveJoints(pose, wear, index, arm) {
  const direction = index===1?-1:1
  const root = roomShirtSleeveRoot(pose,wear,index)
  const off = wear.sleeves[roomRigSides[index]]
  const slide = objectEase(off)
  const hang = objectPoint(root.x+direction*(15-9*wear.gather),root.y+64-14*wear.gather)
  const hem = objectPoint(hang.x+direction*(9-4*wear.gather),hang.y+59-16*wear.gather)
  return {
    root,
    elbow:objectBlend(roomShirtLocalPoint(pose,arm.elbow),hang,slide),
    cuff:objectBlend(roomShirtLocalPoint(pose,arm.wrist),hem,slide),
  }
}

function wardrobeShirtAction(base, progress) {
  const age = progress*shirtDuration
  const ease = (a,b)=>objectEase((age-a)/(b-a))
  const from = (stage,a,b)=>ease(stage+a*shirtSleeveTime,stage+b*shirtSleeveTime)
  const released = shirtFastenings.map((_,index)=>{
    const start = shirtButtonsStart+index*shirtButtonTime
    return ease(start+245,start+420)
  })
  const right = from(shirtNearSleeveStart,.25,.80), left = from(shirtFarSleeveStart,.25,.87)
  const off = age>=shirtDetachTime
  const visible = age<shirtDetachTime+900
  const point = base.point, scale = base.scale
  const at = (x,y)=>objectPoint(point.x+x*scale,point.y+y*scale)
  const hold = at(76,-52)
  const rail = objectPoint(1517,377)
  const anchor = objectBlend(hold,rail,ease(shirtDetachTime+70,shirtDetachTime+830))
  const wear = {released,sleeves:{left,right},gather:from(shirtFarSleeveStart,.72,1),anchor,visible}
  const homes = base.hands
  const state = {...base,
    posture:{hip:.045,spine:.055+.17*left*(1-wear.gather),head:-.045-.11*left*(1-wear.gather)},
    wardrobeLayers:wardrobeLayers(0,off?0:1,0,0,true),shirtWear:wear}
  const pose = roomActorPose(state,age)
  const front = (button,index)=>{
    const [x,y] = shirtFastenings[button]
    return pose.place(roomShirtPanelPoint(pose,wear,index,x+(index===0?5:0),y+(index===0?9:0)))
  }
  const nearHome = at(44,31)
  const nearFree = at(57,-43)
  if (age<shirtNearSleeveStart) {
    const count = shirtFastenings.length
    const index = Math.floor(objectClamp((age-shirtButtonsStart)/shirtButtonTime,0,count-1))
    const start = shirtButtonsStart+index*shirtButtonTime
    const move = ease(start-(index===0?150:0),start+145)
    const previous = hand=>index===0?homes[roomRigSides[hand]]:front(index-1,hand)
    const settle = ease(shirtNearSleeveStart-295,shirtNearSleeveStart)
    const pinch = ease(start+135,start+245)*(1-ease(start+435,start+545))
    return {...state,shirtStage:{part:'fastening',index,contact:front(index,1)},
      hands:{left:objectBlend(objectBlend(previous(0),front(index,0),move),homes.left,settle),
        right:objectBlend(objectBlend(previous(1),front(index,1),move),nearHome,settle)},
      grips:{left:gripHand('shirt-cuff',.55*move),right:gripHand('button',pinch,pinch>.98?'hold':'reach')}}
  }

  if (!off) {
    const first = age<shirtFarSleeveStart
    const index = first?1:0, sign = first?1:-1
    const start = first?shirtNearSleeveStart:shirtFarSleeveStart
    const actual = first?right:left
    const opposite = first?'left':'right', hand = first?'right':'left'
    const release = from(start,.89,1)
    const retract = objectBlend(first?nearHome:homes.left,first?nearFree:at(49,-33),actual)
    const target = first?retract:objectBlend(retract,homes.left,release)
    const arm = solveRoomArm(pose.shoulder(index),target,sign,scale,null,0,pose.facing,roomNightArmSize)
    const seam = roomShirtSleeveJoints(pose,wear,index,arm)
    const cloth = pose.place(objectBlend(seam.root,seam.elbow,.17+.46*actual))
    const rest = first?homes.left:nearFree
    const holding = from(start,.03,.27)
    const helper = objectBlend(objectBlend(rest,cloth,holding),first?homes.left:hold,release)
    return {...state,shirtStage:{part:'sleeve',side:hand},
      hands:{[hand]:target,[opposite]:helper},
      grips:{[opposite]:gripHand('shirt-cuff',holding*(1-.4*release),actual>0?'hold':'reach')}}
  }

  const release = ease(shirtDetachTime+900,shirtDuration)
  const hand = objectBlend(anchor,homes.right,release)
  return {...state,shirtStage:{part:'carry'},hands:{left:homes.left,right:hand},
    grips:{right:gripHand('shirt-cuff',1-release,release?'release':'hold')},
    garment:visible ? {kind:'shirt',point:hand,grip:'right'} : null}
}

function wardrobeFootAction(base, progress, shoes) {
  const i = progress < .5 ? 1 : 0
  const p = (progress*2)%1
  const ease = (a,b)=>objectEase((p-a)/(b-a))
  const lean = ease(.02,.26)*(1-ease(.75,.99))
  const lift = ease(.07,.30)*(1-ease(.69,.96))
  const {point,soles,scale} = base
  const lifted = soles.map((sole,index)=>index===i ? objectPoint(sole.x+42*scale*lift,sole.y-99*scale*lift) : sole)
  const layers = wardrobeLayers(0,0,shoes ? 0 : 1,0,shoes)
  const pull = ease(.31,.70)
  const detach = shoes ? .47 : .70
  if (shoes) {
    layers.boots[i] = p < detach
    if (i===0) layers.boots[1] = false
  } else {
    layers.stockings[i] = pull
    if (i===1) layers.stockings[0] = 0
  }
  const state = {...base,point:objectPoint(point.x+4*lift,point.y+66*scale*lift),soles:lifted,
    seat:.42*lean,posture:{hip:.09+.48*lean,spine:.09+.16*lean,head:.08+.12*lean},
    solePitch:lifted.map((_,index)=>index===i?.19*lift:0),wardrobeLayers:layers}
  const pose = roomActorPose(state,0)
  const {hip,knee,ankle} = pose.trousers[i]
  const cuff = pull < .51 ? objectBlend(hip,knee,.18+.82*pull/.51) : objectBlend(knee,ankle,(pull-.51)/.49)
  const grip = shoes ? objectPoint(lifted[i].x-6*scale,lifted[i].y-24*scale) : pose.place(cuff)
  const removed = objectPoint(grip.x+29*scale,grip.y+19*scale)
  const shelf = objectPoint(1509,point.y+(shoes?132:64))
  const hand = objectBlend(objectBlend(grip,removed,ease(detach,detach+.11)),shelf,ease(detach+.11,.89))
  const reaching = ease(.05,.29)*(1-ease(.89,.99))
  const garment = p>=detach && p<.90 ? (shoes?'boot':'stocking') : null
  const support = pose.place(objectBlend(knee,ankle,shoes?.53:.23))
  return {...state,hands:{left:objectBlend(base.hands.left,support,lean),
    right:objectBlend(base.hands.right,hand,reaching)},
    grips:{left:gripHand('quilt',reaching),right:gripHand('quilt',reaching)},
    garment:garment ? {kind:garment,point:hand,grip:'right',angle:shoes?.40:.24} : null,
    footwearSide:i===0?'left':'right'}
}

function wardrobeFabricAction(base, kind, progress) {
  const {point,scale} = base
  const ease = (a,b)=>objectEase((progress-a)/(b-a))
  const at = (x,y)=>objectPoint(point.x+x*scale,point.y+y*scale)
  const coat = kind === 'coat'
  const rail = kind === 'dress' ? objectPoint(1517,423) : objectPoint(1517,377)
  const grip = coat ? at(42,-125) : at(31,-153)
  const clear = coat ? at(49,-52) : at(38,-253)
  const travel = objectBlend(objectBlend(grip,clear,ease(.22,.58)),rail,ease(.61,.9))
  const reaching = ease(.02,.21)*(1-ease(.88,1))
  const layers = coat ? wardrobeLayers(1-ease(.31,.60),1,0,0,true)
    : wardrobeLayers(0,0,1,1-ease(.32,.64))
  const released = coat ? .60 : .64
  return {...base,wardrobeLayers:layers,posture:{hip:.045,spine:.06+.07*reaching,head:-.03-.10*reaching},
    hands:{left:objectBlend(base.hands.left,objectPoint(travel.x-19*scale,travel.y+5*scale),reaching),
      right:objectBlend(base.hands.right,travel,reaching)},
    grips:{left:gripHand('quilt',reaching),right:gripHand('quilt',reaching)},
    garment: progress>=released && progress<.96
      ? {kind:kind==='dress'?'pajamas':kind,point:travel,grip:'right',angle:coat?-.26:-.10} : null}
}

function dressingAction(elapsed, from, to) {
  const plan = wardrobePlan(from,to)
  const bodyDuration = wardrobePlanDuration(plan)
  const time = elapsed - wardrobeDoorDuration
  const opening = objectEase((elapsed-170)/(wardrobeDoorDuration-170)) *
    (1-objectEase((time-bodyDuration)/(wardrobeDoorDuration-170)))
  const floor = objectPoint(bedroomFloor.wardrobe.x*objectSceneSize.width/100,
    bedroomFloor.wardrobe.y*objectSceneSize.height/100)
  const scale = roomScaleAt('full',floor.y,floor.x)
  const point = objectPoint(floor.x,floor.y-269*scale)
  const soles = [objectPoint(floor.x-19,floor.y),objectPoint(floor.x+16,floor.y+5)]
  const restL=objectPoint(point.x-19,point.y+38), restR=objectPoint(point.x+39,point.y+31)
  const handle = wardrobeDoorPoint(wardrobeGrip.x,wardrobeGrip.y,opening)
  const base = {point,soles,scale,floorY:floor.y,camera:'full',profile:true,facing:1,held:[],
    posture:{hip:.06,spine:.04,head:-.04},wardrobeOpen:opening,hands:{left:restL,right:restR}}
  if (time < 0 || time >= bodyDuration) {
    const reach = time < 0 ? objectEase(elapsed/170) : 1-objectEase((time-bodyDuration-450)/170)
    return {...base,id:'wardrobe-door',outfit:time < 0 ? from : to,left:restL,
      right:objectBlend(restR,handle,reach),grips:{right:gripHand('wardrobe',reach,'hold')}}
  }
  let progress = time
  const [kind,length] = plan.find(([,duration])=>{
    if (progress < duration) return true
    progress -= duration
    return false
  })
  const puttingOn = kind==='dress' ? to==='pajamas' : to==='coat'
  const normalized = progress/length
  const p = puttingOn ? 1-normalized : normalized
  const footwear = kind==='shoes' || kind==='stockings'
  const frame = footwear ? wardrobeFootAction(base,Math.min(p,.999999),kind==='shoes')
    : kind==='shirt' ? wardrobeShirtAction(base,p) : wardrobeFabricAction(base,kind,p)
  const layers = frame.wardrobeLayers
  return {...frame,id:`wardrobe-${puttingOn?'put-on':'take-off'}-${kind}`,
    outfit:layers.coat>.99?'coat':layers.dress>.52?'pajamas':'underwear',...frame.hands}
}

function wardrobeDuration(from,to) {
  return 2*wardrobeDoorDuration + wardrobePlanDuration(wardrobePlan(from,to))
}

const bedFloor = [objectPoint(831,738), objectPoint(869,751)]
const bedPillow = objectPoint(552,426)
const bedHeadContact = objectPoint(276,78)
const bedPalm = objectPoint(742,505)
const bedSeat = objectPoint(811,564)
const bedExitDuration = 5180
const bedQuiltCorner = [.05,.30]

function bedQuiltPoint(u, v, opening, movement = null) {
  const lift = Math.sin(Math.PI * opening)
  const fold = (1 - u) * (1 - .70 * v)
  const push = 65*opening+231*objectEase((opening-.49)/.51)
  return objectPoint(665+805*u+push*(1-u),
    390+425*v-60*lift*fold-(movement?.pull||0)*21*Math.sin(Math.PI*u)
      +19*opening*Math.sin(4*Math.PI*u)*(1-v))
}

function bedActorState(point, soles, sitting, tilt, left, right, extras = {}) {
  return { point, soles, floorY:bedFloor[1].y,camera:'bed',seat:sitting,
    posture:{hip:tilt, spine:extras.spine ?? 0, head:extras.head ?? 0},left,right,held:[],...extras }
}

function bedRestPosition(outfit, eyesClosed, movement) {
  const roll = movement?.roll || 0
  const rest = bedActorState(objectPoint(748,489),[objectPoint(946,542),objectPoint(961,525)],
    0,-1.28+.07*roll,objectPoint(704,510),objectPoint(744,451),{
      id:'bed-rest',quiltInFront:true,quiltOpen:0,head:-.04,spine:.04,outfit,eyesClosed,
      solePitch:[-1.12,-1.21],soleDepth:[11,-14],
      kneeAim:{x:.14,y:-.71,z:.70},
      bedSupport:{pillow:bedPillow,fold:1,palm:null,armPoles:[objectPoint(680,544),objectPoint(698,453)]},
    })
  const pose = roomActorPose(rest,0)
  const center = pose.place(roomHeadPoint(pose.head,bedHeadContact))
  const shift = p=>objectPoint(p.x+bedPillow.x-center.x,p.y+bedPillow.y-center.y)
  rest.point = shift(rest.point)
  rest.soles = rest.soles.map(shift)
  rest.left = shift(rest.left)
  rest.right = shift(rest.right)
  rest.bedSupport.armPoles = rest.bedSupport.armPoles.map(shift)
  return rest
}

function bedExitAction(age, outfit = 'pajamas', slept = true, movement = null) {
  const ease = (start, end) => objectEase((age - start) / (end - start))
  const rest = bedRestPosition(outfit,slept?1-ease(100,470):0,movement)
  const raise = ease(1340,2940)
  const slide = ease(1550,3120)
  const lean = ease(3630,4200)*(1-ease(4330,bedExitDuration))
  const stand = ease(4150,bedExitDuration)
  const fold = .49*ease(790,1750)+.51*ease(1730,2590)
  const reach = ease(210,790), release = ease(1720,2200)
  const corner = bedQuiltPoint(...bedQuiltCorner,fold,movement)
  const brace = ease(820,1410)*(1-ease(3900,4480))
  const standing = objectPoint(850,bedFloor[1].y-278*roomScaleAt('bed',bedFloor[1].y))
  const supported = objectBlend(rest.point,bedSeat,slide)
  const point = objectBlend(objectPoint(supported.x+31*lean,supported.y+8*lean),standing,stand)
  const arcs = bedFloor.map((_,i)=>ease(2250+230*i,3230+230*i))
  const dropFeet = objectEase(Math.min(...arcs)/.72)
  const soles = bedFloor.map((floor,i)=>{
    const gather = objectBlend(rest.soles[i],objectPoint(918+16*i,533+12*i),ease(1230,2170))
    const foot = objectBlend(gather,floor,arcs[i])
    return objectPoint(foot.x-12*Math.sin(arcs[i]*Math.PI),foot.y-20*Math.sin(arcs[i]*Math.PI))
  })
  const leftLap = objectPoint(point.x-27,point.y+13)
  const leftHome = objectBlend(rest.left,leftLap,raise)
  const left = objectBlend(leftHome,corner,reach*(1-release))
  const right = objectBlend(objectBlend(rest.right,objectPoint(point.x+58,point.y+34),raise),bedPalm,brace)
  const sitting = raise*(1-stand)
  const id = age<790?'bed-grab-quilt':age<1760?'bed-open-quilt':age<3100?'bed-sit-up'
    :age<3640?'bed-plant-feet':'bed-stand-up'
  return bedActorState(point,soles,sitting,rest.posture.hip*(1-raise)+.15*lean,left,right,{
    id,outfit,spine:.04+.24*lean-.13*Math.sin(Math.PI*raise),
    head:rest.posture.head*(1-raise)+.16*Math.sin(Math.PI*raise)-.19*lean,
    eyesClosed:rest.eyesClosed,quiltOpen:fold,quiltInFront:age<2260,quiltMovement:movement,
    soleDepth:rest.soleDepth.map((z,i)=>z*(1-arcs[i])+(i===0?84:91)*arcs[i]*(1-stand)),
    solePitch:rest.solePitch.map((turn,i)=>turn*(1-arcs[i])+.13*Math.sin(arcs[i]*Math.PI)),
    kneeAim:{x:.14+.24*raise,y:-.71+.51*dropFeet,z:.70+.21*dropFeet},
    quiltGrip:age>=790&&age<=1720?'left':null,
    grips:{left:gripHand('quilt',reach*(1-release),age<790?'reach':age<=1720?'hold':'release')},
    bedSupport:{pillow:age<1350?bedPillow:null,fold:1-.82*stand,palm:brace===1?bedPalm:null,
      feet:arcs.map(t=>t===1),
      armPoles:[objectBlend(rest.bedSupport.armPoles[0],objectPoint(point.x-73,point.y-38),raise),
        objectBlend(rest.bedSupport.armPoles[1],objectPoint(point.x+40,point.y-81),raise)]},
    relaxedArms:age>=bedExitDuration-120,
  })
}

function roomUnitVector(x,y,z) {
  const length=Math.hypot(x,y,z)
  return { x:x/length,y:y/length,z:z/length }
}

function phoneCard(eyes,center,turn,raise) {
  // Positive z points towards the camera. The lit face points back at the eyes.
  const normal=roomUnitVector(eyes.x-center.x,eyes.y-center.y,-47)
  const axis=rotateArmPoint(0,1,turn)
  const dot=axis.x*normal.x+axis.y*normal.y
  const down=roomUnitVector(axis.x-dot*normal.x,axis.y-dot*normal.y,-dot*normal.z)
  const across={x:normal.y*down.z-normal.z*down.y,y:normal.z*down.x-normal.x*down.z}
  return { normal, u:objectBlend(objectPoint(.12,-.73),across,raise),
    v:objectBlend(objectPoint(.91,.18),down,raise),w:32,h:57,grip:[.83,.72] }
}

function phoneCardAnchor(card,center,[u,v]=card.grip) {
  return objectPoint(center.x + (u-.5)*card.w*card.u.x + (v-.5)*card.h*card.v.x,
    center.y + (u-.5)*card.w*card.u.y + (v-.5)*card.h*card.v.y)
}

function bedRestAction(elapsed, objects, phone, movement, sleeping = false, outfit = 'pajamas') {
  const rest = bedRestPosition(outfit,sleeping?1:0,movement)
  if (!phone) return rest
  const item = objects.phone
  const home = objectGrip(item)
  const { eyes,head } = roomActorPose(rest,0)
  const near = objectPoint(eyes.x - 65,eyes.y + 61)
  const path = (a,b,t) => objectBlend(a,b,objectEase(t))
  const stage = (id,label,left,held=[],finished=false) => ({...rest,id,label,left,held,finished,placed:{phone:item}})
  const lift = (id,label,t) => {
    const raise=objectEase(t)
    const center=objectBlend(item,near,raise)
    center.y-=Math.sin(raise*Math.PI)*12
    const card=phoneCard(eyes,center,head.turn,raise)
    const contact=phoneCardAnchor(card,center)
    return {...stage(id,label,objectBlend(home,contact,objectEase(raise*5)),[handProp('phone','left',-.53*raise)]),phoneCard:card}
  }
  return roomObjectTimeline([
    [770,t=>stage('reach-phone','侧身伸手拿手机',path(rest.left,home,t))],
    [810,t=>lift('lift-phone','握住手机侧边，把屏幕转向眼睛',t)],
    [10500,()=>lift('view-phone','侧躺在被窝里看手机',1)],
    [930,t=>lift('return-phone','在枕边放下手机',1-t)],
    [580,t=>stage('phone-done','放下手机休息',path(home,rest.left,t),[],t>=1)],
  ],elapsed)
}

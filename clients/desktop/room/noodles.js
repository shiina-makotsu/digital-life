const bowlAndNoodles = [
  ['bowl', '取出泡面碗', 'adjust_coat', 0],
  ['tear', '撕开泡面包装', 'adjust_coat', 0.07],
  ['cake', '放入面饼', 'pick_up', 0.14],
]
const soupNoodleSteps = [
  ...bowlAndNoodles,
  ['season', '加入调料', 'brush_hair', 0.21],
  ['water', '倒入热水', 'adjust_coat', 0.28],
  ['cover', '盖上碗盖泡面', 'idle', 0.35],
  ['uncover', '揭盖，保留汤底', 'adjust_coat', 0.86],
]
const dryNoodleSteps = [
  ...bowlAndNoodles,
  ['water', '倒入热水', 'adjust_coat', 0.21],
  ['cover', '盖上碗盖泡面', 'idle', 0.28],
  ['vent', '留出沥水缝', 'adjust_coat', 0.79],
  ['drain', '按住碗盖，从缝口沥水', 'pick_up', 0.85],
  ['uncover', '沥完水，揭开碗盖', 'adjust_coat', 0.91],
  ['season', '加入拌酱和调料', 'brush_hair', 0.95],
]
const eatNoodleSteps = [
  ['eat', '吃泡面', 'eating', 0],
  ['discard', '把包装丢进垃圾桶', 'wave', 0.95],
]
const defaultNoodleProduct = {
  id: 'master-kong-pickled-mustard', name: '康师傅老坛酸菜牛肉面', package: 'bag', drain: false, sachet: true,
}
const noodlePackages = {
  'master-kong-pickled-mustard': ['#734a8a', '#ece0f0', '老坛酸菜'],
  'indomie-mi-goreng': ['#fff2db', '#3f7d50', 'Mi Goreng'],
  'nissin-demae-sesame': ['#be4650', '#f6e5ca', '出前一丁'],
  'nissin-cup-seafood': ['#f5eee1', '#4681b0', '合味道'],
  'unif-tang-tonkotsu': ['#427451', '#e8dfaa', '汤达人'],
  'unif-tomato-beef': ['#c64734', '#f3b769', '茄皇'],
  'jinmailang-braised-beef': ['#a63438', '#f1c061', '一桶半'],
  'nissin-ufo-beef': ['#322d32', '#e0ac5e', 'U.F.O.'],
}

function noodlePackageStyle(product) {
  return noodlePackages[product.id] || noodlePackages[defaultNoodleProduct.id]
}

function noodleActionLabel(key, label, product) {
  if (product.package === 'bag') return label
  if (key === 'cake') return product.sachet ? '露出面饼和调料包' : '露出面饼和预置配料'
  if (key === 'bowl') return { cup: '拿出杯面', bowl: '拿出碗面', tray: '拿出飞碟盒' }[product.package]
  if (key === 'tear') return product.package === 'tray' ? '掀开冲泡口' : '揭开封盖'
  if (product.package === 'tray' && product.drain) {
    if (key === 'vent') return '撕开沥水孔封膜'
    if (key === 'drain') return '从沥水孔倒水'
    if (key === 'season') return '倒入酱料拌匀'
  }
  return label
}

function noodlePhase(snapshot, worldTime) {
  const activity = snapshot?.activity
  if (snapshot?.sleep_phase !== 'awake' || activity?.status !== 'running'
    || !['prepare_noodles', 'eat_noodles'].includes(activity.kind)) return null
  const timeline = activity.noodle_timeline
  if (!timeline || !Number.isFinite(worldTime)) return null
  const product = timeline.product || defaultNoodleProduct
  const recipe = activity.kind === 'eat_noodles' ? eatNoodleSteps : product.drain ? dryNoodleSteps : soupNoodleSteps
  const steps = product.sachet === false ? recipe.filter(([key]) => key !== 'season') : recipe
  const span = timeline.end - timeline.start
  const fraction = Math.max(0, (worldTime - timeline.start) / span)
  const index = steps.findLastIndex(step => fraction >= step[3])
  const [key, label, clip, begins] = steps[index]
  return {
    key, label: noodleActionLabel(key, label, product), clip, product,
    duration: span * ((steps[index + 1]?.[3] ?? 1) - begins),
    since: timeline.start + span * begins,
    until: timeline.start + span * (steps[index + 1]?.[3] ?? 1),
  }
}

const noodleInk = '#594758'

function drawNoodleProps(ctx, stage, { cursor, bedroom, progress }) {
  const { key, product } = stage
  const eating = key === 'eat'
  const bag = product.package === 'bag'
  const tray = product.package === 'tray'
  const [packColor, accent, cartonName] = noodlePackageStyle(product)
  const atDesk = eating && bedroom
  const x = bedroom ? (atDesk ? 86 : 85) : eating ? 101 : 175
  const y = atDesk ? 152 : eating ? 156 : 163
  const move = (from, to) => from + (to - from) * progress
  const line = (points, color, width = 2) => {
    ctx.beginPath()
    ctx.moveTo(...points[0])
    for (const point of points.slice(1)) ctx.lineTo(...point)
    ctx.strokeStyle = color
    ctx.lineWidth = width
    ctx.stroke()
  }
  const oval = (cx, cy, rx, ry, color) => {
    ctx.beginPath()
    ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2)
    ctx.fillStyle = color
    ctx.fill()
    ctx.strokeStyle = noodleInk
    ctx.lineWidth = 1.25
    ctx.stroke()
  }
  const box = (left, top, width, height, radius, color) => {
    ctx.beginPath()
    ctx.roundRect(left, top, width, height, radius)
    ctx.fillStyle = color
    ctx.fill()
    ctx.strokeStyle = noodleInk
    ctx.lineWidth = 1.25
    ctx.stroke()
  }
  const packet = (px, py, torn = false) => {
    box(px, py, 34, 19, bag ? 2 : 8, packColor)
    line([[px + 3, py + 3], [px + 31, py + 3]], accent, 2)
    line([[px + 3, py + 16], [px + 31, py + 16]], accent, 2)
    ctx.font = 'bold 7px sans-serif'
    ctx.fillStyle = product.id === 'indomie-mi-goreng' ? '#812c32' : '#fff7e8'
    ctx.fillText(cartonName, px + 3, py + 12, 28)
    if (torn) line([[px + 4, py + 1], [px + 8, py - 2], [px + 12, py + 1], [px + 17, py - 2], [px + 23, py + 1]], noodleInk)
  }
  const strands = (cx, cy, count = 3) => {
    for (let row = 0; row < count; row++) {
      const top = cy + row * 3
      line([[cx - 13, top], [cx - 7, top - 2], [cx - 1, top + 1], [cx + 5, top - 2], [cx + 12, top]], '#d19a32', 2.1)
    }
  }
  const steam = (cx, cy) => {
    for (const offset of [-8, 2, 11]) {
      const top = cy - 3 * (cursor % 3)
      line([[cx + offset, top + 12], [cx + offset - 1, top + 6], [cx + offset + 3, top]], '#f5f4eeaa', 2.2)
    }
  }

  ctx.save()
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  if (key === 'discard') {
    if (!bedroom) {
      const drop = Math.min(1, Math.max(0, (progress - 0.42) / 0.58))
      box(182, 176, 34, 35, 4, '#596c7e')
      for (const slot of [191, 199, 207]) line([[slot, 186], [slot, 204]], '#9bb0bd')
      oval(199, 177, 19, 5, '#344658')
      if (drop < 0.92) packet(move(139, 186), 129 + drop * 40, true)
      else oval(199, 176, 20, 4, '#718898')
    }
    ctx.restore()
    return
  }

  if (!bedroom) {
    if (!eating) {
      box(x - 31, y + 15, 60, 5, 2, '#867077')
      line([[x - 24, y + 20], [x - 28, y + 47]], '#71616b', 4)
      line([[x + 24, y + 20], [x + 28, y + 47]], '#71616b', 4)
    } else box(x - 27, y + 12, 60, 5, 2, '#867077')
  }
  ctx.save()
  ctx.translate(key === 'bowl' ? move(x - 15, x) : x, y)
  if (key === 'drain') ctx.rotate(-0.34 - 0.08 * (cursor % 2))
  const width = product.package === 'cup' ? 34 : tray ? 52 : 44
  const depth = product.package === 'cup' ? 26 : tray ? 13 : 19
  box(-width / 2, -3, width, depth, [3, 3, 10, 10], bag ? '#7281a1' : packColor)
  line([[-width / 2 + 5, depth - 8], [width / 2 - 5, depth - 8]], bag ? '#aab9cf' : accent, 2)
  if (!bag) {
    ctx.font = 'bold 8px sans-serif'
    ctx.fillStyle = product.package === 'cup' ? '#254a70' : '#fff7e8'
    ctx.textAlign = 'center'
    ctx.fillText(cartonName, 0, depth - 5, width - 5)
    ctx.textAlign = 'left'
  }
  const drainingCovered = key === 'vent' || key === 'drain'
  const hasBroth = ['water', 'cover'].includes(key) || drainingCovered || (!product.drain && (key === 'uncover' || eating))
  const mixedDryNoodles = product.drain && ['uncover', 'season', 'eat'].includes(key)
  oval(0, -3, width / 2, 7, hasBroth ? '#e9b977' : mixedDryNoodles ? '#a97342' : '#efe4d9')
  if (!drainingCovered && !['bowl', 'tear', 'cover', 'cake'].includes(key)) strands(0, -7)
  if ((!bag && key === 'bowl') || drainingCovered) {
    oval(0, -6, width / 2, 7, bag ? '#b7c1d6' : accent)
    if (drainingCovered) line([[-width * .42, -7], [-width * .26, -7]], '#312837', 2.8)
  }
  if (key === 'cover') oval(move(17, 0), move(-29, -6), width / 2, 6, bag ? '#b7c1d6' : accent)
  ctx.restore()

  if (bag) packet(x + 24, y + 1, key !== 'bowl')
  if (key === 'tear') box(x + 25, move(y - 8, y - 19), 28, bag ? 3 : 7, 2, accent)
  if (key === 'cake') {
    const top = bag ? move(y - 31, y - 7) : y - 10
    box(x - 15, top, 30, 11, 3, '#fbe2a1')
    strands(x, top + 3, 2)
  }
  if (key === 'season') {
    box(x - 19, y - 38, 15, 12, 2, '#c2a2cc')
    for (let n = 0; n < 5; n++) oval(x - 12 + n * 2, y - 24 + (n * 4 + cursor * 3) % 18, 1, 1, '#c47948')
  }
  if (key === 'water') {
    oval(x - 25, y - 34, 14, 11, '#b2bfce')
    line([[x - 20, y - 45], [x - 30, y - 49], [x - 37, y - 41]], '#435267', 3)
    line([[x - 12, y - 36], [x - 4, y - 26], [x - 13, y - 22]], '#b2bfce', 6)
    line([[x - 13, y - 21], [x - 10, y - 13], [x - 7, y - 6]], '#b0ddf0', 3)
  }
  if (key === 'uncover') oval(x + move(1, 17), y - move(7, 29), width / 2, 5, bag ? '#b7c1d6' : accent)
  if (['uncover', 'water', 'eat'].includes(key)) steam(x, y - 23)
  if (key === 'drain') {
    box(x - 48, y + 18, 26, 12, [3, 3, 6, 6], '#5b7387')
    oval(x - 35, y + 20, 13, 4, '#a5cfe5')
    line([[x - 19, y + 1], [x - 24, y + 13], [x - 35, y + 20]], '#a2d9ef', 4)
  }
  if (eating) {
    const lift = eating && cursor % 4 >= 1 && cursor % 4 <= 2 ? 23 : 8
    for (const offset of [0, 4]) {
      line([[x + offset, y - lift], [x + 26 + offset, y - 30 - lift]], '#98704c', 2.6)
    }
    if (lift > 8) strands(x + 2, y - lift + 2, 2)
  }
  ctx.restore()
}

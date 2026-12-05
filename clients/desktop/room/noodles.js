const noodleSteps = {
  prepare_noodles: [
    ['bowl', '取出泡面碗', 'adjust_coat', 0],
    ['tear', '撕开泡面包装', 'adjust_coat', 0.07],
    ['cake', '放入面饼', 'pick_up', 0.14],
    ['season', '加入调料', 'brush_hair', 0.21],
    ['water', '倒入热水', 'adjust_coat', 0.28],
    ['cover', '盖上碗盖泡面', 'idle', 0.35],
    ['uncover', '揭开碗盖', 'adjust_coat', 0.86],
    ['drain', '捞面并倒掉余水', 'pick_up', 0.93],
  ],
  eat_noodles: [
    ['eat', '吃泡面', 'eating', 0],
    ['discard', '把包装丢进垃圾桶', 'wave', 0.95],
  ],
}

function noodlePhase(snapshot, worldTime) {
  const activity = snapshot?.activity
  if (snapshot?.sleep_phase !== 'awake' || activity?.status !== 'running') return null
  const timeline = activity.noodle_timeline
  const steps = noodleSteps[activity.kind]
  if (!timeline || !steps || !Number.isFinite(worldTime)) return null
  const span = timeline.end - timeline.start
  const fraction = Math.max(0, (worldTime - timeline.start) / span)
  const index = steps.findLastIndex(step => fraction >= step[3])
  const [key, label, clip, begins] = steps[index]
  return {
    key, label, clip, index,
    since: timeline.start + span * begins,
    until: timeline.start + span * (steps[index + 1]?.[3] ?? 1),
  }
}

const noodleInk = '#594758'
const noodlePink = '#e2a8b9'

function drawNoodleProps(ctx, stage, { cursor, bedroom, progress }) {
  const { key, index } = stage
  const eating = key === 'eat'
  const atDesk = eating && bedroom
  const x = bedroom ? (atDesk ? 86 : 85) : eating ? 101 : 175
  const y = atDesk ? 152 : bedroom ? 163 : eating ? 156 : 163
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
    box(px, py, 27, 16, 2, torn ? '#d786a4' : noodlePink)
    line([[px + 3, py + 6], [px + 23, py + 6]], '#fff2db', 3)
    if (torn) line([[px + 4, py + 1], [px + 8, py - 2], [px + 12, py + 1], [px + 17, py - 2], [px + 22, py + 1]], noodleInk)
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
    const drop = Math.min(1, Math.max(0, (progress - 0.42) / 0.58))
    if (!bedroom) {
      box(182, 176, 34, 35, 4, '#596c7e')
      for (const slot of [191, 199, 207]) line([[slot, 186], [slot, 204]], '#9bb0bd')
      oval(199, 177, 19, 5, '#344658')
    }
    if (drop < 0.92) packet(move(139, bedroom ? 57 : 186), 129 + drop * (bedroom ? 94 : 40), true)
    else if (!bedroom) oval(199, 176, 20, 4, '#718898')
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
  box(-22, -3, 44, 19, [3, 3, 10, 10], '#7281a1')
  line([[-17, 9], [-12, 12], [13, 12]], '#aab9cf', 2)
  oval(0, -3, 22, 7, ['water', 'cover', 'uncover', 'drain'].includes(key) ? '#e9b977' : '#efe4d9')
  if (eating || (index >= 2 && key !== 'cover' && key !== 'cake')) strands(0, -7)
  if (key === 'cover') oval(move(17, 0), move(-29, -6), 23, 6, '#b7c1d6')
  ctx.restore()

  if (!eating) packet(x + 24, y + 1, index >= 1)
  if (key === 'tear') box(x + 25, move(y - 8, y - 19), 23, 3, 1, '#f6ced8')
  if (key === 'cake') {
    const top = move(y - 31, y - 7)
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
  if (key === 'uncover') oval(x + move(1, 17), y - move(7, 29), 21, 5, '#b7c1d6')
  if (['uncover', 'water', 'eat'].includes(key)) steam(x, y - 23)
  if (key === 'drain') {
    box(x - 48, y + 18, 26, 12, [3, 3, 6, 6], '#5b7387')
    oval(x - 35, y + 20, 13, 4, '#a5cfe5')
    line([[x - 19, y + 1], [x - 24, y + 13], [x - 35, y + 20]], '#a2d9ef', 4)
    strands(x + 4, y - 12)
  }
  if (key === 'drain' || eating) {
    const lift = eating && cursor % 4 >= 1 && cursor % 4 <= 2 ? 23 : 8
    for (const offset of [0, 4]) {
      line([[x + offset, y - lift], [x + 26 + offset, y - 30 - lift]], '#98704c', 2.6)
    }
    if (lift > 8) strands(x + 2, y - lift + 2, 2)
  }
  ctx.restore()
}

import { setTimeout as delay } from 'node:timers/promises'

const verbs = {
  move: '移动鼠标', click: '单击', double: '双击', triple: '三击',
  hold: '按住', drag: '拖拽', scroll: '滚动',
}
const buttons = ['左键', '右键', '中键', '后退侧键', '前进侧键']
const directions = {up: [-1, 0], down: [1, 0], left: [0, -1], right: [0, 1]}

function integer(value, min, max) {
  if (!Number.isInteger(value) || value < min || value > max) throw new Error('mouse_invalid')
  return value
}

export function mouseRequest(input) {
  const {kind, aim} = input
  if (!Object.hasOwn(verbs, kind) || !['screen', 'cursor'].includes(aim)) throw new Error('mouse_invalid')
  const action = {kind, aim, label: verbs[kind]}
  if (kind === 'move') return action
  if (kind === 'scroll') {
    if (!Object.hasOwn(directions, input.direction)) throw new Error('mouse_invalid')
    const steps = integer(input.steps, 1, 20)
    const [y, x] = directions[input.direction]
    return {...action, y: y * steps, x: x * steps}
  }
  const button = integer(input.button, 0, buttons.length - 1)
  return {...action, button, label: `${verbs[kind]} · ${buttons[button]}`,
    duration: kind === 'hold' ? integer(input.duration, 250, 5000) : 0}
}

export function containsPoint(bounds, point) {
  return Number.isInteger(point?.x) && Number.isInteger(point?.y)
    && point.x >= bounds.x && point.y >= bounds.y
    && point.x < bounds.x + bounds.width && point.y < bounds.y + bounds.height
}

export function nearPoint(a, b, tolerance = 6) {
  return Math.hypot(a.x - b.x, a.y - b.y) <= tolerance
}

function programPoint(value) {
  if (!Array.isArray(value) || value.length !== 2) throw new Error('mouse_invalid')
  return {x:integer(value[0], -100_000, 100_000), y:integer(value[1], -100_000, 100_000)}
}

export function mouseProgram(text) {
  if (typeof text !== 'string' || text.length > 4096) throw new Error('mouse_invalid')
  let steps
  try { steps = JSON.parse(text) } catch { throw new Error('mouse_invalid') }
  if (!Array.isArray(steps) || !steps.length || steps.length > 10) throw new Error('mouse_invalid')
  return steps.map(step => {
    if (!step || typeof step !== 'object' || Array.isArray(step)) throw new Error('mouse_invalid')
    if (step.kind === 'wait') return {kind:'wait', duration:integer(step.duration, 100, 3000)}
    const gesture = mouseRequest({...step, aim:'screen'})
    const source = programPoint(step.at)
    if (gesture.kind !== 'drag') return {...gesture, source}
    const target = programPoint(step.to)
    const via = step.via ?? []
    if (!Array.isArray(via) || via.length > 6 || nearPoint(source, target, 4) && !via.length) {
      throw new Error('mouse_invalid')
    }
    return {...gesture, source, target, via:via.map(programPoint)}
  })
}

export function localMouseProgram(instruction) {
  const clauses = instruction.split(/\s*(?:[；;\n]+|[，,]?\s*(?:然后|接着|再))\s*/u).filter(Boolean)
  if (!clauses.length || clauses.length > 10) return null
  const clicks = {单击:'click', 点击:'click', 点一下:'click', 双击:'double', 三击:'triple'}
  const keys = {左键:0, 右键:1, 中键:2, 后退侧键:3, 前进侧键:4}
  const scrollDirections = {上:'up', 下:'down', 左:'left', 右:'right'}
  const program = []
  let lastPoint
  for (const part of clauses) {
    const points = []
    const plain = part.replace(/[（(]\s*(-?\d+)\s*[,，]\s*(-?\d+)\s*[)）]/gu, (_, x, y) => {
      points.push([Number(x), Number(y)])
      return '@'
    }).replace(/[\s。]+/gu, '')
    const at = points[0] ?? lastPoint
    const click = /^(?:在@处?)?(左键|右键|中键|后退侧键|前进侧键)?(单击|点击|点一下|双击|三击)@?$/u.exec(plain)
    const scroll = /^(?:向|往)([上下左右])滚(?:动)?(\d+)格@?$/u.exec(plain)
    const hold = /^(?:在@)?(?:按住|长按)(左键|右键|中键|后退侧键|前进侧键)?@?(\d+)(毫秒|秒)$/u.exec(plain)
    const wait = /^(?:等|等待)(\d+)(毫秒|秒)$/u.exec(plain)
    const ms = (number, unit) => Number(number) * (unit === '秒' ? 1000 : 1)
    if (points.length === 1 && /^(?:把鼠标)?(?:移动?|悬停)(?:鼠标)?(?:到|在)?@$/u.test(plain)) {
      program.push({kind:'move', at})
    } else if (click && at && points.length <= 1) {
      program.push({kind:clicks[click[2]], button:keys[click[1]] ?? 0, at})
    } else if (scroll && at) {
      program.push({kind:'scroll', direction:scrollDirections[scroll[1]], steps:Number(scroll[2]), at})
    } else if (hold && at && points.length <= 1) {
      program.push({kind:'hold', button:keys[hold[1]] ?? 0, duration:ms(hold[2], hold[3]), at})
    } else if (points.length >= 2 && /^(?:从)?@拖(?:拽|动)?(?:经@)*到@$/u.test(plain)) {
      program.push({kind:'drag', button:0, at, via:points.slice(1,-1), to:points.at(-1)})
    } else if (wait) {
      program.push({kind:'wait', duration:ms(wait[1],wait[2])})
    } else return null
    lastPoint = points.at(-1) ?? lastPoint
  }
  return JSON.stringify(program)
}

export async function runMouseGesture(action, source, target, {move, down, up, scroll, guard, signal,
  slide = () => {}, pause = delay}) {
  const wait = async ms => {
    await pause(ms, undefined, {signal})
    guard()
  }
  if (action.kind === 'wait') return wait(action.duration)
  if (action.kind === 'drag' && !action.via?.length && nearPoint(source, target, 4)) throw new Error('mouse_same_point')
  guard()
  await move(source)
  guard()
  if (action.kind === 'move') return
  if (action.kind === 'scroll') return scroll(action.y, action.x)

  const count = action.kind === 'triple' ? 3 : action.kind === 'double' ? 2 : 1
  for (let index = 1; index <= count; index++) {
    guard()
    await down(action.button, index)
    try {
      if (action.kind === 'drag') {
        let start = source
        for (const end of [...(action.via ?? []), target]) {
          const distance = Math.hypot(start.x - end.x, start.y - end.y)
          const steps = Math.max(7, Math.min(48, Math.ceil(distance / 28)))
          for (let step = 1; step <= steps; step++) {
            await wait(24)
            const point = {
              x: Math.round(start.x + (end.x - start.x) * step / steps),
              y: Math.round(start.y + (end.y - start.y) * step / steps),
            }
            await move(point)
            slide(point)
          }
          start = end
        }
        await wait(60)
      } else {
        let remaining = action.kind === 'hold' ? action.duration : 36
        while (remaining > 0) {
          const chunk = Math.min(40, remaining)
          await wait(chunk)
          remaining -= chunk
        }
      }
    } finally {
      // 取消不会跳过松键。助手断开管道时还有本机的最后一次释放。
      await up()
    }
    if (index < count) await wait(58)
  }
}

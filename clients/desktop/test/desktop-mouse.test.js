import assert from 'node:assert/strict'
import test from 'node:test'
import { containsPoint, localMouseProgram, mouseProgram, mouseRequest, runMouseGesture } from '../desktop-mouse.js'
import { mousePlatform } from '../desktop-mouse-native.js'

const origin = {x: -120, y: 420}
const destination = {x: 320, y: 450}

function fakeMouse() {
  const events = []
  const device = Object.fromEntries(['move', 'down', 'up', 'scroll', 'slide'].map(method =>
    [method, async (...args) => events.push([method, ...args])]))
  return {events, ...device, guard() {}, pause: async () => {}}
}

test('takes one local gesture with a valid mouse button or bounded scroll', () => {
  assert.throws(() => mouseRequest({kind: 'script', aim: 'screen'}), /mouse_invalid/)
  assert.throws(() => mouseRequest({kind: 'click', aim: 'cursor', button: 5}), /mouse_invalid/)
  assert.throws(() => mouseRequest({kind: 'hold', aim: 'cursor', button: 0, duration: 60_000}), /mouse_invalid/)
  assert.throws(() => mouseRequest({kind: 'scroll', aim: 'screen', direction: 'right', steps: 21}), /mouse_invalid/)
  const scroll = mouseRequest({kind: 'scroll', aim: 'screen', direction: 'left', steps: 6})
  assert.deepEqual([scroll.y, scroll.x], [0, -6])
  assert.equal(containsPoint({x: -1920, y: -1080, width: 1920, height: 1080}, origin), false)
  assert(containsPoint({x: -1920, y: 0, width: 1920, height: 1080}, origin))
  assert.equal(mousePlatform('linux', {XDG_SESSION_TYPE: 'wayland', DISPLAY: ':1'}), 'mouse_wayland_unavailable')
})

test('keeps the chosen button and click number for each member of a native double click', async () => {
  const port = fakeMouse()
  await runMouseGesture(mouseRequest({kind: 'double', aim: 'screen', button: 0}), origin, null, port)
  assert.deepEqual(port.events, [['move', origin], ['down', 0, 1], ['up'], ['down', 0, 2], ['up']])
})

test('mouse takeover during a drag releases the button and sends no further moves', async () => {
  const port = fakeMouse()
  port.slide = () => { port.guard = () => { throw new Error('mouse_cursor_moved') } }
  const cancel = { ...port, guard: () => port.guard() }
  await assert.rejects(
    runMouseGesture(mouseRequest({kind: 'drag', aim: 'cursor', button: 2}), origin, destination, cancel),
    /mouse_cursor_moved/,
  )
  assert.deepEqual(port.events.map(event => event[0]), ['move', 'down', 'move', 'up'])
  assert.deepEqual(port.events[1], ['down', 2, 1])
})

test('drag sends system motion while held and drops at the exact second point', async () => {
  const port = fakeMouse()
  await runMouseGesture(mouseRequest({kind: 'drag', aim: 'screen', button: 1}), origin, destination, port)
  assert.deepEqual(port.events.slice(0, 2), [['move', origin], ['down', 1, 1]])
  assert.deepEqual(port.events.slice(-3), [['move', destination], ['slide', destination], ['up']])
})

test('程序拖拽经过指定弯道并且只按下、松开各一次', async () => {
  const [drag, wait] = mouseProgram(JSON.stringify([
    {kind:'drag', button:0, at:[-120,420], via:[[60,260]], to:[320,450]},
    {kind:'wait', duration:200},
  ]))
  const port = fakeMouse()
  await runMouseGesture(drag, drag.source, drag.target, port)
  await runMouseGesture(wait, undefined, undefined, port)
  assert.equal(port.events.filter(event => event[0] === 'down').length, 1)
  assert.equal(port.events.filter(event => event[0] === 'up').length, 1)
  assert(port.events.some(([kind, point]) => kind === 'move' && point.x === 60 && point.y === 260))
  assert.deepEqual(port.events.at(-3), ['move', destination])
  assert.throws(() => mouseProgram('process.exit()'), /mouse_invalid/)
  assert.throws(() => mouseProgram('[{"kind":"click","at":[10,20],"button":6}]'), /mouse_invalid/)
})

test('本机编排常用坐标命令，复用上一步位置', () => {
  const steps = mouseProgram(localMouseProgram('移到（-20，180），再双击；向下滚动 3 格；等待 500 毫秒'))
  assert.deepEqual(steps.map(step => step.kind), ['move','double','scroll','wait'])
  assert.deepEqual(steps.slice(0, 3).map(step => step.source),
    Array(3).fill({x:-20,y:180}))
  const [drag, hold] = mouseProgram(localMouseProgram('从 (30,40) 拖经 (90,100) 到 (150,40)，然后长按右键 1 秒'))
  assert.deepEqual(drag.via, [{x:90,y:100}])
  assert.deepEqual([hold.button, hold.duration, hold.source], [1, 1000, {x:150,y:40}])
  assert.equal(localMouseProgram('移到(30,40)；点一下屏幕中央的图标'), null)
})

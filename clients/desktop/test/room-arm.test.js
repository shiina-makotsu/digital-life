import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

const source = ['room-objects.js', 'room-arm.js'].map(name =>
  readFileSync(new URL('../room/' + name, import.meta.url), 'utf8')).join('\n')
const { solveRoomArm, roomArmSize, gripHand } = vm.runInNewContext(source +
  '\n;({solveRoomArm, roomArmSize, gripHand})')

const scale = 941 * 0.40 / 570
const shoulder = { x: 750, y: 580 }
const bone = (a, b) => [b.x - a.x, b.y - a.y, (b.z || 0) - (a.z || 0)]

test('上臂和前臂在贴身、伸远及不同握姿下保持骨长和肘部活动范围', () => {
  for (const side of [-1, 1]) {
    for (const name of ['toothbrush', 'deskCup', 'towel']) {
      for (const curl of [0, 0.4, 1]) {
        for (const [x, y] of [[0, 0], [20, -12], [100, 32], [0, 116], [250, -210]]) {
          const target = { x: shoulder.x + x * side, y: shoulder.y + y }
          const { elbow, wrist } = solveRoomArm(shoulder, target, side, scale, gripHand(name, curl), 1)
          const upper = bone(shoulder, elbow)
          const fore = bone(elbow, wrist)
          const lengths = [Math.hypot(...upper), Math.hypot(...fore)]
          assert.ok(Math.abs(lengths[0] - scale * roomArmSize.upper) < 1e-9)
          assert.ok(Math.abs(lengths[1] - scale * roomArmSize.fore) < 1e-9)
          const dot = upper.reduce((sum, value, i) => sum + value * fore[i], 0)
          const bend = Math.acos(dot / lengths[0] / lengths[1])
          assert.ok(bend >= 0.119 && bend <= 2.491, String(bend))
        }
      }
    }
  }
})

test('可达时抓握点贴在物品上，超出距离时手臂停在伸展范围内', () => {
  const target = { x: 656, y: 528 }
  const grip = gripHand('toothbrush', 1)
  const pose = solveRoomArm(shoulder, target, -1, scale, grip)
  const [a, b, c, d] = pose.handMatrix
  const [x, y] = pose.handAnchor.map(value => value * pose.handScale)
  assert.ok(Math.hypot(pose.wrist.x + a * x + c * y - target.x,
    pose.wrist.y + b * x + d * y - target.y) < 1e-9)
  const far = solveRoomArm(shoulder, { x: 390, y: 528 }, -1, scale, grip)
  assert.ok(far.contact.x > 610)
})

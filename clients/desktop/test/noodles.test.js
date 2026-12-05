import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

import { lifeSnapshot } from '../room/projection.js'

const source = readFileSync(new URL('../room/noodles.js', import.meta.url), 'utf8')
const { noodlePhase, drawNoodleProps } = vm.runInNewContext(`${source}\n;({ noodlePhase, drawNoodleProps })`)

test('泡面阶段按核心的到期时间衔接，各阶段都能绘制', () => {
  const start = Date.parse('2026-12-05T04:00:00Z')
  const end = start + 180000
  const view = lifeSnapshot({
    projection_version: 1, character_id: 'example', next_cursor: 'cursor',
    state_revision: 1, world_time: new Date(start).toISOString(), observed_at: new Date(start).toISOString(),
    runtime_status: 'running', sleep_phase: 'awake', has_more: false, events: [],
    primary_activity: {
      kind: 'prepare_noodles', status: 'running',
      noodle_timeline: { starts_at: new Date(start).toISOString(), ends_at: new Date(end).toISOString() },
    },
  }, 'example')
  let time = start
  const rendered = []
  const ctx = new Proxy({}, {
    get: (_target, property) => (...args) => {
      assert.ok(args.every(value => typeof value !== 'number' || Number.isFinite(value)), property)
      rendered.push(property)
    },
  })
  const keys = []
  while (time < end) {
    const phase = noodlePhase(view, time)
    keys.push(phase.key)
    drawNoodleProps(ctx, phase, { cursor: 1, bedroom: true, progress: 0.7 })
    assert.ok(phase.until > time)
    time = Math.ceil(phase.until)
  }
  assert.deepEqual(keys, ['bowl', 'tear', 'cake', 'season', 'water', 'cover', 'uncover', 'drain'])
  assert.ok(rendered.includes('roundRect'))

  view.activity = { ...view.activity, kind: 'eat_noodles', noodle_timeline: { start: end, end: end + 300000 } }
  const eating = noodlePhase(view, end)
  const discard = noodlePhase(view, eating.until)
  assert.equal(eating.key, 'eat')
  assert.equal(discard.key, 'discard')
  drawNoodleProps(ctx, eating, { cursor: 2, bedroom: true, progress: 0.8 })
  drawNoodleProps(ctx, discard, { cursor: 2, bedroom: false, progress: 1 })
  assert.equal(noodlePhase({ ...view, sleep_phase: 'sleeping' }, end), null)
  assert.equal(noodlePhase({ ...view, activity: { ...view.activity, status: 'paused' } }, end), null)
})

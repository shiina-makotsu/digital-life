import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

import { lifeSnapshot } from '../room/projection.js'

const source = readFileSync(new URL('../room/noodles.js', import.meta.url), 'utf8')
const { noodlePhase, drawNoodleProps } = vm.runInNewContext(`${source}\n;({ noodlePhase, drawNoodleProps })`)

test('汤面保留汤底，干捞面沥水后拌料，两种沿用原包装', () => {
  const soup = { id: 'master-kong-pickled-mustard', name: '康师傅老坛酸菜牛肉面', package: 'bag', drain: false, sachet: true }
  const dry = { id: 'indomie-mi-goreng', name: 'Indomie 原味捞面', package: 'bag', drain: true, sachet: true }
  const start = Date.parse('2026-12-05T04:00:00Z')
  const end = start + 180000
  const view = lifeSnapshot({
    projection_version: 1, character_id: 'example', next_cursor: 'cursor',
    state_revision: 1, world_time: new Date(start).toISOString(), observed_at: new Date(start).toISOString(),
    runtime_status: 'running', sleep_phase: 'awake', has_more: false, events: [],
    primary_activity: {
      kind: 'prepare_noodles', status: 'running',
      noodle_timeline: { starts_at: new Date(start).toISOString(), ends_at: new Date(end).toISOString(), product: soup },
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
  assert.deepEqual(view.activity.noodle_timeline.product, soup)
  for (const [product, expected] of [
    [soup, ['bowl', 'tear', 'cake', 'season', 'water', 'cover', 'uncover']],
    [dry, ['bowl', 'tear', 'cake', 'water', 'cover', 'vent', 'drain', 'uncover', 'season']],
  ]) {
    time = start
    const keys = []
    view.activity.noodle_timeline.product = product
    while (time < end) {
      const phase = noodlePhase(view, time)
      keys.push(phase.key)
      assert.equal(phase.product.id, product.id)
      drawNoodleProps(ctx, phase, { cursor: 1, bedroom: true, progress: 0.7 })
      assert.ok(phase.until > time)
      time = Math.ceil(phase.until)
    }
    assert.deepEqual(keys, expected)
  }
  assert.ok(rendered.includes('roundRect'))

  view.activity = { ...view.activity, kind: 'eat_noodles', noodle_timeline: { start: end, end: end + 300000, product: dry } }
  const eating = noodlePhase(view, end)
  const discard = noodlePhase(view, eating.until)
  assert.equal(eating.key, 'eat')
  assert.equal(discard.key, 'discard')
  assert.equal(discard.product.id, dry.id)
  drawNoodleProps(ctx, eating, { cursor: 2, bedroom: true, progress: 0.8 })
  drawNoodleProps(ctx, discard, { cursor: 2, bedroom: false, progress: 1 })
  assert.equal(noodlePhase({ ...view, sleep_phase: 'sleeping' }, end), null)
  assert.equal(noodlePhase({ ...view, activity: { ...view.activity, status: 'paused' } }, end), null)
})

test('合味道使用预置配料，飞碟炒面从沥水孔倒水后揭盖拌料', () => {
  const start = 1000
  const end = start + 180000
  const snapshot = {
    sleep_phase: 'awake',
    activity: { kind: 'prepare_noodles', status: 'running', noodle_timeline: { start, end } },
  }
  for (const [product, time, expected] of [
    [{ id: 'nissin-cup-seafood', package: 'cup', drain: false, sachet: false }, 0.22, '露出面饼和预置配料'],
    [{ id: 'nissin-ufo-beef', package: 'tray', drain: true, sachet: true }, 0.82, '撕开沥水孔封膜'],
    [{ id: 'nissin-ufo-beef', package: 'tray', drain: true, sachet: true }, 0.9, '从沥水孔倒水'],
    [{ id: 'nissin-ufo-beef', package: 'tray', drain: true, sachet: true }, 0.92, '沥完水，揭开碗盖'],
    [{ id: 'nissin-ufo-beef', package: 'tray', drain: true, sachet: true }, 0.95, '倒入酱料拌匀'],
  ]) {
    snapshot.activity.noodle_timeline.product = product
    assert.equal(noodlePhase(snapshot, start + (end - start) * time).label, expected)
  }
})

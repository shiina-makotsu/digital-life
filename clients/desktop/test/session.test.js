import assert from 'node:assert/strict'
import { test } from 'node:test'
import { connectionConfig, followRoom, projectState, stateChanges } from '../session.js'

const config = connectionConfig({ DL_DESKTOP_TOKEN: 'x'.repeat(32) })
const fixture = {
  character_id: config.character,
  world_time: '2026-12-04T08:00:00+08:00',
  observed_at: '2026-12-04T00:00:00Z',
  world_timezone: 'Asia/Shanghai',
  runtime_status: 'running',
  sleep: { phase: 'awake' },
  activity: { kind: 'read', status: 'running', result_summary: 'private note' },
  state_revision: 2,
  event_cursor: 'cursor-2',
}

test('room projection keeps only display fields and rejects another character', () => {
  const projected = projectState({ ...fixture, access_token: 'private' }, config.character)
  assert.deepEqual(projected.activity, { kind: 'read', status: 'running' })
  assert.equal(projected.state_revision, 2)
  assert.equal(projected.room_id, 'room-one')
  assert.equal('event_cursor' in projected, false)
  assert.equal('access_token' in projected, false)
  assert.throws(() => projectState(fixture, 'someone-else'), /invalid_snapshot/)
  assert.throws(() => connectionConfig({ DL_DESKTOP_URL: 'http://example.com' }), /loopback_required/)
})

test('SSE reads fragmented events and passes through only state revisions', async () => {
  const fragments = ['id: raw-cursor\r', '\ndata: {"state_revision":2,\r\n',
    'data: "data":{"private":"secret"}}\r\n\r', '\n: heartbeat\n\n',
    'data: {"data":{}}\n\ndata: {"state_revision":3}\n\n']
  const source = (async function* () {
    for (const fragment of fragments) yield Buffer.from(fragment)
  })()
  assert.deepEqual(await Array.fromAsync(stateChanges(source)), [2, 3])
})

test('stale events do not re-read the state, and denied access drops cached data', async () => {
  const seen = []
  let states = 0
  const mock = async (url, options) => {
    assert.equal(options.redirect, 'error')
    assert.equal(options.headers.Authorization, `Bearer ${config.token}`)
    if (url.endsWith('/state')) {
      states += 1
      if (states === 1) return Response.json(fixture)
      if (states === 2) return Response.json({ ...fixture, state_revision: 4, event_cursor: 'cursor-4' })
      return new Response(null, { status: 403 })
    }
    assert.equal(options.headers['Last-Event-ID'], 'cursor-2')
    return new Response([2, 4, 3, 5].map((state_revision) => `data: ${JSON.stringify({ state_revision })}\n\n`).join(''), {
      headers: { 'content-type': 'text/event-stream' },
    })
  }
  await followRoom(config, (view) => seen.push([view.connection, view.snapshot?.state_revision]), new AbortController().signal, mock)
  assert.equal(states, 3)
  assert.deepEqual(seen, [['connecting', undefined], ['connected', 2], ['connected', 4], ['denied', undefined]])
})

test('an expired cursor reconnects with a fresh snapshot and resume cursor', async () => {
  const controller = new AbortController()
  const cursors = []
  const seen = []
  let states = 0
  const mock = async (url, options) => {
    if (url.endsWith('/state')) {
      states += 1
      return Response.json({ ...fixture, state_revision: states + 1, event_cursor: `cursor-${states + 1}` })
    }
    cursors.push(options.headers['Last-Event-ID'])
    if (cursors.length === 1) return new Response(null, { status: 410 })
    controller.abort()
    return new Response(': ready\n\n', { headers: { 'content-type': 'text/event-stream' } })
  }
  await followRoom(config, (view) => seen.push([view.connection, view.snapshot?.state_revision]), controller.signal, mock)
  assert.deepEqual(cursors, ['cursor-2', 'cursor-3'])
  assert.deepEqual(seen, [['connecting', undefined], ['connected', 2], ['disconnected', 2], ['connected', 3]])
})

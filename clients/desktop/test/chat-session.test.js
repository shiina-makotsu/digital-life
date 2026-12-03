import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createFixtureChat } from '../chat-session.js'

const env = { DL_FIXTURE_DESKTOP_TOKEN: 'synthetic-fixture-desktop-token-000' }
const signal = new AbortController().signal

test('fixture chat is opt-in and a send retry preserves the message identity and payload', async () => {
  assert.equal(createFixtureChat({}, signal), null)
  assert.equal(createFixtureChat({ ...env, DL_DESKTOP_CHARACTER_ID: 'other-character' }, signal), null)
  assert.throws(() => createFixtureChat({ ...env, DL_DESKTOP_URL: 'https://example.com' }, signal))
  const requests = []
  const session = createFixtureChat(env, signal, async (url, options) => {
    assert.equal(url, 'http://127.0.0.1:8765/v1/characters/test-roommate/messages/inbound')
    assert.equal(options.headers.Authorization, `Bearer ${env.DL_FIXTURE_DESKTOP_TOKEN}`)
    requests.push(JSON.parse(options.body))
    return requests.length === 1 ? new Response(null, { status: 503 }) : Response.json({ event_id: 'fixture-event' })
  })
  const message = { id: 'b7a73178-d0bd-4b26-b377-abe74167ff81', at: '2026-12-03T01:00:00.000Z', text: '合成测试' }
  await assert.rejects(session.send(message), /unavailable/)
  await session.send(message)
  assert.deepEqual(requests[0], requests[1])
  assert.equal(requests[0].channel_id, 'sim-desktop-account')
  assert.equal(requests[0].conversation_id, 'sim-desktop-private')
})

test('a rejected begin never supplies reply text to the renderer', async () => {
  const item = { channel_id: 'sim-desktop-account', conversation_id: 'sim-desktop-private',
    delivery_id: 'test-reply', lease_id: 'test-lease', content: { text: 'synthetic' } }
  const paths = []
  const session = createFixtureChat(env, signal, async (url) => {
    paths.push(url)
    return url.endsWith('/claim') ? Response.json({ deliveries: [item] }) : new Response(null, { status: 409 })
  })
  await assert.rejects(session.receive(), /conflict/)
  await assert.rejects(session.acknowledge('test-reply'), /invalid/)
  assert.equal(paths.length, 2)
  assert.match(paths[1], /\/test-reply\/begin$/)
})

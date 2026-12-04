import assert from 'node:assert/strict'
import test from 'node:test'
import { followLife, lifeSnapshot, pluginConfig } from '../life.js'

const pet = 'p'.repeat(32)
const wall = 'w'.repeat(32)
const config = pluginConfig({ DL_DESKTOP_PET_TOKEN: pet }, 'desktop')
const raw = (revision, overrides) => ({
  projection_version: 1, character_id: 'test-roommate', state_revision: revision,
  world_time: '2026-12-03T18:00:00+08:00', observed_at: '2026-12-03T10:00:00Z',
  world_timezone: 'Asia/Shanghai', runtime_status: 'running', sleep_phase: 'awake',
  events: [], primary_activity: { kind: 'game', status: 'running', game: {
    app: 'lane_dodge', frame: revision, total: 48, lane: 1, blocked_lane: 0,
    hand_inputs: 1, collisions: 0, private_data: 'must stay out of renderer',
  } },
  has_more: false, next_cursor: `cursor-${revision}`, ...overrides,
})

test('桌宠和壁纸分别使用独立的连接凭证与同一个生活快照格式', () => {
  const env = { DL_DESKTOP_PET_TOKEN: pet, DL_LIFE_WALLPAPER_TOKEN: wall, DL_FIXTURE_READER_TOKEN: 'r'.repeat(32) }
  assert.equal(pluginConfig(env, 'desktop').token, pet)
  assert.equal(pluginConfig(env, 'wallpaper').token, wall)
  assert.equal(pluginConfig({ ...env, DL_LIFE_WALLPAPER_TOKEN: '' }, 'wallpaper'), null)
  const room = lifeSnapshot(raw(3), config.character)
  assert.equal(room.activity.game.frame, 3)
  assert.equal(room.activity.game.private_data, undefined)
  assert.deepEqual(lifeSnapshot(raw(3), pluginConfig(env, 'wallpaper').character), room)
})

test('续读游标失效时更新快照，关闭插件即清除画面并停止轮询', async () => {
  const received = []
  const after = []
  const responses = [Response.json(raw(1)), new Response(null, { status: 410 }),
    Response.json(raw(2)), new Response(null, { status: 403 })]
  await followLife(config, (view) => received.push(view), AbortSignal.timeout(3000), {
    interval: 2,
    fetchApi: async (url, options) => {
      assert.equal(options.headers.Authorization, `Bearer ${pet}`)
      after.push(new URL(url).searchParams.get('after'))
      return responses.shift()
    },
  })
  assert.deepEqual(after, [null, 'cursor-1', null, 'cursor-2'])
  assert.deepEqual(received.map((view) => [view.connection, view.snapshot?.state_revision]), [
    ['connecting', undefined], ['connected', 1], ['connected', 2], ['denied', undefined],
  ])
})

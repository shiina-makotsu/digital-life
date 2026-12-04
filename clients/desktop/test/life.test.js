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

test('壁纸在角色版本不变时刷新场景，并在场景关闭时丢弃旧背景', async () => {
  const wallpaper = pluginConfig({DL_LIFE_WALLPAPER_TOKEN: wall}, 'wallpaper')
  const received = []
  const png = Buffer.from('synthetic-room-picture')
  const {createHash} = await import('node:crypto')
  const digest = createHash('sha256').update(png).digest('hex')
  const scene = {
    scene_id: 'room', name: '测试房间', revision: 2,
    sprite_scale: 34, asset: {digest, width: 320, height: 180},
    anchors: Object.fromEntries(['center', 'desk', 'counter', 'rest'].map(key => [key, {x: 50, y: 80}])),
  }
  const replies = [Response.json(raw(3, {scene: {...scene, revision: 1, asset: null}})),
    Response.json(raw(3, {scene})), Response.json(raw(3, {scene: null})), new Response(null, {status: 403})]
  let calls = 0
  await followLife(wallpaper, value => received.push(value), AbortSignal.timeout(3000), {
    interval: 2, fetchApi: async (url, options) => {
      assert.equal(options.headers.Authorization, 'Bearer ' + wall)
      if (!url.includes('/scene-assets/')) return replies.shift()
      assert(url.endsWith(digest))
      calls += 1
      return new Response(png, {headers: {'Content-Type': 'image/webp'}})
    },
  })
  assert.equal(calls, 1)
  const connected = received.filter(value => value.connection === 'connected')
  assert.deepEqual(connected.map(value => value.snapshot.scene?.revision ?? null), [1, 2, null])
  assert.equal(connected[1].scene_image, 'data:image/webp;base64,' + png.toString('base64'))
  assert.equal(connected[2].scene_image, undefined)
})

test('电脑是唯一地点时，壁纸不会下载旧场景图，也不会显示其他地点的任务', async () => {
  const wallpaper = pluginConfig({DL_LIFE_WALLPAPER_TOKEN: wall}, 'wallpaper')
  const picture = {
    scene_id: 'cafe', name: '咖啡馆', revision: 2, sprite_scale: 34,
    asset: {digest: 'a'.repeat(64), width: 320, height: 180},
    anchors: Object.fromEntries(['center', 'desk', 'counter', 'rest'].map(key => [key, {x: 50, y: 80}])),
  }
  const views = []
  const replies = [
    Response.json(raw(3, {environment: 'none', scene: null})),
    Response.json(raw(3, {
      environment: 'desktop', scene: picture,
      background_activities: [{kind: 'boil_water', status: 'running', location_id: 'cafe'}],
    })),
    new Response(null, {status: 403}),
  ]
  await followLife(wallpaper, view => views.push(view), AbortSignal.timeout(3000), {
    interval: 2,
    fetchApi: async url => {
      assert(!url.includes('/scene-assets/'))
      return replies.shift()
    },
  })
  const snapshots = views.filter(view => view.connection === 'connected').map(view => view.snapshot)
  assert.deepEqual(snapshots.map(snapshot => snapshot.environment), ['none', 'desktop'])
  assert.equal(snapshots[1].scene, null)
  assert.deepEqual(snapshots[1].background, [])
})

import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import test from 'node:test'
import { WallpaperHost, wallpaperScene } from '../wallpaper-host.js'
import { WallpaperController } from '../wallpaper-controller.js'

const left = 'C:\\wallpapers\\left.png'
const right = 'C:\\wallpapers\\right.png'
const userChoice = 'C:\\wallpapers\\new-user-choice.png'
const png = Buffer.from('fake-image-for-filesystem-tests')

async function fixture(t) {
  const directory = await mkdtemp(join(tmpdir(), 'dl-wallpaper-test-'))
  t.after(() => rm(directory, { recursive: true, force: true }))
  const screens = new Map([['left', left], ['right', right]])
  const state = { static: true, screens, obscureOutcome: false, beforeWrite: null }
  const port = {
    inspect: async () => ({ static: state.static, monitors: [...screens].map(([id, path]) => ({ id, path, restorable: Boolean(path) })) }),
    replace: async (actions) => {
      state.beforeWrite?.()
      const results = actions.map(({ id, expected, desired }) => {
        if (screens.get(id) !== expected) return { id, status: 'changed' }
        screens.set(id, desired)
        return { id, status: 'applied' }
      })
      if (state.obscureOutcome) throw Error('native process stopped before confirming')
      return results
    },
  }
  return { directory, state, screens, host: new WallpaperHost(directory, port), port }
}

test('系统更换和恢复按屏幕进行，保留用户的新壁纸', async (t) => {
  const { host, state, screens } = await fixture(t)
  assert.deepEqual(await host.apply(png), { code: 'applied', applied: 2 })
  assert.match(screens.get('left'), /frame-[a-f0-9-]+\.png$/)
  state.beforeWrite = () => screens.set('right', userChoice)
  const second = await host.apply(png)
  assert.deepEqual(second, { code: 'partly_applied', applied: 1 })
  state.beforeWrite = null
  assert.equal((await host.apply(png)).applied, 1)
  assert.deepEqual(await host.restore(), { pending: 0 })
  assert.equal(screens.get('left'), left)
  assert.equal(screens.get('right'), userChoice)
  assert.equal(await host.read(), null)
})

test('系统应用后未回执即退出，进程重启能用旧图恢复', async (t) => {
  const { host, state, screens, directory, port } = await fixture(t)
  state.obscureOutcome = true
  await assert.rejects(host.apply(png), /before confirming/)
  const after = new WallpaperHost(directory, port)
  assert((await after.read()).every((display) => display.pending))
  assert.notEqual(screens.get('right'), right)
  state.obscureOutcome = false
  const figure = screens.get('right')
  screens.delete('right')
  assert.deepEqual(await after.restore(), { pending: 1 })
  assert.equal(screens.get('left'), left)
  screens.set('right', figure)
  assert.deepEqual(await after.restore(), { pending: 0 })
  assert.equal(screens.get('right'), right)
})

test('幻灯片和没有可恢复图片的屏幕保持原样', async (t) => {
  const { host, state, screens } = await fixture(t)
  state.static = false
  assert.equal((await host.apply(png)).code, 'static_wallpaper_required')
  assert.equal(screens.get('left'), left)
  state.static = true
  screens.set('left', '')
  assert.equal((await host.apply(png)).applied, 1)
  assert.equal(screens.get('left'), '')
  assert.deepEqual(await host.restore(), { pending: 0 })
})

const state = (frame, kind = 'game') => ({ connection: 'connected', snapshot: {
  character_id: 'fixture', runtime_status: 'running', sleep_phase: 'awake', world_period: 'day',
  activity: { id: kind, kind, status: 'running', game: { frame } },
} })

test('随活动换图，游戏后续帧不会重复修改系统壁纸', async () => {
  const reads = []
  const writes = []
  const controller = new WallpaperController({ apply: async (image) => {
    writes.push(image)
    return { code: 'applied' }
  }, restore: async () => ({ pending: 0 }) }, (snapshot) => {
    const frame = Promise.withResolvers()
    reads.push({ frame, snapshot })
    return frame.promise
  }, () => {}, { minimumInterval: 0 })
  assert.equal(wallpaperScene(state(1).snapshot), wallpaperScene(state(2).snapshot))
  await controller.start()
  controller.update(state(1))
  controller.update(state(2, 'read'))
  reads[0].frame.resolve('old')
  await delay(0)
  assert.deepEqual(writes, [])
  reads[1].frame.resolve('read-image')
  await delay(0)
  controller.update(state(7, 'read'))
  assert.deepEqual(writes, ['read-image'])
  controller.update(state(2))
  controller.pause(true)
  reads[2].frame.resolve('should-not-apply')
  await controller.stop()
  assert.deepEqual(writes, ['read-image'])
})

import assert from 'node:assert/strict'
import { app } from 'electron'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { wallpaperImage } from './wallpaper-renderer.js'
import { WallpaperHost } from './wallpaper-host.js'
import { windowsWallpaper } from './windows-wallpaper.js'

app.on('window-all-closed', () => {})
if (process.platform === 'linux') app.disableHardwareAcceleration()
const roomPath = fileURLToPath(new URL('./room/index.html', import.meta.url))
const baseline = {
  protocol_version: 1, connection: 'connected', snapshot: {
    character_id: 'test-roommate', state_revision: 15, runtime_status: 'running', sleep_phase: 'awake',
    world_period: 'day', world_timezone: 'Asia/Shanghai', world_time: '2026-12-04T08:00:00Z',
    activity: { id: 'synthetic-wallpaper-activity', kind: 'read', status: 'running' },
  },
}

async function nativeRoundTrip(png) {
  const exe = (await readFile('dist/desktop-binary.txt', 'utf8')).trim()
  const port = windowsWallpaper(join(dirname(exe), 'resources', 'app', 'WallpaperBridge.exe'))
  const before = await port.inspect()
  if (!before.static || !before.monitors.some((monitor) => monitor.restorable)) return 'no_restorable_desktop'
  const directory = await mkdtemp(join(tmpdir(), 'Makotsu Windows wallpaper smoke-'))
  const host = new WallpaperHost(directory, port)
  let restored = false
  try {
    const result = await host.apply(png)
    assert.equal(result.code, 'applied')
    assert(result.applied > 0)
  } finally {
    const result = await host.restore()
    restored = result.pending === 0
    if (restored) await rm(directory, { recursive: true, force: true })
    assert(restored, 'Windows should restore the original images')
  }
  const after = await port.inspect()
  const appearance = (view) => view.monitors.map((item) => [item.id, item.path.toLowerCase()]).sort()
  assert.deepEqual(appearance(after), appearance(before))
  return 'applied_and_restored'
}

async function capture(projection) {
  try { return await wallpaperImage(roomPath, projection) }
  catch (error) {
    // 虚拟显示器有时错过第一帧。用新窗口再验一次，持续失败仍由测试报告。
    if (process.platform !== 'linux' || error.message !== 'wallpaper_frame_timeout') throw error
    return wallpaperImage(roomPath, projection)
  }
}

void app.whenReady().then(async () => {
  const reading = await capture(baseline)
  const imported = await capture({ ...baseline,
    scene_image: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAY0lEQVR4nO3PQQ3AIADAQEAtepCDuongcVnSU9DOe/b4s6UDXjWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgfW+sAjTaOuO/AAAAAElFTkSuQmCC',
    snapshot: { ...baseline.snapshot, scene: {
      scene_id: 'smoke-room', name: '导入场景', revision: 2, sprite_scale: 30,
      asset: { digest: 'a'.repeat(64), width: 64, height: 64 },
      anchors: { center: { x: 64, y: 82 }, desk: { x: 58, y: 85 } },
    } },
  })
  const sleeping = await capture({ ...baseline, snapshot: { ...baseline.snapshot,
    sleep_phase: 'sleeping', world_period: 'night', state_revision: 16,
  } })
  assert.equal(reading.subarray(0, 8).toString('hex'), '89504e470d0a1a0a')
  const width = reading.readUInt32BE(16)
  const height = reading.readUInt32BE(20)
  assert(width >= 800 && height >= 450, `Expected a usable wallpaper image, got ${width} × ${height}`)
  assert(!reading.equals(sleeping))
  assert(!reading.equals(imported))
  const output = join('dist', 'acceptance')
  await mkdir(output, { recursive: true })
  await writeFile(join(output, '11-system-wallpaper-frame.png'), reading)
  await writeFile(join(output, '12-system-wallpaper-sleep.png'), sleeping)
  await writeFile(join(output, '13-imported-scene-wallpaper.png'), imported)
  const native = process.platform === 'win32' && process.env.DL_WALLPAPER_COM_ROUND_TRIP === '1'
    ? await nativeRoundTrip(reading) : 'not_enabled'
  await writeFile(join(output, 'wallpaper-acceptance.json'), JSON.stringify({
    source: 'Electron offscreen window', revisions: [15, 16], native, commit: process.env.GITHUB_SHA || null,
  }, null, 2) + '\n')
  console.log(`Wallpaper renderer verified; Windows round trip: ${native}`)
  app.exit(0)
}).catch((error) => {
  console.error(error.message)
  app.exit(1)
})

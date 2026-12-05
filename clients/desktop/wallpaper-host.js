import { randomUUID } from 'node:crypto'
import { mkdir, readFile, readdir, rename, unlink, writeFile } from 'node:fs/promises'
import { join } from 'node:path'

const frameFile = /^frame-[a-f0-9-]{36}\.png$/
const equivalent = (left, right) => typeof left === 'string' && typeof right === 'string'
  && left.toLowerCase() === right.toLowerCase()

export function wallpaperScene(snapshot) {
  if (!snapshot) return null
  const activity = snapshot.activity || {}
  return JSON.stringify([snapshot.character_id, snapshot.runtime_status, snapshot.sleep_phase,
    snapshot.world_period, snapshot.environment, activity.id, activity.kind, activity.status,
    snapshot.background?.includes('boil_water') || false, snapshot.scene === null ? 'off' : snapshot.scene?.scene_id,
    snapshot.scene?.asset?.digest, snapshot.scene?.anchors, snapshot.scene?.sprite_scale,
    snapshot.scene?.bedroom])
}

export class WallpaperHost {
  constructor(root, platform) {
    this.root = root
    this.platform = platform
    this.file = join(root, 'restore.json')
  }

  async read() {
    try {
      const value = JSON.parse(await readFile(this.file, 'utf8'))
      if (value.version !== 1 || !Array.isArray(value.monitors) || value.monitors.some((row) =>
        typeof row.id !== 'string' || typeof row.original !== 'string' || !row.original
        || (row.applied != null && !frameFile.test(row.applied))
        || (row.pending != null && !frameFile.test(row.pending)))) throw new Error('invalid_wallpaper_journal')
      return value.monitors
    } catch (error) {
      if (error.code === 'ENOENT') return null
      throw error
    }
  }

  async record(monitors) {
    await mkdir(this.root, { recursive: true, mode: 0o700 })
    if (monitors.length === 0) {
      await unlink(this.file).catch((error) => { if (error.code !== 'ENOENT') throw error })
    } else {
      const temp = this.file + '.new'
      await writeFile(temp, JSON.stringify({ version: 1, monitors }), { mode: 0o600, flush: true })
      await rename(temp, this.file)
    }
    const held = new Set(monitors.flatMap((display) => [display.applied, display.pending]))
    for (const entry of await readdir(this.root)) {
      if (frameFile.test(entry) && !held.has(entry)) {
        await unlink(join(this.root, entry)).catch(() => {})
      }
    }
  }

  owns(display, current) {
    return [display.applied, display.pending].some((name) => name && equivalent(join(this.root, name), current))
  }

  async apply(png) {
    const view = await this.platform.inspect()
    if (!view.static) return { code: 'static_wallpaper_required', applied: 0 }
    let monitors = await this.read()
    if (!monitors) {
      // Windows 上每个屏幕可能有不同壁纸。无法保存的屏幕不进入变更范围。
      monitors = view.monitors.filter((item) => item.restorable).map((item) => ({
        id: item.id, original: item.path, applied: null, pending: null, released: false,
      }))
    }
    const filename = `frame-${randomUUID()}.png`
    const target = join(this.root, filename)
    const changes = []
    for (const display of monitors) {
      const active = view.monitors.find((item) => item.id === display.id)
      if (!active || display.released) continue
      const expected = display.applied || display.pending ? this.owns(display, active.path)
        : equivalent(display.original, active.path)
      if (!expected) {
        // 用户换过壁纸后不再抢占这个屏幕。下次手动启用时才重新登记。
        display.applied = null
        display.pending = null
        display.released = true
        continue
      }
      if (display.pending && equivalent(join(this.root, display.pending), active.path)) {
        display.applied = display.pending
      }
      display.pending = filename
      changes.push({ id: display.id, expected: active.path, desired: target })
    }
    if (!changes.length) {
      await this.record(monitors)
      return { code: monitors.some((display) => display.released) ? 'user_wallpaper_kept' : 'no_restorable_display', applied: 0 }
    }
    await mkdir(this.root, { recursive: true, mode: 0o700 })
    await writeFile(target, png, { mode: 0o600, flush: true })
    // 先记录新旧两张图，再交给系统。即使进程在系统调用中退出，下次也知道可恢复哪些屏幕。
    await this.record(monitors)
    const changed = await this.platform.replace(changes)
    let applied = 0
    for (const display of monitors) {
      const result = changed.find((item) => item.id === display.id)
      if (display.pending !== filename) continue
      if (result?.status === 'applied') {
        display.applied = filename
        display.pending = null
        applied++
      } else if (result?.status === 'changed' || result?.status === 'unsupported') {
        display.pending = null
      }
      // 失败和收不到回执保留待核实记录，恢复前重新查询系统实际使用的路径。
    }
    await this.record(monitors)
    return { code: applied === changes.length ? 'applied' : applied ? 'partly_applied' : 'apply_unconfirmed', applied }
  }

  async restore() {
    const journal = await this.read()
    if (!journal) return { pending: 0 }
    const view = await this.platform.inspect()
    const pending = []
    const changes = []
    for (const display of journal) {
      if (!display.applied && !display.pending) continue
      const current = view.monitors.find((item) => item.id === display.id)
      if (current && !this.owns(display, current.path)) continue
      pending.push(display)
      if (current && view.static) changes.push({ id: display.id, expected: current.path, desired: display.original })
    }
    const results = changes.length ? await this.platform.replace(changes) : []
    const unresolved = pending.filter((display) => !results.some((result) => result.id === display.id
      && (result.status === 'applied' || result.status === 'changed')))
    await this.record(unresolved)
    return { pending: unresolved.length }
  }
}

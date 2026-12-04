import { wallpaperScene } from './wallpaper-host.js'

export class WallpaperController {
  constructor(host, render, report, { minimumInterval = 8000 } = {}) {
    this.host = host
    this.render = render
    this.report = report
    this.minimumInterval = minimumInterval
    this.active = false
    this.paused = false
    this.latest = null
    this.shown = null
    this.appliedAt = 0
    this.timer = null
    this.work = null
  }

  async start() {
    const result = await this.host.restore()
    if (result.pending) return this.report('restore_pending')
    this.active = true
    this.shown = null
    this.appliedAt = 0
    this.report('awaiting_snapshot')
  }

  update(projection) {
    this.latest = projection?.connection === 'connected' ? projection : null
    this.schedule()
  }

  pause(paused) {
    this.paused = paused
    if (paused) {
      clearTimeout(this.timer)
      this.timer = null
      this.latest = null
    }
    this.schedule()
  }

  schedule() {
    const projection = this.latest
    const scene = wallpaperScene(projection?.snapshot)
    if (!this.active || this.paused || !scene || scene === this.shown || this.timer || this.work) return
    const wait = Math.max(0, this.appliedAt + this.minimumInterval - Date.now())
    if (wait) {
      this.timer = setTimeout(() => {
        this.timer = null
        this.schedule()
      }, wait)
      return
    }
    this.work = this.apply(projection, scene).finally(() => {
      this.work = null
      this.schedule()
    })
  }

  async apply(projection, scene) {
    try {
      const image = await this.render(projection)
      // 渲染期间如果切换活动、休眠或失去授权，丢掉旧图，不提交系统调用。
      if (!this.active || this.paused || wallpaperScene(this.latest?.snapshot) !== scene) return
      const outcome = await this.host.apply(image)
      this.report(outcome.code)
    } catch {
      this.report('wallpaper_unavailable')
    }
    this.shown = scene
    this.appliedAt = Date.now()
  }

  async stop() {
    this.active = false
    this.latest = null
    clearTimeout(this.timer)
    this.timer = null
    await this.work
    const result = await this.host.restore()
    this.report(result.pending ? 'restore_pending' : 'off')
  }
}

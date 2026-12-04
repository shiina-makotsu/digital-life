import { app } from 'electron'
import { join } from 'node:path'
import { WallpaperController } from './wallpaper-controller.js'
import { WallpaperHost } from './wallpaper-host.js'
import { wallpaperImage } from './wallpaper-renderer.js'
import { windowsWallpaper } from './windows-wallpaper.js'

export function startWallpaper(roomPath, report) {
  if (process.platform !== 'win32') return null
  const host = new WallpaperHost(join(app.getPath('userData'), 'life-wallpaper'), windowsWallpaper())
  return new WallpaperController(host, (projection) => wallpaperImage(roomPath, projection), report)
}

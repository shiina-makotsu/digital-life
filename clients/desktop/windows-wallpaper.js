import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

export function windowsWallpaper(executable) {
  const packaged = fileURLToPath(new URL('./WallpaperBridge.exe', import.meta.url))
  const binary = executable || (existsSync(packaged) ? packaged : fileURLToPath(new URL('./dist/native/WallpaperBridge.exe', import.meta.url)))

  function request(action, data = {}) {
    return new Promise((resolve, reject) => {
      const child = spawn(binary, [action], { windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'], signal: AbortSignal.timeout(7000) })
      let output = ''
      child.stdout.setEncoding('utf8')
      child.stdout.on('data', (chunk) => {
        output += chunk
        if (output.length > 128 * 1024) child.kill()
      })
      child.stdin.on('error', () => {})
      child.once('error', () => reject(new Error('windows_wallpaper_unavailable')))
      child.once('close', (code) => {
        try {
          const value = JSON.parse(output.trim())
          if (code !== 0 || value.error) throw new Error()
          resolve(value)
        } catch {
          reject(new Error('windows_wallpaper_unavailable'))
        }
      })
      child.stdin.end(JSON.stringify(data), 'utf8')
    })
  }

  return {
    inspect: () => request('inspect'),
    replace: async (changes) => (await request('replace', { changes })).results,
  }
}

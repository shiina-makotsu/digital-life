import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'
import { join } from 'node:path'

export function mousePlatform(platform = process.platform, env = process.env) {
  if (platform === 'linux') {
    if (env.XDG_SESSION_TYPE === 'wayland' || env.WAYLAND_DISPLAY) return 'mouse_wayland_unavailable'
    if (!env.DISPLAY) return 'mouse_x11_unavailable'
  }
  return ['win32', 'darwin', 'linux'].includes(platform) ? null : 'mouse_unsupported'
}

export function mouseExecutable(resources, pluginDirectory, platform = process.platform) {
  if (platform === 'win32') return join(pluginDirectory, 'DesktopFilesBridge.exe')
  if (platform === 'darwin') return join(resources, '..', 'Helpers', 'DesktopMouseBridge')
  return join(resources, 'app', 'DesktopMouseBridge')
}

export async function openMouseBridge(executable, mode = 'mouse') {
  const child = spawn(executable, [mode], {windowsHide: true, stdio: ['pipe', 'pipe', 'ignore']})
  const lines = createInterface({input: child.stdout, crlfDelay: Infinity})[Symbol.asyncIterator]()
  const closed = new Promise(resolve => child.once('close', resolve))
  child.on('error', () => {})
  child.stdin.on('error', () => {})
  let closing
  const close = () => (closing ??= (async () => {
    child.stdin.end()
    const timer = new AbortController()
    try {
      // 先关输入，让助手释放按钮。正常情况下会立即退出。
      await Promise.race([closed, delay(2000, 'timeout', {signal: timer.signal})])
    } finally { timer.abort() }
  })())

  async function receive() {
    const timer = new AbortController()
    try {
      const line = await Promise.race([
        lines.next(),
        delay(8000, {done: true, timeout: true}, {signal: timer.signal}),
      ])
      if (line.done) throw new Error(line.timeout ? 'mouse_native_timeout' : 'mouse_native_unavailable')
      if (/^mouse_[a-z_]+$/.test(line.value)) throw new Error(line.value)
      return line.value
    } finally { timer.abort() }
  }

  async function send(command, ...values) {
    if (closing) throw new Error('mouse_native_unavailable')
    child.stdin.write([command, ...values].join(' ') + '\n')
    return receive()
  }

  async function ok(command, ...values) {
    if (await send(command, ...values) !== 'ok') throw new Error('mouse_native_unavailable')
  }

  try {
    if (await receive() !== 'ready') throw new Error('mouse_native_unavailable')
    return {
      state: async () => {
        const match = /^point (-?\d+) (-?\d+) ([01])$/.exec(await send('state'))
        if (!match) throw new Error('mouse_native_unavailable')
        return {x: Number(match[1]), y: Number(match[2]), busy: match[3] === '1'}
      },
      move: point => ok('move', point.x, point.y),
      down: (button, count) => ok('down', button, count),
      up: () => ok('up'),
      scroll: (y, x) => ok('wheel', y, x),
      close,
    }
  } catch (error) {
    await close()
    throw error
  }
}

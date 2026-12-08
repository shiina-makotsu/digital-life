// 真实文件操作只接受本机界面列出的短期对象 ID，核对对象后再执行。
import { spawn } from 'node:child_process'
import { createHash, randomUUID } from 'node:crypto'
import { createReadStream } from 'node:fs'
import { lstat, readdir, realpath } from 'node:fs/promises'
import { basename, dirname, extname, join, resolve } from 'node:path'

const launchable = new Set([
  '.exe', '.com', '.app', '.lnk', '.url', '.desktop', '.msi', '.cmd', '.bat',
  '.ps1', '.scr', '.pif', '.sh', '.command', '.jar', '.appimage',
])
const maxItems = 512

const failure = (code) => new Error(code)

function pathKey(path, platform) {
  const normal = resolve(path)
  return platform === 'win32' ? normal.toLowerCase() : normal
}

function itemKind(name, stat, platform) {
  if (launchable.has(extname(name).toLowerCase())
      || (platform !== 'win32' && stat.isFile() && (stat.mode & 0o111n) !== 0n)) return 'program'
  return stat.isDirectory() ? 'directory' : 'file'
}

function identity(stat) {
  return [stat.dev, stat.ino, stat.birthtimeNs].join('/')
}

function sameIdentity(stat, id) {
  return (stat.isFile() || stat.isDirectory()) && !stat.isSymbolicLink() && identity(stat) === id
}

async function walkable(root, entry) {
  try {
    const path = join(root, entry.name)
    const stat = await lstat(path, {bigint: true})
    if (!stat.isFile() && !stat.isDirectory()) return null
    return {path, stat}
  } catch (error) {
    if (error.code !== 'ENOENT') throw error
    return null
  }
}

const pointValue = point => point && Number.isInteger(point.x) && Number.isInteger(point.y)
  && Math.abs(point.x) < 100_000 && Math.abs(point.y) < 100_000

function desktopIconKey(path, suppliedRoot, root, platform) {
  // Explorer 和 Node 可能对用户目录使用不同别名，例如短路径和已解析的桌面路径。
  const parent = pathKey(dirname(path), platform)
  if (parent === pathKey(suppliedRoot, platform)) return pathKey(join(root, basename(path)), platform)
  return pathKey(path, platform)
}

export class DesktopFiles {
  #items = new Map()

  constructor(root, {platform = process.platform, shell, layout, moveFile, launch = startProgram}) {
    this.root = root
    this.platform = platform
    this.shell = shell
    this.layout = layout
    this.moveFile = moveFile
    this.launch = launch
  }

  async list() {
    const root = await realpath(this.root)
    const files = (await readdir(root, {withFileTypes: true}))
      .filter(entry => !entry.name.startsWith('.') && entry.name.toLowerCase() !== 'desktop.ini'
        && (entry.isFile() || entry.isDirectory()))
      .sort((left, right) => left.name.localeCompare(right.name, 'zh-CN', {numeric: true}))
    const layout = await this.layout?.list().catch(() => null)
    const icons = new Map((layout?.items || []).filter(item => typeof item.path === 'string' && pointValue(item.point))
      .map(item => [desktopIconKey(item.path, this.root, root, this.platform), item.point]))
    const items = new Map()
    for (const entry of files.slice(0, maxItems)) {
      const file = await walkable(root, entry)
      if (!file) continue
      const id = randomUUID()
      const point = icons.get(pathKey(file.path, this.platform)) ?? null
      const kind = itemKind(entry.name, file.stat, this.platform)
      const view = {id, name: entry.name, kind, positioned: Boolean(point),
        canPlace: Boolean(point && layout?.canPlace), canMove: Boolean(this.moveFile),
        canRun: this.canRun(entry.name, file.stat, kind)}
      items.set(id, {root, path: file.path, identity: identity(file.stat), point, view})
    }
    this.#items = items
    return {items: [...items.values()].map(item => item.view), truncated: files.length > maxItems,
      usesDesktopIcons: Boolean(layout), canPlace: Boolean(layout?.canPlace)}
  }

  canRun(name, stat, kind) {
    if (kind !== 'program') return false
    const extension = extname(name).toLowerCase()
    if (this.platform === 'win32') return stat.isFile() && ['.exe', '.com'].includes(extension)
    if (this.platform === 'darwin' && extension === '.app') return stat.isDirectory()
    return stat.isFile() && (stat.mode & 0o111n) !== 0n && !['.lnk', '.url', '.desktop'].includes(extension)
  }

  async item(id) {
    const item = this.#items.get(id)
    if (!item || pathKey(await realpath(this.root), this.platform) !== pathKey(item.root, this.platform)) {
      throw failure('desktop_item_changed')
    }
    const stat = await lstat(item.path, {bigint: true}).catch(() => null)
    if (!stat || !sameIdentity(stat, item.identity)
      || itemKind(item.view.name, stat, this.platform) !== item.view.kind) throw failure('desktop_item_changed')
    return item
  }

  nearest(point, {min = 0, max = Infinity} = {}) {
    let match
    let distance = max
    for (const item of this.#items.values()) {
      if (!item.point) continue
      const length = Math.hypot(item.point.x - point.x, item.point.y - point.y)
      if (length >= min && length < distance) {
        match = item.view
        distance = length
      }
    }
    return match
  }

  async position(item) {
    if (!item.point) return null
    const fresh = await this.layout?.list().catch(() => null)
    const matched = fresh?.items.find(candidate =>
      typeof candidate.path === 'string'
        && desktopIconKey(candidate.path, this.root, item.root, this.platform) === pathKey(item.path, this.platform))
    if (!pointValue(matched?.point)) throw failure('desktop_icon_unavailable')
    return matched.point
  }

  async programDigest(item) {
    const stat = await lstat(item.path, {bigint: true})
    if (!sameIdentity(stat, item.identity) || !stat.isFile() || stat.size > 256n * 1024n * 1024n) {
      throw failure('desktop_program_pin_unsupported')
    }
    const cipher = createHash('sha256')
    for await (const chunk of createReadStream(item.path)) cipher.update(chunk)
    const after = await lstat(item.path, {bigint: true})
    if (!sameIdentity(after, item.identity) || stat.mtimeNs !== after.mtimeNs || stat.size !== after.size) {
      throw failure('desktop_item_changed')
    }
    return cipher.digest('hex')
  }

  async execute({id, kind, targetId, point, programDigest}) {
    const item = await this.item(id)
    switch (kind) {
      case 'open':
        if (await this.shell.openPath(item.path)) throw failure('desktop_open_failed')
        break
      case 'run':
        if (!item.view.canRun) throw failure('desktop_run_unsupported')
        if (programDigest && await this.programDigest(item) !== programDigest) throw failure('desktop_program_changed')
        if (this.platform === 'darwin' && item.path.toLowerCase().endsWith('.app')) {
          if (await this.shell.openPath(item.path)) throw failure('desktop_open_failed')
        } else {
          await this.launch(item.path, item.root)
        }
        break
      case 'trash':
        await this.shell.trashItem(item.path).catch(() => { throw failure('desktop_trash_failed') })
        break
      case 'place':
        if (!item.view.canPlace || !pointValue(point)) throw failure('desktop_place_unsupported')
        await this.layout.place(item.path, point)
        break
      case 'move': {
        if (!item.view.canMove || id === targetId) throw failure('desktop_move_unsupported')
        const target = await this.item(targetId)
        if (target.view.kind !== 'directory') throw failure('desktop_move_unsupported')
        await this.moveFile(item.path, join(target.path, item.view.name))
        break
      }
      default: throw failure('desktop_action_unsupported')
    }
    return {kind, name: item.view.name, at: new Date().toISOString()}
  }
}

function startProgram(path, root) {
  return new Promise((done, fail) => {
    // 启动用户点选的程序，使用绝对路径和固定空参数，不经过命令解释器。
    const child = spawn(path, [], {cwd: root, detached: true, shell: false, stdio: 'ignore'})
    child.once('error', () => fail(failure('desktop_run_failed')))
    child.once('spawn', () => { child.unref(); done() })
  })
}

export function petBesideIcon(bounds, area, point) {
  const margin = 8
  const center = point.x + (point.x < area.x + area.width * .7 ? 82 : -54)
  return {
    x: Math.round(Math.max(area.x, Math.min(center - bounds.width / 2, area.x + area.width - bounds.width))),
    y: Math.round(Math.max(area.y, Math.min(point.y + 44 - bounds.height * .82, area.y + area.height - bounds.height - margin))),
  }
}

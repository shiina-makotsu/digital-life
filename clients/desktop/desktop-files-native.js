import { execFile } from 'node:child_process'
import { lstat } from 'node:fs/promises'
import { dirname } from 'node:path'

function command(executable, args, payload) {
  return new Promise((done, fail) => {
    const child = execFile(executable, args, {
      encoding: 'utf8', timeout: 8000, maxBuffer: 1024 * 1024, windowsHide: true,
    }, (error, stdout) => error ? fail(new Error('desktop_native_unavailable')) : done(stdout))
    child.stdin.on('error', () => {})
    child.stdin.end(payload === undefined ? undefined : JSON.stringify(payload))
  })
}

function checkResponse(response) {
  if (response.status !== 'ok') throw new Error(response.status || 'desktop_native_unavailable')
}

export function windowsFiles(executable, screen) {
  const run = async (action, input) => JSON.parse(await command(executable, [action], input))
  return {
    layout: {
      list: async () => {
        const reply = await run('list')
        return {canPlace: reply.canPlace === true, items: reply.items.map(item => ({
          path: item.path, point: screen.screenToDipPoint(item.point),
        }))}
      },
      place: async (path, point) => checkResponse(await run('place', {path, point: screen.dipToScreenPoint(point)})),
    },
    moveFile: async (source, destination) => checkResponse(await run('move-file', {source, destination})),
  }
}

const macMove = `
ObjC.import('Foundation');
function run(args) {
  const manager = $.NSFileManager.defaultManager;
  const error = Ref();
  const ok = manager.moveItemAtPathToPathError(args[0], args[1], error);
  if (ok) return 'ok';
  return manager.fileExistsAtPath(args[1]) ? 'desktop_move_conflict' : 'desktop_move_failed';
}
`

export function portableMove(platform) {
  if (platform === 'darwin') return async (source, destination) => {
    await sameVolume(source, destination)
    const status = (await command('/usr/bin/osascript', ['-l', 'JavaScript', '-e', macMove, '--', source, destination])).trim()
    checkResponse({status})
  }
  if (platform === 'linux') return async (source, destination) => {
    const original = await sameVolume(source, destination)
    if (await fileAt(destination)) throw new Error('desktop_move_conflict')
    // 不同版本的 GNU mv 在跳过同名目标时可能返回不同的退出码。按结果核对原文件身份。
    await command('/bin/mv', ['-T', '--no-clobber', '--', source, destination]).catch(() => {})
    const [moved, remaining] = await Promise.all([fileAt(destination), fileAt(source)])
    if (moved?.dev === original.dev && moved.ino === original.ino
      && (remaining?.dev !== original.dev || remaining.ino !== original.ino)) return
    throw new Error(moved ? 'desktop_move_conflict' : 'desktop_move_failed')
  }
  return undefined
}

async function sameVolume(source, destination) {
  // Linux 的 mv 只在同一文件系统执行，避免跨卷拷贝失败留下两份。
  const [file, directory] = await Promise.all([
    lstat(source, {bigint:true}), lstat(dirname(destination), {bigint:true}),
  ])
  if (file.dev !== directory.dev) throw new Error('desktop_move_unsupported')
  return file
}


async function fileAt(path) {
  try { return await lstat(path, {bigint:true}) }
  catch (error) {
    if (error.code === 'ENOENT') return null
    throw error
  }
}

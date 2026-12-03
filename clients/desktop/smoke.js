import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

const token = 'synthetic-desktop-fixture-token-0000'
const temporary = await mkdtemp(join(tmpdir(), 'dl-desktop-smoke-'))
const evidenceDirectory = join('dist', 'acceptance')
const screenshots = []
const streams = new Set()
let revision = 1
const sceneGate = Promise.withResolvers()
const fixture = createServer(async (request, response) => {
  if (request.headers.authorization !== `Bearer ${token}`) {
    response.writeHead(403).end()
    return
  }
  if (request.url === '/v1/characters/test-roommate/state') {
    await sceneGate.promise
    response.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify({
      character_id: 'test-roommate', state_revision: revision, event_cursor: `cursor-${revision}`,
      world_time: '2026-12-04T08:30:00+08:00', observed_at: '2026-12-04T00:30:00Z',
      world_timezone: 'Asia/Shanghai', runtime_status: 'running',
      sleep: { phase: 'awake' }, activity: { kind: revision === 1 ? 'read' : 'brew_tea', status: 'running' },
    }))
    return
  }
  if (request.url !== '/v1/characters/test-roommate/event-stream' || request.headers['last-event-id'] !== 'cursor-1') {
    response.writeHead(404).end()
    return
  }
  response.writeHead(200, { 'content-type': 'text/event-stream' })
  response.write(': ready\n\n')
  streams.add(response)
  response.on('close', () => streams.delete(response))
})

let logs = ''
let devtools
let child
function capture(chunk) {
  logs = (logs + chunk).slice(-7000)
  const endpoint = logs.match(/DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)/)
  if (endpoint) devtools = `http://127.0.0.1:${endpoint[1]}`
}

async function eventually(label, callback) {
  const end = Date.now() + 20000
  while (Date.now() < end) {
    if (child?.exitCode !== null) throw new Error(`Electron exited before ${label}\n${logs}`)
    let value
    try { value = await callback() } catch { /* Target may still be loading. */ }
    if (value) return value
    await delay(100)
  }
  throw new Error(`Timed out waiting for ${label}\n${logs}`)
}

async function surface(name) {
  if (!devtools) return
  const response = await fetch(`${devtools}/json/list`, { signal: AbortSignal.timeout(2000) })
  return (await response.json()).find((item) => item.type === 'page' && item.url.endsWith(`?surface=${name}`))
}

async function devtoolsCommand(target, method, params) {
  if (!target) throw new Error(`DevTools target is missing for ${method}`)
  const socket = new WebSocket(target.webSocketDebuggerUrl)
  let timer
  try {
    return await new Promise((resolve, reject) => {
      timer = setTimeout(() => reject(new Error(`${method} timed out`)), 12000)
      socket.addEventListener('open', () => {
        socket.send(JSON.stringify({ id: 1, method, params }))
      })
      socket.addEventListener('message', (message) => {
        const result = JSON.parse(message.data)
        if (result.id !== 1) return
        if (result.error) reject(new Error(`${method}: ${result.error.message}`))
        else resolve(result.result)
      })
      socket.addEventListener('error', () => reject(new Error(`DevTools connection failed for ${method}`)))
      socket.addEventListener('close', () => reject(new Error(`DevTools disconnected during ${method}`)))
    })
  } finally {
    clearTimeout(timer)
    socket.close()
  }
}

async function evaluate(target, expression) {
  const result = await devtoolsCommand(target, 'Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })
  return result?.result?.value
}

async function screenshot(target, file, stateRevision, activity) {
  await devtoolsCommand(target, 'Page.bringToFront')
  let data
  try {
    ({ data } = await devtoolsCommand(target, 'Page.captureScreenshot', { format: 'png', fromSurface: true }))
  } catch (firstError) {
    if (process.platform !== 'linux') throw new Error(`Failed to capture ${file}`, { cause: firstError })
    ({ data } = await devtoolsCommand(target, 'Page.captureScreenshot', { format: 'png', fromSurface: false }))
  }
  const image = Buffer.from(data, 'base64')
  assert.equal(image.subarray(0, 8).toString('hex'), '89504e470d0a1a0a', 'Electron returned an invalid PNG')
  await writeFile(join(evidenceDirectory, file), image)
  screenshots.push({ file, state_revision: stateRevision, activity, width: image.readUInt32BE(16), height: image.readUInt32BE(20) })
}

try {
  await mkdir(evidenceDirectory, { recursive: true })
  fixture.listen(0, '127.0.0.1')
  await once(fixture, 'listening')
  const electron = createRequire(import.meta.url)('electron')
  const launchFlags = process.platform === 'linux' ? ['--disable-gpu'] : []
  child = spawn(electron, [...launchFlags, '--remote-debugging-port=0', '--user-data-dir=' + temporary, '.'], {
    env: { ...process.env, DL_DESKTOP_URL: `http://127.0.0.1:${fixture.address().port}`, DL_DESKTOP_TOKEN: token },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  child.stdout.on('data', capture)
  child.stderr.on('data', capture)
  const pet = await eventually('the pet window', () => surface('pet'))
  const activity = `document.querySelector('#activity')?.textContent`
  const clip = `document.querySelector('#pet-avatar:not([hidden])')?.dataset.clip`
  await eventually('the bundled Makotsu idle before the first snapshot', async () => await evaluate(pet, clip) === 'idle')
  assert.equal(await evaluate(pet, `document.querySelector('#room-title')?.textContent`), 'Makotsu')
  await screenshot(pet, '00-pet-default.png', null, '待机')
  sceneGate.resolve()
  await eventually('the initial activity and active stream', async () => streams.size > 0 && await evaluate(pet, activity) === '看书')
  assert.equal(await evaluate(pet, 'typeof process'), 'undefined')
  await evaluate(pet, `document.querySelector('#open-room').click()`)
  const room = await eventually('the normal room window', () => surface('room'))
  await eventually('the same activity in the room', async () => await evaluate(room, activity) === '看书')
  await eventually('Makotsu reading in both windows', async () => await evaluate(pet, clip) === 'reading' && await evaluate(room, clip) === 'reading')
  await screenshot(pet, '01-pet-reading.png', 1, '看书')
  await screenshot(room, '02-room-reading.png', 1, '看书')
  revision = 2
  for (const stream of streams) stream.write('id: cursor-2\ndata: {"state_revision":2}\n\n')
  await eventually('the updated activity in both windows', async () => await evaluate(pet, activity) === '泡茶' && await evaluate(room, activity) === '泡茶')
  await eventually('Makotsu making tea in both windows', async () => await evaluate(pet, clip) === 'pouring' && await evaluate(room, clip) === 'pouring')
  await screenshot(pet, '03-pet-tea.png', 2, '泡茶')
  await screenshot(room, '04-room-tea.png', 2, '泡茶')
  await writeFile(join(evidenceDirectory, 'acceptance.json'), JSON.stringify({
    phase: 'W8.1', source: 'Electron window contents', fixture: 'desktop smoke SSE',
    platform: process.platform, architecture: process.arch,
    avatar: 'Makotsu atlas',
    commit: process.env.GITHUB_SHA || null, run_id: process.env.GITHUB_RUN_ID || null, screenshots,
  }, null, 2) + '\n')
  console.log('Makotsu appeared before the first snapshot and animated the same activities in both windows. Saved five real window screenshots.')
} finally {
  sceneGate.resolve()
  if (child && child.exitCode === null) {
    child.kill()
    await Promise.race([once(child, 'exit'), delay(5000)])
  }
  for (const stream of streams) stream.end()
  fixture.closeAllConnections()
  fixture.close()
  await rm(temporary, { force: true, recursive: true, maxRetries: 5, retryDelay: 200 })
}

import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdtemp, rm } from 'node:fs/promises'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

const token = 'synthetic-desktop-fixture-token-0000'
const temporary = await mkdtemp(join(tmpdir(), 'dl-desktop-smoke-'))
const streams = new Set()
let revision = 1
const fixture = createServer((request, response) => {
  if (request.headers.authorization !== `Bearer ${token}`) {
    response.writeHead(403).end()
    return
  }
  if (request.url === '/v1/characters/test-roommate/state') {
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

async function evaluate(target, expression) {
  if (!target) return
  const socket = new WebSocket(target.webSocketDebuggerUrl)
  const timer = setTimeout(() => socket.close(), 3000)
  try {
    return await new Promise((resolve) => {
      socket.addEventListener('open', () => {
        socket.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression, returnByValue: true, awaitPromise: true } }))
      })
      socket.addEventListener('message', (message) => {
        const result = JSON.parse(message.data)
        if (result.id === 1) resolve(result.result?.result?.value)
      })
      socket.addEventListener('error', () => resolve(undefined))
      socket.addEventListener('close', () => resolve(undefined))
    })
  } finally {
    clearTimeout(timer)
    socket.close()
  }
}

try {
  fixture.listen(0, '127.0.0.1')
  await once(fixture, 'listening')
  const electron = createRequire(import.meta.url)('electron')
  child = spawn(electron, ['--remote-debugging-port=0', '--user-data-dir=' + temporary, '.'], {
    env: { ...process.env, DL_DESKTOP_URL: `http://127.0.0.1:${fixture.address().port}`, DL_DESKTOP_TOKEN: token },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  child.stdout.on('data', capture)
  child.stderr.on('data', capture)
  const pet = await eventually('the pet window', () => surface('pet'))
  const activity = `document.querySelector('#activity')?.textContent`
  await eventually('the initial activity and active stream', async () => streams.size > 0 && await evaluate(pet, activity) === '看书')
  assert.equal(await evaluate(pet, 'typeof process'), 'undefined')
  await evaluate(pet, `document.querySelector('#open-room').click()`)
  const room = await eventually('the normal room window', () => surface('room'))
  await eventually('the same activity in the room', async () => await evaluate(room, activity) === '看书')
  revision = 2
  for (const stream of streams) stream.write('id: cursor-2\ndata: {"state_revision":2}\n\n')
  await eventually('the updated activity in both windows', async () => await evaluate(pet, activity) === '泡茶' && await evaluate(room, activity) === '泡茶')
  console.log('Two Electron windows displayed the same initial and updated activities.')
} finally {
  if (child && child.exitCode === null) {
    child.kill()
    await Promise.race([once(child, 'exit'), delay(5000)])
  }
  for (const stream of streams) stream.end()
  fixture.closeAllConnections()
  fixture.close()
  await rm(temporary, { force: true, recursive: true, maxRetries: 5, retryDelay: 200 })
}

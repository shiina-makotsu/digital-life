import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'

const token = 'synthetic-desktop-fixture-token-0000'
const chatToken = 'synthetic-desktop-chat-token-000000'
const petToken = 'synthetic-read-only-desktop-pet-0000'
const wallToken = 'synthetic-read-only-wallpaper-000000'
const pluginSmoke = process.argv.includes('--plugins')
const characterPath = '/v1/characters/test-roommate'
const chatChannel = 'sim-desktop-account'
const chatConversation = 'sim-desktop-private'
const delivery = 'rehearsal-reply-1'
const lease = 'rehearsal-lease-1'
const temporary = await mkdtemp(join(tmpdir(), 'dl-desktop-smoke-'))
const evidenceDirectory = join('dist', 'acceptance')
const screenshots = []
const streams = new Set()
let revision = 1
let receivedMessage
let delivered = false
let petEnabled = true
const sceneGate = Promise.withResolvers()
const fixture = createServer(async (request, response) => {
  if (request.method === 'POST') {
    if (request.headers.authorization !== `Bearer ${chatToken}`) return response.writeHead(403).end()
    const chunks = []
    for await (const chunk of request) chunks.push(chunk)
    const body = JSON.parse(Buffer.concat(chunks).toString())
    function json(status, value) {
      response.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(value))
    }
    if (request.url === `${characterPath}/messages/inbound` && body.channel_id === chatChannel
      && body.conversation_id === chatConversation && body.content?.text === '今天泡的是什么茶？') {
      receivedMessage = body.source_event_id
      return json(202, { event_id: 'rehearsal-event-1', duplicate: false })
    }
    if (request.url === `${characterPath}/deliveries/claim` && body.channel_id === chatChannel) {
      return json(200, { deliveries: receivedMessage && !delivered ? [{
        delivery_id: delivery, channel_id: chatChannel, conversation_id: chatConversation, lease_id: lease,
        content: { text: '我看到了。手头这件做完，我再回来聊。' },
      }] : [] })
    }
    if (request.url === `${characterPath}/deliveries/${delivery}/begin` && body.lease_id === lease) {
      return json(200, { delivery_id: delivery, status: 'in_flight', dispatch_by_at: new Date(Date.now() + 5000).toISOString() })
    }
    if (request.url === `${characterPath}/deliveries/${delivery}/receipts` && body.lease_id === lease
      && body.platform_message_id === delivery && body.status === 'delivered') {
      delivered = true
      return json(200, { status: 'delivered' })
    }
    return response.writeHead(404).end()
  }
  const authorization = request.headers.authorization
  if (pluginSmoke && request.url.startsWith(`${characterPath}/life?`)) {
    if (![petToken, wallToken].some((candidate) => authorization === `Bearer ${candidate}`)
      || (!petEnabled && authorization === `Bearer ${petToken}`)) return response.writeHead(403).end()
    await sceneGate.promise
    response.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify({
      projection_version: 1, character_id: 'test-roommate', state_revision: revision,
      world_time: '2026-12-04T18:30:00+08:00', observed_at: '2026-12-04T10:30:00Z',
      world_timezone: 'Asia/Shanghai', runtime_status: 'running', sleep_phase: 'awake',
      primary_activity: revision === 1 ? { kind: 'read', status: 'running' } : {
        kind: 'game', status: 'running', game: {app: 'lane_dodge', frame: 12, total: 48, lane: 1, blocked_lane: 0, collisions: 0, hand_inputs: 5},
      }, events: [], next_cursor: `plugin-cursor-${revision}`, has_more: false,
    }))
    return
  }
  if (authorization !== `Bearer ${token}`) {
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

async function testPlugins() {
  const pet = await eventually('the transparent desktop pet window', () => surface('desktop'))
  const wall = await eventually('the wallpaper preview', () => surface('wallpaper'))
  const clip = `document.querySelector('#pet-avatar:not([hidden])')?.dataset.clip`
  const snapshot = `window.roomDesktop.getProjection().then(x => x.snapshot?.state_revision)`
  await eventually('the front-facing desktop avatar', async () => ['idle','pajamas_idle'].includes(await evaluate(pet, clip)))
  assert.equal(await evaluate(pet, `getComputedStyle(document.querySelector('header')).display`), 'none')
  assert.equal(await evaluate(pet, `getComputedStyle(document.querySelector('.view')).backgroundColor`), 'rgba(0, 0, 0, 0)')
  assert.equal(await evaluate(pet, 'typeof process'), 'undefined')
  await screenshot(pet, '09-desktop-pet.png', null, '桌面待机')
  sceneGate.resolve()
  await eventually('both authorized plugins on the same revision', async () =>
    await evaluate(pet, snapshot) === 1 && await evaluate(wall, snapshot) === 1)
  revision = 2
  await eventually('the wallpaper game board and pet activity', async () =>
    await evaluate(pet, snapshot) === 2 && await evaluate(wall, snapshot) === 2
    && await evaluate(wall, `document.querySelector('#wall-game:not([hidden])')?.getAttribute('aria-label')`) === '游戏第 12 帧，角色在第 2 道')
  await screenshot(wall, '10-wallpaper-preview.png', 2, '内置游戏第 12 帧')
  petEnabled = false
  await eventually('a revoked desktop plugin is hidden while wallpaper stays connected', async () =>
    await evaluate(pet, 'document.hidden') && await evaluate(wall, snapshot) === 2)
  await writeFile(join(evidenceDirectory, 'plugin-acceptance.json'), JSON.stringify({
    phase: 'W8', source: 'Electron window contents', fixture: 'versioned life projection with separate tokens',
    platform: process.platform, architecture: process.arch, commit: process.env.GITHUB_SHA || null,
    run_id: process.env.GITHUB_RUN_ID || null, screenshots,
  }, null, 2) + '\n')
  console.log('Verified the transparent desktop pet and two independently authorized life projections.')
}

try {
  await mkdir(evidenceDirectory, { recursive: true })
  fixture.listen(0, '127.0.0.1')
  await once(fixture, 'listening')
  const packaged = process.argv.includes('--packaged')
  const electron = packaged ? (await readFile('dist/desktop-binary.txt', 'utf-8')).trim() : createRequire(import.meta.url)('electron')
  const softwareRenderer = process.platform === 'linux' || (process.platform === 'darwin' && process.arch === 'x64')
  const launchFlags = softwareRenderer ? ['--disable-gpu'] : []
  child = spawn(electron, [...launchFlags, '--remote-debugging-port=0', '--user-data-dir=' + temporary, ...(packaged ? [] : ['.'])], {
    env: {
      ...process.env, DL_DESKTOP_URL: `http://127.0.0.1:${fixture.address().port}`,
      DL_DESKTOP_TOKEN: token, DL_FIXTURE_DESKTOP_TOKEN: chatToken, DL_DESKTOP_CHARACTER_ID: 'test-roommate',
      DL_DESKTOP_LEGACY_REHEARSAL: pluginSmoke ? '0' : '1',
      DL_DESKTOP_PET_TOKEN: petToken, DL_LIFE_WALLPAPER_TOKEN: wallToken,
      DL_DESKTOP_WALLPAPER_PREVIEW: pluginSmoke ? '1' : '0',
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  child.stdout.on('data', capture)
  child.stderr.on('data', capture)
  if (pluginSmoke) {
    await testPlugins()
  } else {
  const pet = await eventually('the pet window', () => surface('pet'))
  const revisionShown = `document.documentElement.dataset.stateRevision`
  const captionRemoved = `!document.querySelector('.activity, #activity, #noodle-product, #world-time')`
  const clip = `document.querySelector('#pet-avatar:not([hidden])')?.dataset.clip`
  await eventually('the bundled Makotsu idle before the first snapshot', async () => await evaluate(pet, clip) === 'idle')
  assert.equal(await evaluate(pet, `document.querySelector('#room-title')?.textContent`), 'Makotsu')
  await screenshot(pet, '00-pet-default.png', null, '待机')
  sceneGate.resolve()
  await eventually('the initial activity and active stream', async () => streams.size > 0 && await evaluate(pet, revisionShown) === '1')
  assert.equal(await evaluate(pet, 'typeof process'), 'undefined')
  await evaluate(pet, `document.querySelector('#open-room').click()`)
  const room = await eventually('the normal room window', () => surface('room'))
  await eventually('the same revision in the room', async () => await evaluate(room, revisionShown) === '1')
  await eventually('Makotsu reading in both windows', async () => await evaluate(pet, clip) === 'reading' && await evaluate(room, clip) === 'reading')
  assert.equal(await evaluate(pet, captionRemoved), true)
  assert.equal(await evaluate(room, captionRemoved), true)
  await screenshot(pet, '01-pet-reading.png', 1, '看书')
  await screenshot(room, '02-room-reading.png', 1, '看书')
  revision = 2
  for (const stream of streams) stream.write('id: cursor-2\ndata: {"state_revision":2}\n\n')
  await eventually('the updated revision in both windows', async () => await evaluate(pet, revisionShown) === '2' && await evaluate(room, revisionShown) === '2')
  await eventually('Makotsu making tea in both windows', async () => await evaluate(pet, clip) === 'pouring' && await evaluate(room, clip) === 'pouring')
  await screenshot(pet, '03-pet-tea.png', 2, '泡茶')
  await screenshot(room, '04-room-tea.png', 2, '泡茶')
  await evaluate(room, `document.querySelector('#motion-preview').open = true`)
  assert.equal(await evaluate(room, `document.querySelector('#preview-motion').options.length`), 23)
  for (const [pose, file, label] of [
    ['crouched_rest', '06-motion-crouched.png', '蹲坐'],
    ['chair_rest', '07-motion-chair.png', '坐椅子'],
    ['prone_rest', '08-motion-prone.png', '趴着'],
  ]) {
    await evaluate(room, `
      document.querySelector('#preview-motion').value = ${JSON.stringify(pose)};
      document.querySelector('#preview-motion').dispatchEvent(new Event('change'))`)
    await eventually(`previewing ${pose} while the pet still shows the activity`, async () =>
      await evaluate(room, clip) === pose && await evaluate(pet, clip) === 'pouring')
    assert.equal(await evaluate(room, captionRemoved), true)
    assert.equal(await evaluate(room, `document.querySelector('#preview-label:not([hidden])')?.textContent`), `预览 · ${label}`)
    await screenshot(room, file, 2, `动作预览 · ${label}`)
  }
  await evaluate(room, `document.querySelector('#motion-preview').open = false`)
  await eventually('the room leaves preview and returns to the active task', async () => await evaluate(room, clip) === 'pouring')
  assert.equal(await evaluate(room, 'typeof window.desktopChat'), 'undefined')
  await eventually('the opt-in chat action', () => evaluate(room, `!document.querySelector('#open-chat').hidden`))
  await evaluate(room, `document.querySelector('#open-chat').click()`)
  const chat = await eventually('the independent chat window', () => surface('chat'))
  await devtoolsCommand(chat, 'Page.bringToFront')
  await eventually('the chat UI', () => evaluate(chat, `typeof window.desktopChat === 'object' && !document.hidden`))
  assert.equal(await evaluate(chat, 'typeof window.roomDesktop'), 'undefined')
  assert.equal(await evaluate(chat, 'typeof process'), 'undefined')
  await evaluate(chat, `document.querySelector('#draft').value = '今天泡的是什么茶？'; document.querySelector('#composer').requestSubmit()`)
  await eventually('the submitted chat', async () => receivedMessage && await evaluate(chat, `
    document.querySelector('[data-sender="self"]')?.textContent.includes('今天泡的是什么茶？')`))
  await eventually('the displayed reply with a delivery receipt', async () => delivered && await evaluate(chat, `
    document.querySelector('[data-sender="makotsu"]')?.textContent.includes('手头这件做完')`))
  await screenshot(chat, '05-chat-rehearsal.png', null, '合成会话')
  await writeFile(join(evidenceDirectory, 'acceptance.json'), JSON.stringify({
    phase: 'W8.1', source: 'Electron window contents', fixture: 'desktop smoke SSE',
    platform: process.platform, architecture: process.arch,
    avatar: 'Makotsu atlas', chat_fixture: 'desktop synthetic channel HTTP and delivery receipt',
    commit: process.env.GITHUB_SHA || null, run_id: process.env.GITHUB_RUN_ID || null, screenshots,
  }, null, 2) + '\n')
  console.log('Verified default Makotsu, synchronized activities, three motion previews, and independent chat. Saved nine real window screenshots.')
  }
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

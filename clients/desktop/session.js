import { setTimeout as delay } from 'node:timers/promises'

export const projectionVersion = 1

const runtimeStatuses = new Set(['starting', 'running', 'stopping', 'offline', 'recovering', 'unknown'])
const sleepPhases = new Set(['awake', 'sleeping', 'forced_sleep'])
const activityStatuses = new Set(['running', 'paused', 'completed', 'failed', 'cancelled'])

export function connectionConfig(environment) {
  const url = new URL(environment.DL_DESKTOP_URL || 'http://127.0.0.1:8765')
  if (url.protocol !== 'http:' || !['127.0.0.1', '[::1]'].includes(url.hostname)
    || url.pathname !== '/' || url.search || url.hash || url.username || url.password) {
    throw new Error('loopback_required')
  }
  const character = environment.DL_DESKTOP_CHARACTER_ID || 'test-roommate'
  if (!/^[a-z0-9_-]{1,100}$/i.test(character)) throw new Error('invalid_character')
  const token = environment.DL_DESKTOP_TOKEN || environment.DL_FIXTURE_READER_TOKEN || ''
  if (!/^[\x21-\x7e]{32,256}$/.test(token)) throw new Error('reader_token_required')
  return { endpoint: `${url.origin}/v1/characters/${encodeURIComponent(character)}`, character, token }
}

export function projectState(raw, character) {
  if (raw?.character_id !== character || !Number.isSafeInteger(raw.state_revision)
    || raw.state_revision < 1 || !Number.isFinite(Date.parse(raw.world_time))
    || !Number.isFinite(Date.parse(raw.observed_at)) || typeof raw.event_cursor !== 'string'
    || !raw.event_cursor || raw.event_cursor.length > 4096) throw new Error('invalid_snapshot')
  const current = raw.activity
  const activity = current && typeof current.kind === 'string' && activityStatuses.has(current.status)
    ? { kind: current.kind.slice(0, 64), status: current.status }
    : null
  return {
    character_id: character,
    room_id: 'room-one',
    state_revision: raw.state_revision,
    world_time: raw.world_time,
    observed_at: raw.observed_at,
    world_timezone: typeof raw.world_timezone === 'string' ? raw.world_timezone.slice(0, 80) : 'UTC',
    runtime_status: runtimeStatuses.has(raw.runtime_status) ? raw.runtime_status : 'unknown',
    sleep_phase: sleepPhases.has(raw.sleep?.phase) ? raw.sleep.phase : 'unknown',
    activity,
  }
}

export async function* stateChanges(body) {
  const decoder = new TextDecoder()
  let buffer = ''
  let remaining = ''
  for await (const chunk of body) {
    buffer += decoder.decode(chunk, { stream: true })
    if (buffer.length + remaining.length > 1024 * 1024) throw new Error('stream_frame_too_large')
    while (buffer.includes('\n')) {
      const split = buffer.indexOf('\n')
      const line = buffer.slice(0, split).replace(/\r$/, '')
      buffer = buffer.slice(split + 1)
      if (line.startsWith('data:')) remaining += line.slice(5).trimStart() + '\n'
      if (!line && remaining) {
        const event = JSON.parse(remaining)
        remaining = ''
        if (Number.isSafeInteger(event?.state_revision)) yield event.state_revision
      }
    }
  }
}

export async function followRoom(config, publish, signal, fetchApi = fetch) {
  let snapshot = null
  let retryMs = 1000

  const notify = (connection) => publish({ protocol_version: projectionVersion, connection, snapshot })
  const headers = { Authorization: `Bearer ${config.token}` }
  const options = { redirect: 'error', cache: 'no-store' }
  async function readSnapshot() {
    const response = await fetchApi(`${config.endpoint}/state`, {
      ...options, headers, signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
    })
    if (!response.ok) throw new Error(`http_${response.status}`)
    return response.json()
  }

  if (!signal.aborted) notify('connecting')
  while (!signal.aborted) {
    const streamCancel = new AbortController()
    let streamTimeout
    try {
      const raw = await readSnapshot()
      if (signal.aborted) return
      snapshot = projectState(raw, config.character)
      notify('connected')
      const resetTimeout = () => {
        clearTimeout(streamTimeout)
        streamTimeout = setTimeout(() => streamCancel.abort(), 35000)
      }
      resetTimeout()
      const response = await fetchApi(`${config.endpoint}/event-stream`, {
        ...options,
        headers: { ...headers, 'Last-Event-ID': raw.event_cursor, Accept: 'text/event-stream' },
        signal: AbortSignal.any([signal, streamCancel.signal]),
      })
      if (!response.ok) throw new Error(`http_${response.status}`)
      if (!response.body || !response.headers.get('content-type')?.startsWith('text/event-stream')) {
        throw new Error('invalid_stream')
      }
      const liveBody = (async function* () {
        for await (const chunk of response.body) {
          resetTimeout()
          retryMs = 1000
          yield chunk
        }
      })()
      for await (const revision of stateChanges(liveBody)) {
        if (revision <= snapshot.state_revision) continue
        const next = projectState(await readSnapshot(), config.character)
        if (signal.aborted) return
        if (next.state_revision > snapshot.state_revision) {
          snapshot = next
          notify('connected')
        }
      }
    } catch (error) {
      if (signal.aborted) return
      if (['http_401', 'http_403', 'http_404'].includes(error.message)) {
        snapshot = null
        notify('denied')
        return
      }
    } finally {
      clearTimeout(streamTimeout)
      streamCancel.abort()
    }
    if (signal.aborted) return
    notify('disconnected')
    try {
      await delay(retryMs, undefined, { signal })
    } catch (error) {
      if (signal.aborted) return
      throw error
    }
    retryMs = Math.min(retryMs * 2, 15000)
  }
}

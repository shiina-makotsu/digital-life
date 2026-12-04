import { setTimeout as delay } from 'node:timers/promises'
import { connectionConfig, projectState, projectionVersion } from './session.js'

const tokens = { desktop: 'DL_DESKTOP_PET_TOKEN', wallpaper: 'DL_LIFE_WALLPAPER_TOKEN' }

export function pluginConfig(environment, surface) {
  const token = environment[tokens[surface]]
  return token ? connectionConfig({ ...environment, DL_DESKTOP_TOKEN: token }) : null
}

export function lifeSnapshot(raw, character) {
  if (raw?.projection_version !== projectionVersion || !Array.isArray(raw.events)
    || typeof raw.has_more !== 'boolean') throw new Error('invalid_life_projection')
  const state = projectState({
    ...raw, event_cursor: raw.next_cursor, sleep: { phase: raw.sleep_phase }, activity: raw.primary_activity,
  }, character)
  try {
    const hour = Number(new Intl.DateTimeFormat('en-GB', { hour: '2-digit', hourCycle: 'h23',
      timeZone: state.world_timezone }).format(new Date(state.world_time)))
    state.world_period = hour >= 7 && hour < 19 ? 'day' : 'night'
  } catch {
    state.world_period = 'day'
  }
  const id = raw.primary_activity?.activity_id
  if (state.activity && typeof id === 'string' && id.length <= 128) state.activity.id = id
  const game = raw.primary_activity?.game
  if (state.activity?.kind === 'game' && game?.app === 'lane_dodge'
    && ['frame', 'total', 'lane', 'blocked_lane', 'hand_inputs', 'collisions'].every((key) => Number.isSafeInteger(game[key]) && game[key] >= 0)
    && game.frame >= 1 && game.frame <= game.total && game.lane < 3 && game.blocked_lane < 3) {
    state.activity.game = Object.fromEntries(['app', 'frame', 'total', 'lane', 'blocked_lane', 'hand_inputs', 'collisions'].map((key) => [key, game[key]]))
  }
  return state
}

export async function followLife(config, publish, signal, { fetchApi = fetch, interval = 1800 } = {}) {
  let snapshot = null
  let cursor
  let status
  let retry = interval
  const headers = { Authorization: `Bearer ${config.token}` }
  const notify = (connection, next = snapshot) => {
    if (!signal.aborted && (next !== snapshot || status !== connection)) {
      snapshot = next
      status = connection
      publish({ protocol_version: projectionVersion, connection, snapshot })
    }
  }
  notify('connecting')
  while (!signal.aborted) {
    try {
      const query = new URLSearchParams({ limit: '24' })
      if (cursor) query.set('after', cursor)
      const response = await fetchApi(`${config.endpoint}/life?${query}`, {
        headers, cache: 'no-store', redirect: 'error', signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
      })
      if (response.status === 410 && cursor) {
        cursor = undefined
        continue
      }
      if (response.status === 403 || response.status === 401) {
        // 停止续读并清除旧画面。重新开启连接时由托盘显式重连。
        notify('denied', null)
        return
      }
      if (!response.ok) throw new Error('life_unavailable')
      const raw = await response.json()
      const next = lifeSnapshot(raw, config.character)
      if (raw.has_more && raw.next_cursor === cursor) throw new Error('life_cursor_stalled')
      const changed = !snapshot || next.state_revision !== snapshot.state_revision || next.runtime_status !== snapshot.runtime_status
        || next.world_time.slice(0, 16) !== snapshot.world_time.slice(0, 16)
      notify('connected', changed ? next : snapshot)
      cursor = raw.next_cursor
      retry = interval
      if (raw.has_more) continue
    } catch {
      if (signal.aborted) return
      notify('disconnected')
      retry = Math.min(retry * 2, 12_000)
    }
    await delay(retry, undefined, { signal }).catch(() => {})
  }
}

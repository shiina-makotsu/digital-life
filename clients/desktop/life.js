import { createHash } from 'node:crypto'
import { setTimeout as delay } from 'node:timers/promises'
import { connectionConfig } from './session.js'
import { lifeSnapshot, projectionVersion } from './room/projection.js'
export { lifeSnapshot }

const tokens = { desktop: 'DL_DESKTOP_PET_TOKEN', wallpaper: 'DL_LIFE_WALLPAPER_TOKEN' }

export function pluginConfig(environment, surface) {
  const token = environment[tokens[surface]]
  return token ? { ...connectionConfig({ ...environment, DL_DESKTOP_TOKEN: token }), surface } : null
}

async function readBackdrop(fetchApi, url, digest, options) {
  const response = await fetchApi(url, options)
  if (!response.ok || response.headers.get('content-type') !== 'image/webp' || !response.body) {
    throw new Error('scene_image_unavailable')
  }
  let length = 0
  const chunks = []
  const hash = createHash('sha256')
  for await (const chunk of response.body) {
    length += chunk.length
    if (length > 8 * 1024 * 1024) throw new Error('scene_image_too_large')
    hash.update(chunk)
    chunks.push(chunk)
  }
  if (hash.digest('hex') !== digest) throw new Error('scene_image_mismatch')
  return 'data:image/webp;base64,' + Buffer.concat(chunks, length).toString('base64')
}

export async function followLife(config, publish, signal, { fetchApi = fetch, interval = 1800 } = {}) {
  let snapshot = null
  let cursor
  let status
  let retry = interval
  let backdrop
  const headers = { Authorization: `Bearer ${config.token}` }
  const notify = (connection, next = snapshot) => {
    if (!signal.aborted && (next !== snapshot || status !== connection)) {
      snapshot = next
      status = connection
      publish({ protocol_version: projectionVersion, connection, snapshot,
        ...(backdrop && snapshot?.scene?.asset?.digest === backdrop.digest ? { scene_image: backdrop.url } : {}),
      })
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
      const digest = config.surface === 'wallpaper' && next.scene?.asset?.digest
      if (digest && backdrop?.digest !== digest) {
        const url = await readBackdrop(fetchApi, config.endpoint + '/life/scene-assets/' + digest, digest, {
          headers, cache: 'no-store', redirect: 'error', signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
        })
        backdrop = { digest, url }
      }
      if (!digest) backdrop = undefined
      const changed = !snapshot || next.state_revision !== snapshot.state_revision || next.runtime_status !== snapshot.runtime_status
        || next.environment !== snapshot.environment || (next.scene === null) !== (snapshot.scene === null) || next.scene?.revision !== snapshot.scene?.revision || next.scene?.scene_id !== snapshot.scene?.scene_id
        || next.sleep_outfit !== snapshot.sleep_outfit || next.scene?.bedroom?.sleep_outfit !== snapshot.scene?.bedroom?.sleep_outfit
        || next.desktop_temperature_c !== snapshot.desktop_temperature_c
        || next.body?.health !== snapshot.body?.health || next.body?.posture !== snapshot.body?.posture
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

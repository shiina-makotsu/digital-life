export const projectionVersion = 1

const runtimeStatuses = new Set(['starting', 'running', 'stopping', 'offline', 'recovering', 'unknown'])
const sleepPhases = new Set(['awake', 'sleeping', 'forced_sleep'])
const activityStatuses = new Set(['running', 'paused', 'completed', 'failed', 'cancelled'])
const healthStates = new Set(['healthy', 'ill', 'fever'])
const postures = new Set(['resting', 'standing', 'walking', 'seated', 'crouching', 'lying'])
const environments = new Set(['desktop', 'scenes', 'none'])
const sceneId = /^[a-z0-9][a-z0-9-]{0,39}$/
const positions = ['center', 'desk', 'counter', 'rest']
const bedroomPeriods = new Set(['dawn', 'day', 'dusk', 'night'])
const bedroomCameras = new Set(['full', 'bed', 'desk', 'washroom'])
const bedroomPoses = new Set(['activity', 'bed_sleep', 'bed_phone'])
const within = (value, min, max) => Number.isInteger(value) && value >= min && value <= max

export function sceneProjection(scene) {
  if (scene === null) return null
  if (!scene || typeof scene.scene_id !== 'string' || !sceneId.test(scene.scene_id) || typeof scene.name !== 'string' || !scene.name.trim()
    || !Number.isSafeInteger(scene.revision) || scene.revision < 1 || !within(scene.sprite_scale, 10, 60)
    || !positions.every(key => within(scene.anchors?.[key]?.x, 0, 100) && within(scene.anchors?.[key]?.y, 0, 100))) {
    throw new Error('invalid_scene_projection')
  }
  const asset = scene.asset
  if (asset !== null && (!asset || typeof asset.digest !== 'string' || !/^[a-f0-9]{64}$/.test(asset.digest)
    || !within(asset.width, 1, 4096) || !within(asset.height, 1, 4096))) throw new Error('invalid_scene_asset')
  const projection = {
    scene_id: scene.scene_id, name: scene.name.slice(0, 80), revision: scene.revision, sprite_scale: scene.sprite_scale,
    anchors: Object.fromEntries(positions.map(key => [key, { x: scene.anchors[key].x, y: scene.anchors[key].y }])),
    asset: asset === null ? null : { digest: asset.digest, width: asset.width, height: asset.height },
  }
  if (scene.bedroom !== undefined) {
    const bedroom = scene.bedroom
    if (!bedroom || scene.scene_id !== 'room' || asset !== null || !bedroomPeriods.has(bedroom.period)
      || !within(bedroom.brightness, 70, 100) || !positions.includes(bedroom.anchor)
      || !bedroomCameras.has(bedroom.camera) || !bedroomPoses.has(bedroom.pose)
      || typeof bedroom.lamp_on !== 'boolean' || typeof bedroom.computer_on !== 'boolean') {
      throw new Error('invalid_bedroom_projection')
    }
    const { period, brightness, lamp_on, computer_on, anchor, camera, pose, sleep_outfit } = bedroom
    projection.bedroom = { period, brightness, lamp_on, computer_on, anchor, camera, pose,
      ...(sleep_outfit === 'pajamas' || sleep_outfit === 'underwear' ? {sleep_outfit} : {}) }
  }
  return projection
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
  const started = Date.parse(raw.primary_activity?.started_at)
  if (state.activity?.kind === 'wash_up' && Number.isFinite(started)) state.activity.started_at = started
  const sleepSince = Date.parse(raw.sleep_since)
  if (Number.isFinite(sleepSince)) state.sleep_since = sleepSince
  if (state.activity?.kind === 'bathroom' && state.activity.status === 'running'
    && raw.primary_activity.night_trip === true) state.activity.night_trip = true
  const location = raw.primary_activity?.location_id
  if (state.activity && typeof location === 'string' && (sceneId.test(location) || location === '@desktop')) {
    state.activity.location_id = location
  }
  if (environments.has(raw.environment)) state.environment = raw.environment
  if (state.environment === 'desktop') {
    if (['pajamas', 'underwear'].includes(raw.sleep_outfit)) state.sleep_outfit = raw.sleep_outfit
    if (Number.isFinite(raw.desktop_temperature_c)) state.desktop_temperature_c = raw.desktop_temperature_c
  }
  const visibleLocation = state.environment === 'desktop' ? '@desktop' : raw.scene?.scene_id
  if (Array.isArray(raw.background_activities)) {
    state.background = raw.background_activities.slice(0, 16)
      .filter(item => item?.status === 'running' && typeof item.kind === 'string'
        && (!item.location_id || item.location_id === visibleLocation))
      .map(item => item.kind.slice(0, 64))
  }
  const timeline = raw.primary_activity?.noodle_timeline
  if (['prepare_noodles', 'eat_noodles'].includes(state.activity?.kind) && state.activity.status === 'running') {
    const start = Date.parse(timeline?.starts_at)
    const end = Date.parse(timeline?.ends_at)
    if (Number.isFinite(start) && Number.isFinite(end) && end > start) {
      const product = timeline.product
      const named = typeof product?.id === 'string' && /^[a-z0-9-]{1,60}$/.test(product.id)
        && typeof product.name === 'string' && product.name.length > 0 && typeof product.drain === 'boolean'
      state.activity.noodle_timeline = { start, end }
      if (named) state.activity.noodle_timeline.product = {
        id: product.id, name: product.name.slice(0, 80), drain: product.drain, sachet: product.sachet !== false,
        package: ['bag', 'cup', 'bowl', 'tray'].includes(product.package) ? product.package : 'bag',
      }
    }
  }
  const game = raw.primary_activity?.game
  if (state.activity?.kind === 'game' && game?.app === 'lane_dodge'
    && ['frame', 'total', 'lane', 'blocked_lane', 'hand_inputs', 'collisions'].every((key) => Number.isSafeInteger(game[key]) && game[key] >= 0)
    && game.frame >= 1 && game.frame <= game.total && game.lane < 3 && game.blocked_lane < 3) {
    state.activity.game = Object.fromEntries(['app', 'frame', 'total', 'lane', 'blocked_lane', 'hand_inputs', 'collisions'].map((key) => [key, game[key]]))
  }
  if ('scene' in raw) {
    state.scene = sceneProjection(state.environment === 'desktop' ? null : raw.scene)
    delete state.room_id
  }
  const body = raw.body
  if (body && healthStates.has(body.health) && postures.has(body.posture)) {
    state.body = { health: body.health, posture: body.posture }
  }
  return state
}

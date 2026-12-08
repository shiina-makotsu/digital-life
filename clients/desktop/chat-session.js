import { connectionConfig } from './session.js'

const channel = 'sim-desktop-account'
const conversation = 'sim-desktop-private'
const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/
const identifier = /^[a-z0-9_-]{1,128}$/i

export function createFixtureChat(environment, signal, fetchApi = fetch) {
  if (!environment.DL_FIXTURE_DESKTOP_TOKEN) return null
  const config = connectionConfig({ ...environment, DL_DESKTOP_TOKEN: environment.DL_FIXTURE_DESKTOP_TOKEN })
  if (config.character !== 'test-roommate') return null
  let pending
  let receiving = false

  async function request(path, body, signalOverride = signal) {
    let response
    try {
      response = await fetchApi(`${config.endpoint}${path}`, {
        method: 'POST', redirect: 'error', cache: 'no-store',
        headers: { Authorization: `Bearer ${config.token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(body), signal: AbortSignal.any([signal, signalOverride, AbortSignal.timeout(4000)]),
      })
    } catch {
      throw new Error('unavailable')
    }
    if ([401, 403, 404].includes(response.status)) {
      pending = undefined
      throw new Error('denied')
    }
    if (response.status === 409) throw new Error('conflict')
    if (response.status === 422) throw new Error('invalid')
    if (!response.ok) throw new Error('unavailable')
    return response.json()
  }

  async function send(message) {
    const text = typeof message?.text === 'string' && message.text.trim()
    if (!text || text.length > 1000 || typeof message.id !== 'string' || !uuid.test(message.id)
      || typeof message.at !== 'string' || !Number.isFinite(Date.parse(message.at))
      || new Date(message.at).toISOString() !== message.at) throw new Error('invalid')
    const result = await request('/messages/inbound', {
      channel_id: channel, conversation_id: conversation, source_event_id: message.id,
      platform_message_id: message.id, kind: 'created', sender_id: 'sim-desktop-visitor',
      occurred_at: message.at, content: { text, media_refs: [] },
    })
    if (!identifier.test(result?.event_id ?? '')) throw new Error('unavailable')
  }

  async function receive() {
    if (receiving) return null
    if (pending && (pending.receipt || Date.now() < pending.deadline)) return pending.message
    pending = undefined
    receiving = true
    try {
      const result = await request('/deliveries/claim', { channel_id: channel, limit: 1 })
      const item = result.deliveries?.[0]
      if (!item) return null
      if (item.channel_id !== channel || item.conversation_id !== conversation
        || !identifier.test(item.delivery_id ?? '') || !identifier.test(item.lease_id ?? '')
        || typeof item.content?.text !== 'string' || !item.content.text.trim()) throw new Error('invalid')
      const path = `/deliveries/${item.delivery_id}`
      const confirmation = await request(`${path}/begin`, { lease_id: item.lease_id })
      const deadline = Date.parse(confirmation.dispatch_by_at)
      if (confirmation.delivery_id !== item.delivery_id || confirmation.status !== 'in_flight'
        || !Number.isFinite(deadline) || Date.now() >= deadline) return null
      pending = { message: { id: item.delivery_id, text: item.content.text }, deadline, path, lease: item.lease_id }
      return pending.message
    } finally {
      receiving = false
    }
  }

  async function acknowledge(id) {
    if (!pending || pending.message.id !== id) throw new Error('invalid')
    const item = pending
    if (!item.receipt && Date.now() >= item.deadline) {
      pending = undefined
      throw new Error('conflict')
    }
    item.receipt ??= {
      lease_id: item.lease, receipt_id: `desktop-${item.lease}`, status: 'delivered',
      occurred_at: new Date().toISOString(), platform_message_id: item.message.id,
    }
    try {
      const result = await request(`${item.path}/receipts`, item.receipt)
      if (result.status !== 'delivered') throw new Error('conflict')
      pending = undefined
    } catch (error) {
      if (['conflict', 'invalid', 'denied'].includes(error.message)) pending = undefined
      throw error
    }
  }

  return {send, receive, acknowledge,
    offerSnack: sign => request('/life/desktop-snack', {}, sign),
    syncClock: timezone => request('/life/desktop-clock', {timezone}),
  }
}

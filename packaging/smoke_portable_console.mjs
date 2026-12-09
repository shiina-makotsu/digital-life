import assert from 'node:assert/strict'
import { setTimeout as sleep } from 'node:timers/promises'

const endpoint = `http://127.0.0.1:${Number(process.argv[2])}/json/list`

async function target(path) {
  const url = 'digital-life-console://local' + path
  for (let attempt = 0; attempt < 50; attempt++) {
    const response = await fetch(endpoint, {signal: AbortSignal.timeout(500)}).catch(() => null)
    const found = response?.ok && (await response.json()).find(page => page.url === url)
    if (found) return found
    await sleep(150)
  }
  throw Error('Packaged console did not open ' + path)
}

async function evaluate(page, expression) {
  const ws = new WebSocket(page.webSocketDebuggerUrl)
  try {
    await new Promise((resolve, reject) => {
      ws.addEventListener('error', reject, {once: true})
      ws.addEventListener('open', resolve, {once: true})
    })
    return await new Promise((resolve, reject) => {
      ws.addEventListener('message', ({data}) => {
        const reply = JSON.parse(data)
        if (reply.id !== 1) return
        if (reply.error || reply.result.exceptionDetails) reject(Error(JSON.stringify(reply)))
        else resolve(reply.result.result.value)
      })
      ws.send(JSON.stringify({id: 1, method: 'Runtime.evaluate', params: {expression, returnByValue: true}}))
    })
  } finally { ws.close() }
}

const overview = await target('/console')
assert.equal(await evaluate(overview, 'document.querySelector("h1").textContent'), '生活总览')
assert.equal(await evaluate(overview, `
  document.querySelector('#console-sidebar nav').checkVisibility()
  && document.querySelector('#console-sidebar img').naturalWidth > 0
  && document.querySelector('#scene-preview img').naturalWidth === 256
  && document.querySelector('#scene-preview img').checkVisibility()
  && !window.consoleSession
  && document.querySelector('#overview-refresh').disabled
`), true)
await evaluate(overview, `document.querySelector('#console-sidebar a[href="/console/persona"]').click()`)
const persona = await target('/console/persona')
assert.equal(persona.id, overview.id)
assert.equal(await evaluate(persona, 'document.querySelector("h1").textContent'), '人设管理')
assert.equal(await evaluate(persona, 'document.querySelector("#console-sidebar [aria-current=page]").pathname'), '/console/persona')

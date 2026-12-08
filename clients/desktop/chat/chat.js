const bridge = window.desktopChat
const messages = document.querySelector('#messages')
const status = document.querySelector('#chat-status')
const draft = document.querySelector('#draft')
const submit = document.querySelector('#submit')
const transcript = new Map()
let outgoing
let sending = false
let receiving = false
let denied = false

document.querySelector('#close').addEventListener('click', () => void bridge.close())
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !event.isComposing) void bridge.close()
})
draft.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    draft.form.requestSubmit()
  }
})

function record(message, sender) {
  if (transcript.has(message.id)) return
  const bubble = document.createElement('p')
  bubble.className = 'message'
  bubble.dataset.sender = sender
  const label = document.createElement('small')
  label.textContent = sender === 'self' ? '我' : 'Makotsu'
  bubble.append(label, document.createTextNode(message.text))
  messages.append(bubble)
  transcript.set(message.id, bubble)
  if (transcript.size > 50) {
    const [oldest, node] = transcript.entries().next().value
    node.remove()
    transcript.delete(oldest)
  }
  messages.scrollTop = messages.scrollHeight
}

function report(error) {
  if (error === 'denied') {
    denied = true
    draft.disabled = true
    submit.disabled = true
    transcript.clear()
    messages.replaceChildren()
    status.textContent = '聊天授权不可用。核对本机配置后重启客户端。'
    return
  }
  status.textContent = error === 'conflict' ? '这次消息状态未能确认。'
    : error === 'invalid' ? '消息格式无效。'
    : '连接暂时不可用。尚未确认的草稿可以重试。'
}

document.querySelector('#composer').addEventListener('submit', async (event) => {
  event.preventDefault()
  const text = draft.value.trim()
  if (sending || denied || !text) return
  if (outgoing?.text !== text) outgoing = { id: crypto.randomUUID(), text, at: new Date().toISOString() }
  sending = true
  draft.readOnly = true
  submit.disabled = true
  status.textContent = '正在提交消息…'
  try {
    const result = await bridge.send(outgoing)
    if (denied) return
    if (result.error) return report(result.error)
    record(outgoing, 'self')
    outgoing = undefined
    draft.value = ''
    status.textContent = '已进入收件箱。'
  } catch {
    if (!denied) report('unavailable')
  } finally {
    sending = false
    draft.readOnly = false
    submit.disabled = denied
  }
})

async function checkReplies() {
  if (document.hidden || denied || receiving) return
  receiving = true
  try {
    const result = await bridge.receive()
    if (document.hidden || denied) return
    if (result.error) return report(result.error)
    if (!result.value) return
    record(result.value, 'makotsu')
    const receipt = await bridge.acknowledge(result.value.id)
    if (receipt.error) return report(receipt.error)
    if (!sending && !denied) status.textContent = '已收到 Makotsu 的回复。'
  } catch {
    if (!document.hidden && !denied) report('unavailable')
  } finally {
    receiving = false
  }
}

document.addEventListener('visibilitychange', checkReplies)
setInterval(checkReplies, 3000)
void checkReplies()

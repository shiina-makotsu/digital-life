const bridge = window.desktopChat
const messages = document.querySelector('#messages')
const status = document.querySelector('#chat-status')
const draft = document.querySelector('#draft')
const submit = document.querySelector('#submit')
const mouseTask = document.querySelector('#mouse-task')
const transcript = new Map()
let outgoing
let sending = false
let receiving = false
let denied = false

document.querySelector('#close').addEventListener('click', () => void bridge.close())
mouseTask.addEventListener('click', () => {
  if (!draft.value.startsWith('/鼠标 ')) draft.value = '/鼠标 ' + draft.value
  status.textContent = '试试「移到 (600,300)，再双击」，也可以粘贴鼠标步骤。'
  draft.focus()
})
void bridge.mouseProgramsAvailable().then(available => { mouseTask.hidden = !available }).catch(() => {})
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
  if (message.mouseProgram) {
    const button = document.createElement('button')
    button.className = 'mouse-program'
    button.textContent = '查看并执行'
    button.addEventListener('click', async () => {
      button.disabled = true
      const result = await bridge.reviewMouseProgram(message.mouseProgram).catch(() => null)
      button.disabled = Boolean(result?.done || result?.ran)
      if (result?.done) button.textContent = '已执行'
      else if (!result?.cancelled) {
        status.textContent = result?.error === 'mouse_permission_required' ? '请在鼠标操作中授予系统控制权限。'
          : result?.error === 'mouse_invalid' ? '鼠标步骤或坐标已失效。'
          : '鼠标操作已停止。'
      }
    })
    bubble.append(button)
  }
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
    record({...outgoing, ...result.value}, 'self')
    outgoing = undefined
    draft.value = ''
    status.textContent = result.value?.mouseProgram ? '鼠标步骤已就绪。' : '已进入收件箱。'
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

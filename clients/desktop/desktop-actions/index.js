const bridge = window.desktopActions
const el = id => document.getElementById(id)
const options = new URLSearchParams(location.search)
const verbs = {open: '打开', run: '运行', trash: '吃掉', place: '拖到新位置', move: '拖进目录'}
const kinds = {program: '程序', directory: '目录', file: '文件'}
const messages = {
  desktop_busy: 'Makotsu 正在执行另一项桌面操作。', desktop_item_changed: '文件已变化，请刷新再选择。',
  desktop_unavailable: '桌宠暂停或当前不可见。', desktop_icon_unavailable: '图标已移走，请刷新。',
  desktop_sleeping: 'Makotsu 睡着了，醒来后再递给她。',
  desktop_open_failed: '系统未能打开文件。', desktop_run_failed: '系统未能启动程序。',
  desktop_trash_failed: '系统未能将文件放进回收站。', desktop_auto_arrange: '桌面正在自动排列图标。',
  desktop_move_conflict: '目标目录已有同名文件，原文件没有移动。',
  desktop_move_failed: '系统未能移动文件。', desktop_place_failed: '系统未能调整图标位置。',
  desktop_move_unsupported: '请选择另一个有效的桌面目录。', desktop_program_changed: '程序内容已经变化，需重新授权。',
  desktop_program_pin_unsupported: '此程序可手动运行，自动运行需要可核对内容的单个程序文件。',
  desktop_permissions_unavailable: '无法读取本机授权记录。', desktop_cancelled: '已取消。',
  mouse_invalid: '请选择有效的鼠标动作和目标。', mouse_same_point: '拖拽需要两个不同的点。',
  mouse_unsupported: '当前系统没有可用的鼠标接口。', mouse_wayland_unavailable: '当前为 Wayland 会话。系统鼠标操作可在 X11 桌面使用。',
  mouse_x11_unavailable: '未检测到可用的 X11 鼠标接口。', mouse_system_blocked: '系统没有接收这次鼠标输入。',
  mouse_cursor_moved: '检测到光标位置变化，已停止鼠标操作。', mouse_button_busy: '请先松开正在按住的鼠标键。',
  mouse_shortcut_unavailable: '取点或停止快捷键已被占用。', mouse_permission_required: '请先授予鼠标控制权限。',
  mouse_native_timeout: '系统鼠标接口响应超时。', mouse_native_unavailable: '系统鼠标接口暂时不可用。',
}

if (options.get('view') === 'pick') {
  document.documentElement.dataset.pick = ''
  const pick = el('pick')
  pick.hidden = false
  const prompts = {
    source: '点一下目标图标旁边，让 Makotsu 走过去。Esc 取消。',
    'eat-icon': '点一下要喂给 Makotsu 的桌面图标。Esc 取消。',
    destination: '点一下要放置图标的位置。Esc 取消。',
    'mouse-target': '点一下鼠标目标。Esc 取消。',
    'mouse-start': '点一下拖拽起点。Esc 取消。',
    'mouse-drop': '点一下拖放终点。Esc 取消。',
  }
  el('pick-text').textContent = prompts[options.get('purpose')] || prompts['mouse-target']
  pick.addEventListener('click', event => bridge.pick({x: event.screenX, y: event.screenY}))
  window.addEventListener('keydown', event => { if (event.key === 'Escape') bridge.pick(null) })
} else {
  el('panel').hidden = false
  let data
  let busy = false
  let view = 'files'
  let mouseStatus
  const notice = (text = '') => { el('notice').textContent = text; el('notice').hidden = !text }
  const selected = () => data?.items.find(item => item.id === el('items').value)
  const type = el('grant-kind')
  const folder = el('folders')
  const actions = [...document.querySelectorAll('[data-action]')]
  function controls() {
    const item = selected()
    for (const button of actions) {
      const kind = button.dataset.action
      const capable = kind === 'place' ? item?.canPlace : kind === 'move' ? item?.canMove && folder.value
        : kind === 'run' ? item?.canRun : Boolean(item)
      button.disabled = busy || !capable
    }
    el('grant').disabled = busy || !item || (type.value === 'move' && (!folder.value || !item.canMove))
      || (type.value === 'run' && !item.canRun)
    el('refresh').disabled = busy
    el('approve').disabled = busy
    el('skip').disabled = busy
    el('files-view').disabled = busy
    el('mouse-view').disabled = busy
    el('mouse-start').disabled = busy || !mouseStatus || Boolean(mouseStatus.error)
    el('mouse-permission').disabled = busy
  }
  function filter(name = selected()?.name) {
    if (!data) return
    const query = el('search').value.trim().toLocaleLowerCase()
    const visible = data.items.filter(item => item.name.toLocaleLowerCase().includes(query))
    el('items').replaceChildren(...visible.map(item =>
      new Option(kinds[item.kind] + ' · ' + item.name, item.id, false, item.name === name)))
    if (!el('items').value && visible[0]) el('items').value = visible[0].id
    fillFolders()
  }
  function fillFolders() {
    const previous = folder.value
    folder.replaceChildren(new Option('选择桌面目录', ''), ...data.items
      .filter(item => item.kind === 'directory' && item.id !== el('items').value)
      .map(item => new Option(item.name, item.id, false, previous === item.id)))
    controls()
  }
  function records(target, items, makeRow) {
    el(target).replaceChildren(...items.map(makeRow))
    if (!items.length) {
      const row = document.createElement('li')
      row.textContent = target === 'grants' ? '暂无授权。' : '暂无记录。'
      el(target).append(row)
    }
  }
  function showReceipts(receipts) {
    records('receipts', receipts, receipt => {
      const row = document.createElement('li')
      const at = document.createElement('time')
      at.textContent = new Date(receipt.at).toLocaleString('zh-CN')
      const action = receipt.kind === 'mouse' ? receipt.name : `${verbs[receipt.kind]} · ${receipt.name}`
      row.append(action + (receipt.source === 'autonomous' ? ' · 自主' : ''), at)
      return row
    })
  }
  function paint(result) {
    const previous = selected()?.name
    data = result
    if (view === 'files') layoutLabel()
    el('proposal').hidden = !result.proposal
    if (result.proposal) el('proposal-text').textContent =
      verbs[result.proposal.kind] + ' · ' + result.proposal.name
    records('grants', result.grants, grant => {
      const row = document.createElement('li')
      const remove = document.createElement('button')
      remove.type = 'button'
      remove.textContent = '撤销'
      remove.addEventListener('click', () => void submit({op:'revoke', grantId:grant.grantId}))
      row.append(`${grant.name} · ${verbs[grant.kind]}${grant.target ? ' ' + grant.target : ''} · ${grant.mode === 'allow' ? '允许自主' : '执行前确认'}`, remove)
      return row
    })
    showReceipts(result.receipts)
    filter(previous)
  }
  async function run(callback) {
    if (busy) return
    busy = true
    notice()
    controls()
    try {
      const result = await callback()
      if (result.error) notice(messages[result.error] || '桌面操作暂时不可用。')
      if (result.data) paint(result.data)
      if (result.receipts) showReceipts(result.receipts)
      if (result.mouse) {
        mouseStatus = result.mouse
        el('mouse-permission').hidden = !mouseStatus.permission
        if (mouseStatus.error) notice(messages[mouseStatus.error])
      }
    } catch {
      notice('无法连接桌宠操作面板。')
    } finally {
      busy = false
      controls()
    }
  }
  const submit = input => run(() => bridge.submit(input))
  const refresh = () => run(() => bridge.load())
  el('refresh').addEventListener('click', refresh)
  el('search').addEventListener('input', () => filter())
  el('items').addEventListener('change', fillFolders)
  folder.addEventListener('change', controls)
  type.addEventListener('change', controls)
  for (const button of actions) button.addEventListener('click', () => void submit({
    op:'perform', id:selected()?.id, kind:button.dataset.action, targetId:folder.value,
  }))
  el('grant').addEventListener('click', () => void submit({
    op:'grant', id:selected()?.id, kind:type.value, mode:el('grant-mode').value, targetId:folder.value,
  }))
  el('approve').addEventListener('click', () => void submit({op:'approve'}))
  el('skip').addEventListener('click', () => void submit({op:'skip'}))
  function layoutLabel() {
    const label = el('layout-label')
    label.textContent = view === 'mouse' ? '操作桌面和应用窗口'
      : data?.usesDesktopIcons ? '使用桌面图标的实际位置' : '操作时可手动指定图标位置'
    if (view === 'files' && data?.truncated) label.textContent += ' · 正显示前 512 项'
  }

  function chooseView(next) {
    if (busy) return
    view = next
    const mouse = next === 'mouse'
    el('files-panel').hidden = mouse
    el('mouse-panel').hidden = !mouse
    el('refresh').hidden = mouse
    el('files-view').setAttribute('aria-pressed', String(!mouse))
    el('mouse-view').setAttribute('aria-pressed', String(mouse))
    layoutLabel()
    if (mouse) void submit({op: 'mouse-status'})
    else void refresh()
  }

  function mouseFields() {
    const kind = el('mouse-kind').value
    el('mouse-button-field').hidden = ['move', 'scroll'].includes(kind)
    el('mouse-duration-field').hidden = kind !== 'hold'
    el('mouse-direction-field').hidden = kind !== 'scroll'
    el('mouse-steps-field').hidden = kind !== 'scroll'
    el('mouse-start').textContent = kind === 'drag' ? '选择起点和终点' : '选择目标'
    el('mouse-help').textContent = el('mouse-aim').value === 'cursor'
      ? '把光标移到目标，按 F8 取点。按 Esc 可随时停止。'
      : '选择位置后 Makotsu 会走过去操作。按 Esc 可随时停止。'
  }

  el('files-view').addEventListener('click', () => chooseView('files'))
  el('mouse-view').addEventListener('click', () => chooseView('mouse'))
  el('mouse-kind').addEventListener('change', mouseFields)
  el('mouse-aim').addEventListener('change', mouseFields)
  el('mouse-permission').addEventListener('click', () => void submit({op: 'mouse-permission'}))
  el('mouse-panel').addEventListener('submit', event => {
    event.preventDefault()
    if (el('mouse-start').disabled) return
    void submit({op: 'mouse', kind: el('mouse-kind').value, aim: el('mouse-aim').value,
      button: Number(el('mouse-button').value), duration: Number(el('mouse-duration').value),
      direction: el('mouse-direction').value, steps: el('mouse-steps').valueAsNumber})
  })
  mouseFields()
  chooseView(options.get('view') === 'mouse' ? 'mouse' : 'files')
}

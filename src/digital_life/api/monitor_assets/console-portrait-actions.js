const el = id => document.getElementById(id);
const maxFrames = 96;
const imageMime = {gif: 'image/gif', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp'};

function mime(file) {
  return imageMime[file.name.split('.').at(-1).toLowerCase()] || file.type;
}

function imageData(file) {
  if (!Object.values(imageMime).includes(mime(file)) || file.size > 8 * 1024 * 1024) {
    throw Error('请选择 8 MiB 以内的 GIF、PNG、JPEG 或 WebP 图像。');
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(Error('图像读取失败。'));
    reader.readAsDataURL(new Blob([file], {type: mime(file)}));
  });
}

function node(tag, text, className) {
  const value = document.createElement(tag);
  if (text) value.textContent = text;
  if (className) value.className = className;
  return value;
}

function button(label, handler) {
  const control = node('button', label);
  control.type = 'button';
  control.addEventListener('click', handler);
  return control;
}

export async function loadPortraitActions(path, portraits, activePreset, {request, act, notice}) {
  const list = el('motion-list');
  const dialog = el('motion-detail');
  const form = el('motion-edit');
  const seconds = form.elements.namedItem('seconds');
  const name = form.elements.namedItem('name');
  const preview = el('motion-preview');
  const save = el('motion-save');
  const status = el('motion-detail-notice');
  let selected = portraits.find(item => item.presetId === activePreset) || portraits[0];
  let actions = [];
  let framesView = false;
  let undo;
  let draft;
  let timer;
  let dragged;
  let replaceAt;
  let saving = false;

  function target(portrait = selected, params = {}) {
    return new URLSearchParams({
      preset_id: portrait.presetId, revision: portrait.revision, portrait_id: portrait.portraitId, ...params,
    });
  }

  function endpoint(portrait, action = '', suffix = '', params = {}) {
    return path + '/actions' + (action ? '/' + action : '') + suffix + '?' + target(portrait, params);
  }

  function media(portrait, action, frame) {
    const params = {action_revision: action.revision};
    if (frame !== undefined) params.frame = frame;
    return endpoint(portrait, action.id, '/media', params);
  }

  function artwork(item, thumbnail = false) {
    if (!item.hasPortrait) return '/console/assets/' + (thumbnail ? 'makotsu-face.webp' : 'makotsu-portrait.webp');
    return path + '/portrait?' + target(item, {thumbnail});
  }

  function image(source, label, lazy = true) {
    const picture = node('img');
    picture.src = source;
    picture.alt = label;
    if (lazy) picture.loading = 'lazy';
    return picture;
  }

  function showPortraits() {
    const hero = el('motion-portrait');
    hero.src = artwork(selected);
    hero.alt = selected.name + '的立绘';
    el('motion-portrait-name').textContent = selected.name;
    el('motion-portrait-list').replaceChildren(...portraits.map(item => {
      const control = button('', () => {
        if (selected === item) return;
        selected = item;
        actions = [];
        showPortraits();
        list.replaceChildren(node('p', '正在读取动作…', 'subtle'));
        void act(() => refresh(item));
      });
      control.setAttribute('aria-label', '查看 ' + item.name + ' 的动作');
      control.setAttribute('aria-pressed', String(selected === item));
      control.append(image(artwork(item, true), ''), node('span', item.name));
      return control;
    }));
  }

  async function refresh(portrait) {
    const result = await request(endpoint(portrait));
    if (portrait !== selected) return;
    actions = result.actions;
    showActions();
  }

  function showActions() {
    const chosen = selected;
    list.replaceChildren(...actions.map(action => {
      const card = node('article', '', 'motion-card');
      const head = node('div', '', 'card-head');
      const title = node('div');
      title.append(node('h3', action.name), node('p', action.durations.length + ' 帧 · '
        + (action.total_ms / 1000) + ' 秒', 'subtle'));
      const actionsRow = node('div', '', 'form-actions');
      actionsRow.append(button('详情', () => void act(() => edit(chosen, action))),
        button('删除', () => void act(() => hide(chosen, action))));
      head.append(title, actionsRow);
      card.append(head);
      if (framesView) {
        const strip = node('div', '', 'motion-frame-strip');
        strip.append(...action.durations.map((_, i) => {
          const tile = button('', () => void act(() => edit(chosen, action)));
          tile.setAttribute('aria-label', action.name + '第 ' + (i + 1) + ' 帧详情');
          tile.append(image(media(chosen, action, i), ''), node('span', String(i + 1)));
          return tile;
        }));
        card.append(strip);
      } else {
        const play = button('', () => void act(() => edit(chosen, action)));
        play.className = 'motion-card-gif';
        play.setAttribute('aria-label', action.name + '动作详情');
        play.append(image(media(chosen, action), '循环动作：' + action.name));
        card.append(play);
      }
      return card;
    }));
    if (!actions.length) list.append(node('p', '这张立绘还没有动作。', 'subtle'));
  }

  async function hide(portrait, action) {
    const url = endpoint(portrait, action.id, '/visibility');
    const result = await request(url, {method: 'POST', body: {if_revision: action.revision, hidden: true}});
    undo = {portrait, action: result, url};
    el('motion-undo-message').textContent = '已删除 ' + action.name;
    el('motion-undo-panel').hidden = false;
    await refresh(portrait);
  }

  el('motion-undo').addEventListener('click', () => void act(async () => {
    if (!undo) return;
    const {portrait, action, url} = undo;
    await request(url, {method: 'POST', body: {if_revision: action.revision, hidden: false}});
    undo = undefined;
    el('motion-undo-panel').hidden = true;
    await refresh(portrait);
  }, el('motion-undo')));

  el('motion-view').addEventListener('click', () => {
    framesView = !framesView;
    el('motion-view').textContent = framesView ? '切换到 GIF' : '切换到动作帧';
    showActions();
  });

  const importFile = el('motion-import-file');
  el('motion-import').addEventListener('click', () => importFile.click());
  importFile.addEventListener('change', () => {
    const files = [...importFile.files];
    importFile.value = '';
    if (!files.length) return;
    const chosen = selected;
    void act(async () => {
      if (files.length > maxFrames) throw Error('单个动作最多支持 96 帧。');
      const actionName = files[0].name.replace(/\.[^.]+$/, '').slice(0, 80);
      const body = {if_revision: 0, name: actionName};
      if (files.length === 1 && mime(files[0]) === 'image/gif') body.animation = await imageData(files[0]);
      else {
        if (files.some(file => mime(file) === 'image/gif')) throw Error('请将 GIF 单独导入，或选择一组静态动作帧。');
        body.frames = await Promise.all(files.map(async file => ({data: await imageData(file), duration_ms: 100})));
      }
      const id = crypto.randomUUID().replace(/-/g, '');
      await request(endpoint(chosen, id), {method: 'PUT', body, timeout: 25000});
      await refresh(chosen);
      notice('已导入动作。');
    }, el('motion-import'));
  });

  function setMessage(text = '', error = false) {
    status.hidden = !text;
    status.dataset.tone = error ? 'error' : 'info';
    status.textContent = text;
  }

  function stopPreview() {
    clearTimeout(timer);
    timer = undefined;
  }

  function playDraft() {
    stopPreview();
    const items = draft?.frames;
    preview.hidden = !items?.length;
    if (!items?.length) return;
    const total = items.reduce((sum, item) => sum + item.duration_ms, 0);
    const scale = seconds.validity.valid ? seconds.valueAsNumber * 1000 / total : 1;
    let step = 0;
    function tick() {
      if (!dialog.open || !draft) return;
      const frame = items[step];
      preview.src = frame.url;
      step = (step + 1) % items.length;
      timer = setTimeout(tick, Math.max(20, frame.duration_ms * scale));
    }
    tick();
  }

  function renderFrames() {
    if (!draft) return;
    save.disabled = !draft.frames.length || saving;
    seconds.min = String(Math.max(1, draft.frames.length) * 0.02);
    el('motion-frames').replaceChildren(...draft.frames.map((item, index) => {
      const caption = '第 ' + (index + 1) + ' 帧';
      const tile = node('article', '', 'motion-edit-frame');
      tile.draggable = !saving;
      const replace = button('', () => {
        if (saving) return;
        replaceAt = index;
        el('motion-replace-file').click();
      });
      replace.setAttribute('aria-label', '替换' + caption);
      replace.append(image(item.url, caption, false));
      const foot = node('div', '', 'motion-frame-foot');
      foot.append(node('span', caption), button('删除', () => {
        if (saving) return;
        draft.frames.splice(index, 1);
        changed();
      }));
      tile.append(replace, foot);
      tile.addEventListener('dragstart', event => {
        dragged = index;
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', String(index));
      });
      tile.addEventListener('dragend', () => { dragged = undefined; });
      tile.addEventListener('dragover', event => { if (dragged !== undefined) event.preventDefault(); });
      tile.addEventListener('drop', event => {
        event.preventDefault();
        const from = dragged;
        dragged = undefined;
        if (saving || from === undefined || from === index || !draft.frames[from]) return;
        [draft.frames[from], draft.frames[index]] = [draft.frames[index], draft.frames[from]];
        changed();
      });
      return tile;
    }));
  }

  function changed() {
    if (!draft) return;
    if (!draft.useTotal) seconds.value = draft.frames.reduce((sum, item) => sum + item.duration_ms, 0) / 1000;
    renderFrames();
    playDraft();
  }

  function setDraft(portrait, action) {
    draft = {portrait, action, frames: action.durations.map((duration_ms, index) => ({
      source: index, url: media(portrait, action, index), duration_ms,
    }))};
    dragged = undefined;
    replaceAt = undefined;
    name.value = action.name;
    seconds.value = action.total_ms / 1000;
    preview.hidden = false;
    preview.src = media(portrait, action);
    stopPreview();
    renderFrames();
  }

  async function edit(portrait, action) {
    const detail = await request(endpoint(portrait, action.id));
    if (dialog.open || portrait !== selected) return;
    setDraft(portrait, detail);
    setMessage();
    dialog.showModal();
    dialog.querySelector('.motion-dialog-scroll').scrollTop = 0;
    el('motion-close').focus();
  }

  el('motion-close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    stopPreview();
    draft = undefined;
  });
  seconds.addEventListener('input', () => {
    if (!draft) return;
    draft.useTotal = true;
    playDraft();
  });
  el('motion-insert').addEventListener('click', () => el('motion-insert-file').click());

  async function changeFrames(event, replaceIndex) {
    const files = [...event.target.files];
    event.target.value = '';
    const target = draft;
    if (!target || !files.length || saving) return;
    try {
      if (target.frames.length + files.length - (replaceIndex === undefined ? 0 : 1) > maxFrames) {
        throw Error('单个动作最多支持 96 帧。');
      }
      if (files.some(file => mime(file) === 'image/gif')) throw Error('请用静态图片作为动作帧。');
      const entries = await Promise.all(files.map(async file => {
        const data = await imageData(file);
        return {data, url: data, duration_ms: 100};
      }));
      if (target !== draft || saving) return;
      if (replaceIndex === undefined) target.frames.push(...entries);
      else {
        entries[0].duration_ms = target.frames[replaceIndex].duration_ms;
        target.frames[replaceIndex] = entries[0];
      }
      setMessage();
      changed();
    } catch (error) {
      if (target === draft) setMessage(error.message, true);
    }
  }

  el('motion-insert-file').addEventListener('change', event => void changeFrames(event));
  el('motion-replace-file').addEventListener('change', event => void changeFrames(event, replaceAt));
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!draft?.frames.length || saving) return;
    const target = draft;
    const body = {if_revision: target.action.revision, name: name.value.trim(),
      frames: target.frames.map(({url, ...item}) => item)};
    if (target.useTotal) body.total_ms = Math.round(seconds.valueAsNumber * 1000);
    saving = true;
    save.disabled = true;
    name.disabled = seconds.disabled = el('motion-insert').disabled = true;
    renderFrames();
    setMessage();
    try {
      const saved = await request(endpoint(target.portrait, target.action.id),
        {method: 'PUT', body, timeout: 25000});
      if (draft === target) {
        setDraft(target.portrait, saved);
        setMessage('动作已保存。');
      }
      await refresh(target.portrait);
    } catch (error) {
      if (draft === target) setMessage(error.message, true);
    } finally {
      saving = false;
      name.disabled = seconds.disabled = el('motion-insert').disabled = false;
      renderFrames();
    }
  });

  el('motion-workspace').hidden = false;
  showPortraits();
  await refresh(selected);
}

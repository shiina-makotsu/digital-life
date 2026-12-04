import {loadPortraitActions} from '/console/assets/console-portrait-actions.js';

const el = id => document.getElementById(id);
const builtinPortrait = '/console/assets/makotsu-portrait.webp';
const modelStatuses = {
  used: '主模型已参与归类。', unavailable: '当前没有可用的主模型，已保留本地识别结果。',
  budget: '模型预算暂不可用，已保留本地识别结果。',
  too_long: '待归类原文较长，已保留本地识别结果。',
  failed: '模型归类未完成，已保留本地识别结果。',
};

function fieldControl(field) {
  let input;
  if (field.key === 'game_direction') {
    input = document.createElement('select');
    input.replaceChildren(new Option('跟随游戏设定', ''), new Option('左', 'left'), new Option('右', 'right'));
  } else {
    input = document.createElement(field.key === 'name' ? 'input' : 'textarea');
    input.maxLength = field.max_length;
    if (field.key === 'name') input.required = true;
    else input.rows = 2;
  }
  input.name = field.key;
  const label = document.createElement('label');
  label.append(field.label, input);
  return label;
}

function readImage(file) {
  if (!file || !['image/png', 'image/jpeg', 'image/webp'].includes(file.type)
    || file.size > 2 * 1024 * 1024) throw Error('请选择 2 MiB 以内的静态 PNG、JPEG 或 WebP 立绘。');
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(Error('无法读取这张立绘。'));
    reader.readAsDataURL(file);
  });
}

export function pictures(presets) {
  return presets.flatMap(preset => preset.portraits.map((portrait, index) => ({
    id: preset.id + '/' + portrait.id,
    name: index === 0 ? preset.name : preset.name + ' · ' + (index + 1),
    presetId: preset.id,
    portraitId: portrait.id,
    revision: preset.revision,
    hasPortrait: portrait.has_portrait,
  })));
}

function columns(width) {
  return width >= 210 ? 3 : width >= 130 ? 2 : 1;
}

export async function loadPersona(session, {request, act, notice}) {
  const path = '/v1/characters/' + encodeURIComponent(session.character_id) + '/persona';
  let saved = await request(path);
  if (new URLSearchParams(location.search).get('tab') === 'actions') {
    el('persona-details-tab').removeAttribute('aria-current');
    el('persona-actions-tab').setAttribute('aria-current', 'page');
    return loadPortraitActions(path, pictures(saved.presets), saved.active_preset_id, {request, act, notice});
  }
  let profileId, selection, previous;
  let staged = false;
  let uploads = [];
  let batch;
  let page = 1;
  let busy = false;
  const editor = el('persona-editor');
  const imports = el('persona-recognize');
  const portrait = el('persona-portrait');
  const singleView = el('persona-single-view');
  const chosenView = el('persona-chosen-view');
  const gallery = el('persona-gallery');
  const galleryBack = el('persona-gallery-back');
  const thumbs = el('persona-thumbnails');
  const pages = el('persona-portrait-pages');
  const profileSelect = el('persona-profile-preset');
  const newPreset = el('persona-new-preset');
  const builtin = el('persona-builtin');
  const changeImage = el('persona-change-image');
  const imageInput = el('persona-image');
  const batchButton = el('persona-batch-select');
  const batchConfirm = el('persona-batch-confirm');
  const chooseOtherImage = el('persona-choose-other-image');
  el('persona-assist-option').hidden = document.body.dataset.integrations !== '1';
  const assistInput = imports.elements.namedItem('assist');
  const chatGPTInput = imports.elements.namedItem('chatgpt');
  let chatGPTAccount;
  if (document.body.dataset.integrations === '1') {
    void request('/console/api/chatgpt').then(status => {
      if (status.connected && status.model) {
        chatGPTAccount = status.active;
        el('persona-chatgpt-option').hidden = false;
      }
    }).catch(() => {});
  }
  assistInput.addEventListener('change', () => {
    if (assistInput.checked) chatGPTInput.checked = false;
  });
  chatGPTInput.addEventListener('change', () => {
    if (chatGPTInput.checked) assistInput.checked = false;
  });

  for (const group of saved.groups) {
    const card = document.createElement('section');
    card.className = 'section-card persona-field-group';
    const title = document.createElement('h2');
    title.textContent = group.label;
    const fields = document.createElement('div');
    fields.className = 'persona-field-grid';
    fields.append(...group.fields.map(fieldControl));
    card.append(title, fields);
    el('persona-fields').append(card);
  }

  function values() {
    return Object.fromEntries(Object.keys(saved.fields).map(key => [key, editor.elements.namedItem(key).value]));
  }

  function update() {
    el('persona-source').textContent = selection.length > 1
      ? '已选 ' + selection.length + ' 张立绘' : '已选 ' + selection[0].name;
    const modified = staged || profileId !== saved.active_preset_id
      || Object.entries(values()).some(([key, value]) => value !== saved.fields[key]);
    el('persona-save-state').textContent = modified ? '有未保存的修改' : '';
  }

  function apply(fields) {
    for (const [key, value] of Object.entries(fields)) {
      const control = editor.elements.namedItem(key);
      if (control) control.value = value;
    }
    update();
  }

  function imageUrl(item, thumbnail) {
    if (item.image) return item.image;
    if (!item.hasPortrait) return builtinPortrait;
    const query = new URLSearchParams({
      preset_id: item.presetId, revision: item.revision, portrait_id: item.portraitId, thumbnail,
    });
    return path + '/portrait?' + query;
  }

  function thumbnail(item, tile) {
    const image = document.createElement('img');
    image.src = imageUrl(item, true);
    image.alt = '';
    image.loading = 'lazy';
    const label = document.createElement('span');
    label.textContent = item.name;
    tile.append(image, label);
    return tile;
  }

  function renderChosen() {
    if (chosenView.hidden) return;
    chosenView.dataset.columns = String(columns(chosenView.clientWidth));
    chosenView.replaceChildren(...selection.map(item => {
      const tile = document.createElement('div');
      tile.className = 'persona-chosen-tile';
      return thumbnail(item, tile);
    }));
  }

  function showSelection() {
    batch = undefined;
    gallery.hidden = true;
    el('persona-portrait-preview').hidden = false;
    chooseOtherImage.hidden = false;
    const multiple = selection.length > 1;
    singleView.hidden = multiple;
    chosenView.hidden = !multiple;
    if (multiple) renderChosen();
    else {
      const item = selection[0];
      portrait.src = imageUrl(item, false);
      portrait.alt = item.name + ' · 完整立绘';
      el('persona-close-preview').hidden = !previous;
    }
    update();
  }

  function showGallery() {
    el('persona-portrait-preview').hidden = true;
    gallery.hidden = false;
    chooseOtherImage.hidden = true;
    renderGallery();
    galleryBack.focus({preventScroll: true});
  }

  function chooseImages(items) {
    previous = {selection, staged};
    selection = items;
    staged = true;
    showSelection();
    chooseOtherImage.focus({preventScroll: true});
  }

  function clickThumbnail(item) {
    if (busy) return;
    if (!batch) {
      chooseImages([item]);
      return;
    }
    if (batch.has(item.id)) batch.delete(item.id);
    else batch.set(item.id, item);
    renderGallery();
  }

  function renderGallery() {
    if (gallery.hidden) { renderChosen(); return; }
    const count = columns(thumbs.clientWidth);
    const track = getComputedStyle(thumbs);
    const rowHeight = parseFloat(track.gridAutoRows);
    const rowGap = parseFloat(track.rowGap);
    const rows = Math.max(1, Math.floor((thumbs.clientHeight + rowGap) / (rowHeight + rowGap)));
    const perPage = count * rows;
    const items = [...uploads, ...pictures(saved.presets)];
    const total = Math.ceil(items.length / perPage);
    page = Math.min(page, total);
    thumbs.dataset.columns = String(count);
    const active = batch || new Map(selection.map(item => [item.id, item]));
    thumbs.replaceChildren(...items.slice((page - 1) * perPage, page * perPage).map(item => {
      const button = document.createElement('button');
      button.type = 'button';
      button.disabled = busy;
      button.setAttribute('aria-label', (batch ? '选中 ' : '查看 ') + item.name + ' 立绘');
      button.setAttribute('aria-pressed', String(active.has(item.id)));
      button.addEventListener('click', () => clickThumbnail(item));
      return thumbnail(item, button);
    }));
    pages.replaceChildren(...Array.from({length: total}, (_, index) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = index + 1;
      button.disabled = busy;
      if (index + 1 === page) button.setAttribute('aria-current', 'page');
      button.addEventListener('click', () => { page = index + 1; renderGallery(); });
      return button;
    }));
    batchButton.setAttribute('aria-pressed', String(Boolean(batch)));
    batchConfirm.hidden = !batch?.size;
    batchConfirm.disabled = busy;
    const tally = el('persona-batch-count');
    tally.hidden = !batch;
    tally.textContent = batch ? '已选 ' + batch.size + ' 张' : '';
  }

  function presetOptions() {
    const group = (label, entries) => {
      const element = document.createElement('optgroup');
      element.label = label;
      element.append(...entries.map(item => new Option(item.name, item.id)));
      return element;
    };
    const template = item => ['builtin', 'legacy'].includes(item.id);
    const custom = saved.presets.filter(item => !template(item));
    const groups = [];
    if (profileId === 'draft') groups.push(new Option('新预设（未保存）', 'draft'));
    if (custom.length) groups.push(group('保存的预设', custom));
    groups.push(group('内置与本地模板', saved.presets.filter(template)));
    profileSelect.replaceChildren(...groups);
    profileSelect.value = profileId;
  }

  function setSaved() {
    profileId = saved.preset_id;
    selection = pictures(saved.presets).filter(item => item.presetId === profileId);
    previous = undefined;
    staged = false;
    uploads = [];
    presetOptions();
    apply(saved.fields);
    showSelection();
  }

  portrait.addEventListener('error', () => {
    notice('无法读取当前版本的立绘，请刷新人设页面。', true);
  });

  async function working(callback) {
    if (busy) return;
    busy = true;
    const controls = [...editor.elements, ...imports.elements, builtin, imageInput, changeImage,
      profileSelect, newPreset, batchButton, galleryBack, el('persona-close-preview'),
      chooseOtherImage];
    for (const control of controls) control.disabled = true;
    renderGallery();
    el('persona-workspace').setAttribute('aria-busy', 'true');
    try { await act(callback); }
    finally {
      busy = false;
      for (const control of controls) control.disabled = false;
      renderGallery();
      el('persona-workspace').removeAttribute('aria-busy');
    }
  }

  galleryBack.addEventListener('click', () => {
    showSelection();
    chooseOtherImage.focus({preventScroll: true});
  });
  chooseOtherImage.addEventListener('click', showGallery);
  el('persona-close-preview').addEventListener('click', () => {
    if (!previous) return;
    ({selection, staged} = previous);
    previous = undefined;
    showGallery();
    update();
  });
  batchButton.addEventListener('click', () => {
    batch = batch ? undefined : new Map();
    renderGallery();
  });
  batchConfirm.addEventListener('click', () => {
    if (!batch?.size) return;
    // 保留已选中的原默认图。其他情况使用最先选中的图。
    const first = batch.get(selection[0].id);
    const items = [...batch.values()];
    chooseImages(first ? [first, ...items.filter(item => item !== first)] : items);
  });

  changeImage.addEventListener('click', () => imageInput.click());
  imageInput.addEventListener('change', () => {
    const image = imageInput.files[0];
    if (!image) return;
    imageInput.value = '';
    void act(async () => {
      const encoded = await readImage(image);
      const entry = {id: 'upload/' + uploads.length, name: image.name, image: encoded};
      uploads.push(entry);
      if (batch) {
        batch.set(entry.id, entry);
        renderGallery();
      } else chooseImages([entry]);
    });
  });

  function selectProfile(selected) {
    void working(async () => {
      try {
        const data = await request(path + '?preset_id=' + encodeURIComponent(selected));
        if (data.revision !== saved.revision) throw Error('人设已在其他窗口保存，请刷新后选择。');
        profileId = selected;
        apply(data.fields);
      } finally { presetOptions(); }
    });
  }

  profileSelect.addEventListener('change', () => selectProfile(profileSelect.value));
  newPreset.addEventListener('click', () => {
    profileId = 'draft';
    presetOptions();
    apply({name: ''});
    editor.elements.namedItem('name').focus();
  });
  builtin.addEventListener('click', () => selectProfile('builtin'));
  editor.addEventListener('input', update);

  imports.addEventListener('submit', event => {
    event.preventDefault();
    const text = imports.elements.namedItem('text').value.trim();
    const assist = !el('persona-assist-option').hidden && assistInput.checked;
    const chatGPT = chatGPTAccount && chatGPTInput.checked;
    if (!text) { notice('先粘贴要识别的人设原文。', true); return; }
    void working(async () => {
      const result = chatGPT
        ? await request('/console/api/chatgpt/recognize', {method: 'POST', timeout: 85000,
          body: {text, client_id: chatGPTAccount}})
        : await request(path + '/recognize', {method: 'POST', timeout: 25000,
          body: {text, assist_with_model: assist}});
      apply(result.fields);
      const count = Object.keys(result.fields).length;
      const status = el('persona-recognition-status');
      status.hidden = false;
      status.textContent = (count ? `已填入 ${count} 项，可继续编辑。` : '没有识别到可填入的字段。')
        + (chatGPT && result.model_status === 'used'
          ? '已使用 ChatGPT 套餐协助识别。' : modelStatuses[result.model_status] || '');
      el('persona-unmatched').hidden = !result.unmatched;
      el('persona-unmatched-text').textContent = result.unmatched;
    });
  });

  editor.addEventListener('submit', event => {
    event.preventDefault();
    const target = ['builtin', 'legacy', 'draft'].includes(profileId) ? null : profileId;
    const body = {fields: values(), if_revision: saved.revision, preset_id: target};
    if (staged || target !== saved.active_preset_id) {
      body.portraits = selection.map(item => item.image ? {data: item.image}
        : {preset_id: item.presetId, portrait_id: item.portraitId, revision: item.revision});
    }
    void working(async () => {
      saved = await request(path, {method: 'PUT', timeout: 18000, body});
      setSaved();
      el('persona-save-state').textContent = '已保存';
    });
  });
  el('persona-workspace').hidden = false;
  setSaved();
  new ResizeObserver(renderGallery).observe(el('persona-portrait-card'));
  window.addEventListener('resize', renderGallery);
}

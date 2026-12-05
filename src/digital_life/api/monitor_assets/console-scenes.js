import {lifeSnapshot, projectionVersion, sceneProjection} from '/console/scene/projection.js';

const el = id => document.getElementById(id);
const anchors = {center: '常驻点', desk: '桌边', counter: '操作台', rest: '休息处'};
const formats = {png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp'};

const recognitionStatus = {
  preset: '内置物品。上传背景后可以配置新场景的物品。',
  unscanned: '可以手动勾选物品，也可以用视觉模型识别。',
  recognizing: '正在识别图片，识别完成后会更新物品。',
  vision: '已识别，可手动修正物品。',
  manual: '已保存手动选择的物品。',
  unavailable: '视觉模型未配置或无法启用。可以先手动勾选物品。',
  budget: '识别预算未配置或已用完。可以先手动勾选物品。',
  failed: '视觉模型未返回可用结果。可以手动勾选或重试。',
};

function option(value, name) {
  return new Option(name, value);
}

async function decodeFile(file) {
  const type = file.type || formats[file.name.split('.').at(-1).toLowerCase()];
  if (!Object.values(formats).includes(type)) throw Error('请选择 PNG、JPEG 或 WebP 图片。');
  if (file.size > 8 * 1024 * 1024) throw Error('图片最大为 8 MiB。');
  const payload = await new Promise((done, fail) => {
    const reader = new FileReader();
    reader.addEventListener('load', () => done(reader.result.split(',')[1]), {once: true});
    reader.addEventListener('error', () => fail(Error('无法读取这张图片。')), {once: true});
    reader.readAsDataURL(file);
  });
  const url = 'data:' + type + ';base64,' + payload;
  const image = new Image();
  image.src = url;
  await image.decode().catch(() => { throw Error('无法读取这张图片。'); });
  const {naturalWidth: width, naturalHeight: height} = image;
  if (Math.min(width, height) < 32 || Math.max(width, height) > 4096) {
    throw Error('背景图的宽和高需要在 32–4096 像素之间。');
  }
  return {url, payload, width, height};
}

export async function loadScenes(session, {request, act, notice, disabledPage}) {
  const root = '/v1/characters/' + encodeURIComponent(session.character_id) + '/scenes';
  const workspace = el('scene-workspace');
  const editor = el('scene-edit');
  const selector = el('scene-selection');
  const fields = editor.elements;
  const frame = el('scene-editor-preview');
  const slot = el('scene-slot');
  const file = el('scene-file');
  const reset = el('scene-reset');
  const recognize = el('scene-recognize');
  const objectOptions = el('scene-object-options');
  const save = el('scene-save');
  const add = el('new-scene');
  let config, snapshot, selected, staged, objectsEdited;
  let fileVersion = 0;

  for (const [key, name] of Object.entries(anchors)) {
    const row = document.createElement('div');
    const title = document.createElement('strong');
    title.textContent = name;
    row.append(title);
    for (const [axis, caption] of [['x', '横向'], ['y', '纵向']]) {
      const label = document.createElement('label');
      label.textContent = caption;
      const field = document.createElement('input');
      Object.assign(field, {name: key + '_' + axis, type: 'number', min: '0', max: '100', step: '1', required: true});
      field.setAttribute('aria-label', name + caption);
      label.append(field);
      row.append(label);
    }
    el('scene-anchor-fields').append(row);
  }

  function anchorValues() {
    return Object.fromEntries(Object.keys(anchors).map(key => [key,
      {x: fields[key + '_x'].valueAsNumber, y: fields[key + '_y'].valueAsNumber},
    ]));
  }

  function preview() {
    const prior = config.slots[selected];
    const edited = anchorValues();
    if (Object.values(edited).some(point => !Number.isInteger(point.x) || !Number.isInteger(point.y)
      || point.x < 0 || point.x > 100 || point.y < 0 || point.y > 100)) return;
    const asset = staged ? {digest: '0'.repeat(64), width: staged.width, height: staged.height} : prior?.asset || null;
    const scene = sceneProjection({
      scene_id: selected, name: fields.scene_name.value.trim() || '新场景', revision: config.revision,
      asset, anchors: edited, sprite_scale: fields.scale.valueAsNumber,
      bedroom: selected === 'room' && asset === null ? snapshot.scene?.bedroom : undefined,
    });
    el('scene-scale-value').textContent = fields.scale.value + '%';
    el('scene-preview-title').textContent = scene.name;
    el('scene-preview-label').textContent = '用当前角色活动预览';
    el('scene-preview-tag').textContent = staged ? '待保存' : prior?.asset ? '已导入' : prior ? '内置' : '待导入';
    frame.contentWindow?.postMessage({
      type: 'life-projection', display: 'room', projection: {
        protocol_version: projectionVersion, connection: 'connected',
        snapshot: {...snapshot, scene}, ...(staged ? {scene_image: staged.url} : {}),
      },
    }, location.origin);
  }

  function drawObjects(item, newImage = false) {
    const picked = new Set(newImage ? [] : item?.objects);
    objectOptions.replaceChildren(...Object.entries(config.object_types).map(([kind, name]) => {
      const label = document.createElement('label');
      label.className = 'scene-object';
      const input = document.createElement('input');
      Object.assign(input, {type: 'checkbox', value: kind, checked: picked.has(kind),
        disabled: !newImage && !item?.asset});
      label.append(input, document.createTextNode(name));
      return label;
    }));
    el('scene-recognition-status').textContent = newImage
      ? '保存时识别新图片。提前勾选物品会保存你的手动选择。'
      : recognitionStatus[item?.recognition || 'unscanned'];
    recognize.hidden = newImage || !item?.asset;
  }

  async function settleRecognition(id) {
    // 同图并发导入可能复用其他窗口正在进行的识别，短时轮询即可。
    for (let attempt = 0; config.slots[id]?.recognition === 'recognizing' && attempt < 14; attempt += 1) {
      await new Promise(resolve => setTimeout(resolve, 1000));
      config = await request(root);
    }
  }

  function edit(id) {
    fileVersion += 1;
    selected = id;
    staged = null;
    objectsEdited = false;
    const item = config.slots[id];
    const layout = item || config.slots.room;
    const choices = Object.values(config.slots).map(value => option(value.scene_id, value.name));
    if (!item) choices.push(option(id, '新场景'));
    slot.replaceChildren(...choices);
    slot.value = id;
    file.value = '';
    file.required = !item?.asset;
    fields.scene_name.value = item?.name || '';
    fields.scale.value = layout.sprite_scale;
    for (const key of Object.keys(anchors)) {
      fields[key + '_x'].value = layout.anchors[key].x;
      fields[key + '_y'].value = layout.anchors[key].y;
    }
    el('scene-file-status').textContent = item?.asset
      ? '已保存背景 · ' + item.asset.width + ' × ' + item.asset.height
      : selected === 'room' ? '内置卧室 · 按作息切换窗景与灯光' : 'PNG、JPEG 或 WebP，最大 8 MiB。';
    reset.hidden = !item?.asset;
    reset.textContent = id === 'room' || id === 'corridor' ? '恢复内置' : '删除场景';
    save.disabled = !item?.asset;
    drawObjects(item);
    preview();
  }

  function sceneChoices() {
    selector.elements.selection.replaceChildren(option('auto', '跟随活动'), ...Object.values(config.slots)
      .map(item => option(item.scene_id, item.name)));
    selector.elements.selection.value = config.selection;
  }

  try {
    const [settings, current] = await Promise.all([request(root), request('/console/api/snapshot')]);
    config = settings;
    snapshot = lifeSnapshot(current.life, session.character_id);
  } catch (error) {
    if (error.code === 'console_plugin_disabled') {
      return disabledPage(workspace, add, '在插件页开启「场景」即可管理背景和物品。开启场景会自动关闭桌宠。');
    }
    throw error;
  }

  frame.addEventListener('load', preview);
  editor.addEventListener('input', event => { if (event.target !== file) preview(); });
  objectOptions.addEventListener('change', () => { objectsEdited = true; });
  slot.addEventListener('change', () => edit(slot.value));
  add.addEventListener('click', () => {
    notice();
    edit('scene-' + crypto.randomUUID().slice(0, 12));
    fields.scene_name.focus();
  });
  file.addEventListener('change', () => {
    const version = ++fileVersion;
    staged = null;
    save.disabled = true;
    void act(async () => {
      try {
        if (file.files[0]) {
          const next = await decodeFile(file.files[0]);
          if (version !== fileVersion) return;
          staged = next;
          el('scene-file-status').textContent = file.files[0].name + ' · ' + next.width + ' × ' + next.height;
        }
      } finally {
        if (version === fileVersion) {
          save.disabled = !staged && !config.slots[selected]?.asset;
          objectsEdited = false;
          drawObjects(config.slots[selected], Boolean(staged));
          preview();
        }
      }
    });
  });
  editor.addEventListener('submit', event => {
    event.preventDefault();
    void act(async () => {
      const id = selected;
      const objects = objectsEdited
        ? [...objectOptions.querySelectorAll('input:checked')].map(input => input.value)
        : null;
      config = await request(root + '/' + encodeURIComponent(id), {
        method: 'PUT', timeout: 35000,
        body: {
          name: fields.scene_name.value, anchors: anchorValues(), sprite_scale: fields.scale.valueAsNumber,
          if_revision: config.revision, detect_objects: fields.detect_objects.checked,
          ...(staged ? {image_base64: staged.payload} : {}), ...(objects ? {objects} : {}),
        },
      });
      await settleRecognition(id);
      if (id === selected) edit(id);
      sceneChoices();
      notice('场景已保存。');
    }, save);
  });
  recognize.addEventListener('click', () => {
    const id = selected;
    void act(async () => {
      el('scene-recognition-status').textContent = recognitionStatus.recognizing;
      try {
        config = await request(root + '/' + encodeURIComponent(id) + '/recognize', {
          method: 'POST', timeout: 35000, body: {if_revision: config.revision},
        });
        await settleRecognition(id);
      } finally {
        if (id === selected) edit(id);
      }
    }, recognize);
  });
  reset.addEventListener('click', () => {
    const id = selected;
    if (!confirm(reset.textContent + '？')) return;
    void act(async () => {
      config = await request(root + '/' + encodeURIComponent(id), {
        method: 'DELETE', body: {if_revision: config.revision},
      });
      edit(config.slots[id] ? id : 'room');
      sceneChoices();
      notice('场景已更新。');
    }, reset);
  });
  selector.addEventListener('submit', event => {
    event.preventDefault();
    void act(async () => {
      config = await request(root + '/selection', {
        method: 'PUT', body: {selection: selector.elements.selection.value, if_revision: config.revision},
      });
      sceneChoices();
      notice('已保存优先活动地点。');
    }, event.submitter);
  });
  sceneChoices();
  edit(config.selection === 'auto' ? snapshot.scene?.scene_id || 'room' : config.selection);
  workspace.hidden = false;
  add.hidden = false;
}

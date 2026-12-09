import '/console/scene/activity-labels.js';
import {lifeSnapshot, projectionVersion} from '/console/scene/projection.js';

import {loadScenes} from '/console/assets/console-scenes.js';
import {loadPersona} from '/console/assets/console-persona.js';
import {mountActivityBrowser} from '/console/assets/console-activities.js';
import {mountDiary} from '/console/assets/console-diary.js';
import {mountWeather} from '/console/assets/console-weather.js';

const el = id => document.getElementById(id);
const pane = document.body.dataset.page;
const modes = {brain_only: '仅大脑', on_demand: '按需', normal: '常规', eco: '省电'};
const sleepLabels = {awake: '清醒', sleeping: '睡眠中', forced_sleep: '强制休眠'};
const runtimeLabels = {running: '运行中', starting: '正在启动', stopping: '准备停止', offline: '离线', recovering: '正在恢复'};
const activityStatuses = {running: '正在进行', completed: '已完成', paused: '已暂停', failed: '失败', cancelled: '已取消'};
const errors = {
  console_plugin_disabled: '此插件已关闭，可在插件页面重新开启。',
  console_settings_changed: '配置已被其他窗口修改，请刷新页面后再保存。',
  plugin_connection_changed: '插件设置已变化，页面已同步最新配置。',
  plugin_not_installed: '请先安装插件。',
  invalid_skill: '请检查技能标识、触发词和指令。',
  invalid_scene_import: '场景配置无效。请检查名称、落脚点和图片。',
  invalid_scene_image: '请上传有效的静态 PNG、JPEG 或 WebP 图片。',
  scene_image_dimensions: '图片的宽和高需要在 32–4096 像素之间。',
  scene_image_too_large: '图片最大为 8 MiB。',
  scene_image_required: '请先选择背景图片。',
  scene_settings_changed: '场景设置已被其他窗口修改，请刷新后再操作。',
  scene_not_found: '所选场景已不存在，请重新选择。',
  persona_changed: '人设已在其他窗口保存，刷新后可读取最新版本。',
  persona_preset_not_found: '这套人设预设已不存在，请刷新后再选择。',
  portrait_action_changed: '动作已在其他窗口修改，请重新打开。',
  portrait_action_not_found: '这项动作已不存在。',
  invalid_portrait_action: '请检查图像格式、帧数和动作时长。',
  invalid_persona_fields: '请填写角色名，并检查人设字段的长度。',
  invalid_persona_portrait: '请选择 2 MiB 以内的静态 PNG、JPEG 或 WebP 立绘。',
  invalid_persona_text: '请输入 12,000 字以内的人设文本。',
  chatgpt_plan_limit: 'ChatGPT 套餐已达用量限制。请前往模型设置查看用量。',
  chatgpt_plan_sign_in_required: '请在模型设置中重新授权 ChatGPT。',
  chatgpt_plan_permission: 'ChatGPT 套餐推理权限不可用，请检查授权。',
  chatgpt_plan_account_changed: 'ChatGPT 账号已切换，请刷新人设页面。',
  chatgpt_plan_unavailable: 'ChatGPT 套餐服务暂时不可用，请稍后重试。',
  project_version_exists: '这个项目版本已存在。文档有修改时，请使用新版本号。',
  project_grant_changed: '授权已变化，请刷新后再操作。',
  project_document_invalid: '请选择 250 KB 以内的 UTF-8 Markdown 文件。',
  weather_address_unavailable: '地址服务暂时不可用。',
  weather_search_limited: '请稍等一秒再搜索。',
};
let characterPath;

function node(tag, label, className) {
  const item = document.createElement(tag);
  if (label) item.textContent = label;
  if (className) item.className = className;
  return item;
}

function notice(label = '', error = false) {
  const target = el('page-notice');
  target.hidden = !label;
  target.textContent = label;
  target.dataset.tone = error ? 'error' : 'info';
}

async function request(path, {method = 'GET', body, headers = {}, timeout = 8000} = {}) {
  const response = await fetch(path, {
    method, headers: {...headers, ...(body !== undefined ? {'Content-Type': 'application/json'} : {})},
    body: body === undefined ? undefined : JSON.stringify(body), mode: 'same-origin', cache: 'no-store',
    signal: AbortSignal.timeout(timeout),
  });
  if (response.status === 401) {
    location.replace('/login');
    throw Error('请重新登录。');
  }
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    const error = new Error(errors[result.code] || '请求失败（' + (result.code || response.status) + '）。');
    error.code = result.code;
    throw error;
  }
  return response.json();
}

async function act(action, control) {
  if (control) control.disabled = true;
  notice();
  try {
    await action();
  } catch (error) {
    notice(error.message, true);
  } finally {
    if (control) control.disabled = false;
  }
}

function button(label, title, callback) {
  const control = node('button', label);
  control.type = 'button';
  control.setAttribute('aria-label', title);
  control.addEventListener('click', () => void act(callback, control));
  return control;
}

function activityName(kind) {
  return window.lifeActivities.get(kind) || (kind ? '其他活动' : '暂时空闲');
}

const activityCategories = [
  ['moon', '作息与身体', ['sleep', 'bathroom', 'wash_up', 'shower', 'stretch', 'short_rest', 'care_rest', 'take_remedy', 'consult_clinic']],
  ['food', '吃饭与饮水', ['boil_water', 'prepare_noodles', 'eat_noodles', 'cook', 'order_food', 'eat_meal', 'drink_water', 'brew_tea', 'drink_tea', 'grind_coffee', 'brew_coffee', 'drink_coffee', 'drink_milk']],
  ['book', '阅读与创作', ['read', 'draft', 'craft', 'assemble_model']],
  ['phone', '电子设备', ['use_phone', 'use_computer']],
  ['game', '休闲与宠物', ['walk', 'game', 'feed_cat', 'play_with_cat']],
  ['spark', '房间与维护', ['clean', 'wipe_down', 'clean_litter', 'maintain_server']],
];
const iconsByActivity = new Map(activityCategories.flatMap(([icon, , kinds]) => kinds.map(kind => [kind, icon])));

function overviewIcon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS(svg.namespaceURI, 'use');
  svg.setAttribute('class', 'overview-icon');
  svg.setAttribute('aria-hidden', 'true');
  use.setAttribute('href', '#ov-' + name);
  svg.append(use);
  return svg;
}

function formatTime(time, timezone, options) {
  return new Intl.DateTimeFormat('zh-CN', {hourCycle: 'h23', timeZone: timezone, ...options})
    .format(new Date(time));
}

function drawMeters(id, rows, values, factor) {
  el(id).replaceChildren(...rows.map(([key, label]) => {
    const raw = values?.[key];
    const percentage = Number.isFinite(raw) ? Math.round(raw * factor) : null;
    const row = node('div');
    const caption = node('div', '', 'meter-info');
    caption.append(node('span', label), node('strong', percentage === null ? '—' : percentage + '%'));
    row.append(caption);
    if (percentage !== null) {
      const progress = document.createElement('progress');
      progress.max = 100;
      progress.value = percentage;
      progress.dataset.meter = key;
      progress.setAttribute('aria-label', label);
      row.append(progress);
    }
    return row;
  }));
}

function drawTimeline(life) {
  const timeline = el('life-events');
  const rows = life.events.slice(-8).reverse().map(event => {
    const {type, data} = event;
    const label = type === 'activity.changed' || type === 'room.background_changed'
      ? activityName(data.kind) + ' · ' + (activityStatuses[data.status] || '状态变化')
      : type === 'room.action_result'
        ? activityName(data.activity_kind) + ' · ' + ({started: '已执行', resumed: '已续做', paused: '已暂停', completed: data.summary || '已完成'}[data.result])
        : type === 'life.goal_changed' ? data.title
          : type === 'sleep.changed' ? sleepLabels[data.phase] : runtimeLabels[data.status];
    const row = node('li');
    const time = node('time', formatTime(event.occurred_at, life.world_timezone, {
      month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit',
    }));
    time.dateTime = event.occurred_at;
    row.append(node('span', '', 'timeline-marker'), node('strong', label || '状态已更新'), time);
    return row;
  });
  timeline.replaceChildren(...(rows.length ? rows : [node('li', '暂无活动记录。', 'subtle')]));
}

function todayActivities(life) {
  const zone = life.world_timezone;
  const dayStyle = {dateStyle: 'short'};
  const today = formatTime(life.world_time, zone, dayStyle);
  const rows = [], used = new Set(), states = new Map();
  for (const event of [...life.events].reverse()) {
    const {type, data, occurred_at: at} = event;
    if (formatTime(at, zone, dayStyle) !== today) continue;
    if (type === 'sleep.changed') {
      if (sleepLabels[data.phase]) rows.push({at, kind: 'sleep', label: sleepLabels[data.phase]});
    } else if (type === 'activity.changed') {
      if (!states.has(data.activity_id)) states.set(data.activity_id, data.status);
      if (data.status !== 'running' || used.has(data.activity_id)) continue;
      used.add(data.activity_id);
      rows.push({at, kind: data.kind, label: activityName(data.kind), id: data.activity_id, status: states.get(data.activity_id)});
    }
  }
  return rows;
}

function mountTodayTrack(browser) {
  const filters = el('activity-filters'), timeline = el('today-track');
  let filter = 'list', rows = [], zone, previous;
  function draw() {
    const visible = rows.filter(row => filter === 'list' || iconsByActivity.get(row.kind) === filter).slice(0, 6);
    const entries = visible.map(({at, kind, label, id, status}) => {
      const row = node('li');
      const openable = browser && id;
      const content = node(openable ? 'button' : 'div', '', 'overview-event');
      if (openable) {
        content.type = 'button';
        content.addEventListener('click', () => browser.show({activity_id: id, kind, started_at: at, status}));
      }
      const time = node('time', formatTime(at, zone, {hour: '2-digit', minute: '2-digit'}));
      time.dateTime = at;
      const mark = node('span', '', 'overview-event-icon');
      mark.append(overviewIcon(iconsByActivity.get(kind) || 'list'));
      content.append(time, mark, node('span', label), node('span', activityStatuses[status], 'subtle'));
      row.append(content);
      return row;
    });
    const empty = filter === 'list' ? '今天还没有活动记录。' : '暂无此类活动记录。';
    timeline.replaceChildren(...(entries.length ? entries : [node('li', empty, 'subtle')]));
  }
  for (const [icon, label] of [['list', '全部'], ...activityCategories]) {
    const button = node('button');
    button.type = 'button';
    button.setAttribute('aria-pressed', String(icon === filter));
    button.append(overviewIcon(icon), document.createTextNode(label));
    button.addEventListener('click', () => {
      filter = icon;
      for (const control of filters.children) control.setAttribute('aria-pressed', String(control === button));
      draw();
    });
    filters.append(button);
  }
  return life => {
    zone = life.world_timezone;
    rows = todayActivities(life);
    const key = JSON.stringify([zone, rows]);
    if (key === previous) return;
    previous = key;
    filters.hidden = !rows.length;
    if (filters.hidden) {
      filter = 'list';
      for (const control of filters.children) control.setAttribute('aria-pressed', String(control === filters.firstElementChild));
    }
    draw();
  };
}

function drawOverview(data) {
  const {life, display, wellbeing, profile, counts, wake} = data;
  const desktop = display === 'desktop';
  const running = life.runtime_status === 'running';
  const sleeping = life.sleep_phase === 'sleeping' || life.sleep_phase === 'forced_sleep';
  const mood = wellbeing.affect?.mood;
  const moodLabel = !Number.isFinite(mood) ? '待记录' : mood > .12 ? '愉快' : mood < -.12 ? '略显低落' : '平静';
  const activity = life.primary_activity;
  const active = activity?.status === 'running';
  el('overview-name').textContent = profile.name;
  const portrait = el('overview-portrait');
  if (portrait.dataset.revision !== String(profile.revision)) {
    portrait.dataset.revision = String(profile.revision);
    if (profile.revision) portrait.src = characterPath + '/persona/portrait?thumbnail=true&revision=' + profile.revision;
    else portrait.src = '/console/assets/makotsu-portrait.webp';
  }
  el('snapshot-status').textContent = runtimeLabels[life.runtime_status] || '状态未知';
  el('snapshot-status').dataset.tone = running ? 'up' : 'neutral';
  el('world-clock').textContent = formatTime(life.world_time, life.world_timezone, {
    month: 'long', day: 'numeric', weekday: 'long', hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
  });
  el('overview-wake').hidden = !wake.available || (!sleeping && life.runtime_status !== 'offline');
  const scene = life.scene;
  const washroom = scene?.bedroom?.camera === 'washroom';
  const sceneName = washroom ? 'Makotsu 的盥洗间' : scene?.name;
  const sceneContext = el('scene-context');
  el('scene-context-icon').setAttribute('href', !desktop && scene?.bedroom && !washroom ? '#ov-bed' : '#ov-pin');
  el('scene-heading').textContent = desktop ? '桌面画面' : '生活画面';
  sceneContext.textContent = desktop ? '电脑' : scene ? sceneName
    : life.environment === 'scenes' ? '等待可用地点' : '基础角色画面';
  const period = scene?.bedroom?.period;
  const periodTag = el('scene-period');
  const periodLabels = {dawn: '清晨', day: '日间', dusk: '黄昏', night: '夜间'};
  periodTag.hidden = desktop || !periodLabels[period];
  if (!periodTag.hidden) {
    periodTag.querySelector('use').setAttribute('href', period === 'night' ? '#ov-moon' : '#ov-sun');
    periodTag.querySelector('span').textContent = periodLabels[period];
  }
  el('scene-settings-link').hidden = document.body.dataset.presentation !== '1';
  const startedAt = sleeping ? life.sleep_since : active ? activity.started_at : null;
  const elapsed = Math.max(0, Math.floor((Date.parse(life.world_time) - Date.parse(startedAt)) / 1000));
  el('current-activity').textContent = sleeping ? sleepLabels[life.sleep_phase]
    : active ? activity.night_trip ? '夜起去洗手间' : activityName(activity.kind) : '暂时空闲';
  const parallel = life.background_activities.map(item => activityName(item.kind));
  const detail = [];
  if (Number.isFinite(elapsed)) detail.push('已持续 ' + formatDuration(elapsed));
  if (!sleeping && !active && activity) detail.push(activityName(activity.kind) + ' · ' + activityStatuses[activity.status]);
  if (parallel.length) detail.push('同时进行 ' + parallel.join('、'));
  el('current-detail').textContent = detail.join(' · ');
  const goalLine = el('current-goal');
  const goal = life.goal;
  goalLine.hidden = !goal || goal.status === 'completed' || goal.status === 'abandoned';
  if (!goalLine.hidden) {
    goalLine.textContent = goal.title + ' · '
      + (goal.status === 'waiting' ? '复查 ' : '下次检查 ')
      + formatTime(goal.review_at, life.world_timezone, {hour: '2-digit', minute: '2-digit'});
  }
  el('current-mood').textContent = '心情 · ' + moodLabel;
  el('current-mode').textContent = (modes[data.mode] || '当前') + '模式';
  const wakeAt = wake.alarm_at || wake.morning_at;
  el('current-wake').hidden = !wakeAt;
  if (wakeAt) {
    el('current-wake').textContent = (wake.alarm_at ? '闹钟 ' : '预计起床 ')
      + formatTime(wakeAt, life.world_timezone, {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'});
  }
  const numbers = new Intl.NumberFormat('zh-CN');
  el('today-completed').textContent = numbers.format(counts.activities) + ' 项';
  el('active-memories').textContent = numbers.format(counts.memories) + ' 条';
  el('sleep-phase').textContent = sleepLabels[life.sleep_phase] || '未知';
  el('mood-reading').textContent = moodLabel;
  drawMeters('mood-meters', [['boredom', '无聊度'], ['pressure', '压力'], ['social_energy', '社交精力']], wellbeing.affect, 100);
  const health = {healthy: '健康', ill: '身体不适', fever: '发烧'};
  const postures = {standing: '站立', walking: '行走', seated: '坐着', crouching: '蹲下', lying: '躺卧', resting: '休息'};
  const body = wellbeing.body;
  el('body-health').textContent = body ? [health[body.health], body.temperature_c.toFixed(1) + ' °C', postures[body.posture]].filter(Boolean).join(' · ') : '等待状态';
  drawMeters('body-meters', [['energy', '体力'], ['hunger', '饥饿度'], ['thirst', '口渴度'],
    ['cleanliness', '清洁度'], ['hygiene_discomfort', '卫生不适'], ['pain', '疼痛度'],
    ['bathroom_need', '如厕需求']], wellbeing.body, 1);
  el('observed-at').textContent = formatTime(life.observed_at, life.world_timezone, {hour: '2-digit', minute: '2-digit', second: '2-digit'});
  drawTimeline(life);
}

const activityObjects = new Map([
  ['use_phone', ['phone', '虚拟手机']],
  ['prepare_noodles', ['packet', '泡面包装']], ['eat_noodles', ['bowl', '面碗']],
  ['boil_water', ['kettle', '水壶']], ['drink_water', ['desk-glass', '水杯']],
  ['brew_tea', ['tea', '茶具']], ['drink_tea', ['tea', '茶具']], ['drink_milk', ['desk-mug', '杯子']],
  ['grind_coffee', ['desk-mug', '咖啡道具']], ['brew_coffee', ['desk-mug', '咖啡杯']], ['drink_coffee', ['desk-mug', '咖啡杯']],
  ['read', ['desk-book', '书本']], ['draft', ['notepad', '草稿本']], ['wash_up', ['toothbrush', '牙刷']],
  ['shower', ['face-towel', '毛巾']], ['cook', ['full-plate', '餐盘']], ['eat_meal', ['full-plate', '餐盘']],
]);

function mountActivityImage() {
  const label = el('activity-image-label'), image = el('activity-image');
  const board = el('activity-game'), lanes = [...board.children], empty = el('activity-image-empty');
  let previous;
  image.addEventListener('error', () => {
    image.hidden = true;
    empty.textContent = '暂时无法加载画面。';
    empty.hidden = false;
  });
  return snapshot => {
    const scene = snapshot.scene;
    const activity = snapshot.sleep_phase === 'awake' && snapshot.activity?.status === 'running' ? snapshot.activity : null;
    const game = activity?.game;
    const object = activityObjects.get(activity?.kind);
    let source = '', caption = '';
    if (game) {
      caption = '内置游戏';
    } else if (object) {
      const [asset, description] = object;
      source = '/console/scene/assets/objects/' + asset + '.webp';
      caption = activity.noodle_timeline?.product?.name || description;
    } else if (scene?.bedroom) {
      const bedroom = scene.bedroom;
      const lighting = bedroom.period === 'night' && bedroom.lamp_on ? 'night-lamp' : bedroom.period;
      source = '/console/scene/assets/bedroom/' + (bedroom.camera === 'washroom' ? 'washroom' : lighting) + '.webp';
      caption = bedroom.camera === 'washroom' ? '盥洗间' : scene.name;
    } else if (scene?.asset) {
      source = '/v1/characters/' + encodeURIComponent(snapshot.character_id) + '/life/scene-assets/' + scene.asset.digest;
      caption = scene.name;
    }
    const key = JSON.stringify([source, caption, game]);
    if (key === previous) return;
    previous = key;
    label.textContent = caption;
    board.hidden = !game;
    image.hidden = !source;
    empty.hidden = Boolean(source || game);
    empty.textContent = '暂无可显示的活动画面。';
    if (game) {
      board.setAttribute('aria-label', `内置游戏，第 ${game.frame} 帧，角色在第 ${game.lane + 1} 道，障碍在第 ${game.blocked_lane + 1} 道`);
      lanes.forEach((lane, index) => {
        lane.toggleAttribute('data-player', index === game.lane);
        lane.toggleAttribute('data-obstacle', index === game.blocked_lane);
      });
    } else if (source) {
      image.alt = caption;
      image.dataset.fit = object ? 'contain' : 'cover';
      if (image.getAttribute('src') !== source) image.src = source;
    } else {
      image.removeAttribute('src');
    }
  };
}

function loadOverview(session) {
  const frame = el('scene');
  const activities = document.body.dataset.presentation === '1'
    ? mountActivityBrowser({request, node, activityName, activityStatuses, formatTime}) : null;
  el('activity-details').hidden = !activities;
  const refreshDiary = activities ? mountDiary({request, node, formatTime}) : null;
  const refreshWeather = activities ? mountWeather({request, node, act, formatTime, overviewIcon}) : null;
  el('weather').hidden = !refreshWeather;
  el('weather-shortcut').hidden = !refreshWeather;
  el('weather-location-link').addEventListener('click', () => { el('weather-location').open = true; });
  const drawTodayTrack = mountTodayTrack(activities);
  const drawActivityImage = mountActivityImage();
  const rail = document.querySelector('.overview-rail');
  document.addEventListener('click', event => {
    if (rail.contains(event.target)) return;
    const active = rail.querySelector('details[open]');
    if (active) active.open = false;
  });
  rail.addEventListener('keydown', event => {
    const active = rail.querySelector('details[open]');
    if (event.key !== 'Escape' || !active) return;
    active.open = false;
    active.querySelector('summary').focus();
  });
  let packet;
  let pending;
  const publish = () => {
    if (packet) frame.contentWindow?.postMessage(packet, location.origin);
  };
  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.source !== frame.contentWindow) return;
    if (event.data?.type === 'life-scene-listening') publish();
    if (event.data?.type === 'life-scene-first-frame') {
      frame.setAttribute('data-live', '');
      el('scene-preview').hidden = true;
    }
  });
  frame.addEventListener('load', publish);
  // 快照失败时保留同一版本的指标和画面，只标记连接状态。
  async function readOverview() {
    try {
      const data = await request('/console/api/snapshot');
      const snapshot = lifeSnapshot(data.life, session.character_id);
      packet = {type: 'life-projection', display: data.display,
        projection: {protocol_version: projectionVersion, connection: 'connected', snapshot}};
      drawOverview(data);
      drawTodayTrack(data.life);
      drawActivityImage(snapshot);
      activities?.refresh(data.life);
      refreshDiary?.(data.life);
      publish();
    } catch {
      el('snapshot-status').textContent = packet ? '连接中断 · 上次记录' : '暂时无法获取状态';
      el('snapshot-status').dataset.tone = 'neutral';
      el('overview-wake').hidden = true;
      if (packet) {
        packet.projection.connection = 'disconnected';
        publish();
      }
    }
  }
  function refresh() {
    if (document.hidden) return;
    pending ??= readOverview().finally(() => { pending = undefined; });
    return pending;
  }
  const portrait = el('overview-portrait');
  portrait.addEventListener('error', () => {
    const fallback = '/console/assets/makotsu-portrait.webp';
    if (portrait.getAttribute('src') !== fallback) portrait.src = fallback;
  });
  el('overview-refresh').addEventListener('click', event => void act(async () => {
    await Promise.all([refresh(), refreshWeather?.()]);
  }, event.currentTarget));
  el('overview-wake').addEventListener('click', event => void act(async () => {
    const revision = packet?.projection.snapshot.state_revision;
    const applied = await submitRuntimeCommand('wake', {}, revision);
    await refresh();
    notice(applied ? '已唤醒角色。' : '唤醒指令已排队。');
  }, event.currentTarget));
  document.addEventListener('visibilitychange', () => void refresh());
  setInterval(() => void refresh(), 3000);
  return refresh();
}

function pluginRow(name, description, enabled, actions, status) {
  const row = node('article', '', 'plugin-row');
  const overview = node('div');
  overview.append(node('h3', name), node('p', description, 'subtle'));
  const options = node('div', '', 'plugin-actions');
  const badge = node('span', status || (enabled ? '已开启' : '已关闭'), 'status-chip');
  badge.dataset.tone = enabled ? 'up' : 'neutral';
  options.append(badge, ...actions);
  row.append(overview, options);
  return row;
}

function pluginSwitch(name, path, entry, label, changes) {
  return button(label, label + name, async () => {
    if (changes.installed === false && !confirm('卸载' + name + '？之后可以从当前包重新安装。')) return;
    try {
      await request(path, {method: 'PUT', body: {...changes, if_revision: entry.connection_revision}});
    } finally {
      await loadPlugins();
    }
  });
}

async function loadPlugins() {
  const desktopList = el('desktop-plugins');
  const desktopSection = desktopList.closest('section');
  const hasDesktop = document.body.dataset.presentation === '1';
  desktopSection.hidden = !hasDesktop;

  const {plugins} = await request('/console/api/plugins');
  el('console-plugins').replaceChildren(...plugins
    .filter(entry => entry.page !== '/console/accounts' || document.body.dataset.integrations === '1')
    .filter(entry => entry.page !== '/console/scenes' || hasDesktop)
    .map(entry => {
      const action = pluginSwitch(entry.name, '/console/api/plugins/' + entry.plugin_id, entry,
        entry.enabled ? '关闭' : '开启', {enabled: !entry.enabled});
      const link = node('a', '打开');
      link.href = entry.page;
      return pluginRow(entry.name, entry.description, entry.enabled, entry.enabled ? [link, action] : [action]);
    }));
  if (!hasDesktop) return;

  const {desktop, plugins: surfaces} = await request(characterPath + '/presentation-plugins');
  const masterLabel = desktop.enabled ? '关闭' : '开启';
  const master = pluginRow('桌面总开关', '统一控制桌宠与生活壁纸。', desktop.enabled, [
    pluginSwitch('桌面总开关', characterPath + '/desktop-plugin', desktop, masterLabel, {enabled: !desktop.enabled}),
  ]);
  const rows = surfaces.map(plugin => {
    const {name, plugin_id: id} = plugin.manifest;
    const path = characterPath + '/presentation-plugins/' + encodeURIComponent(id);
    const description = id === 'builtin.desktop-pet'
      ? '开启后电脑成为唯一场景，场景插件自动关闭。可在桌面点击互动。'
      : '把当前地点和活动显示为生活壁纸。';
    const actions = plugin.installed
      ? [pluginSwitch(name, path, plugin, plugin.enabled ? '关闭' : '开启', {enabled: !plugin.enabled}),
        pluginSwitch(name, path, plugin, '卸载', {enabled: false, installed: false})]
      : [pluginSwitch(name, path, plugin, '安装', {enabled: false, installed: true})];
    const status = !plugin.installed ? '已卸载' : plugin.enabled && !desktop.enabled ? '随桌面暂停' : '';
    return pluginRow(name, description, desktop.enabled && plugin.enabled, actions, status);
  });
  desktopList.replaceChildren(master, ...rows);
}

function disabledPage(workspace, topButton, message = errors.console_plugin_disabled) {
  workspace.hidden = true;
  if (topButton) topButton.hidden = true;
  notice(message);
  const link = node('a', '前往插件');
  link.href = '/console/plugins';
  el('page-notice').append(' ', link);
}

async function loadSkills() {
  const form = el('skill-form');
  const fields = form.elements;
  let selected;
  let skills = [];

  function edit(skill) {
    selected = skill;
    form.reset();
    fields.id.readOnly = Boolean(skill);
    if (skill) {
      fields.id.value = skill.skill_id;
      fields.name.value = skill.name;
      fields.description.value = skill.description;
      fields.triggers.value = skill.triggers.join('，');
      fields.instructions.value = skill.instructions;
      fields.enabled.checked = skill.enabled;
    }
    el('skill-heading').textContent = skill ? '编辑 Skill' : '添加 Skill';
    const buttons = skills.map(item => {
      const label = item.name + (item.enabled ? '' : ' · 已关闭');
      const control = button(label, label, () => edit(item));
      control.setAttribute('aria-pressed', String(skill?.skill_id === item.skill_id));
      return control;
    });
    el('skill-items').replaceChildren(...(buttons.length ? buttons : [node('p', '暂无 Skill。', 'subtle')]));
  }

  try {
    ({skills} = await request('/console/api/skills'));
  } catch (error) {
    if (error.code === 'console_plugin_disabled') return disabledPage(el('skills-workspace'), el('new-skill'));
    throw error;
  }
  el('new-skill').addEventListener('click', () => {
    notice();
    edit(null);
    fields.id.focus();
  });
  el('import-skill').addEventListener('change', () => void act(async () => {
    const file = el('import-skill').files[0];
    if (!file) return;
    if (file.size > 24000) throw Error('文件太大，请选用不超过 6000 字的指令。');
    const content = await file.text();
    if (content.length > fields.instructions.maxLength) throw Error('文件内容超过 6000 字。');
    fields.instructions.value = content;
  }));
  form.addEventListener('submit', event => {
    event.preventDefault();
    void act(async () => {
      const id = fields.id.value;
      const triggers = [...new Set(fields.triggers.value.split(/[，,\r\n]+/).map(term => term.trim()).filter(Boolean))];
      if (!triggers.length || triggers.length > 12 || triggers.some(value => value.length > 80)) {
        throw Error('请设置 1 到 12 个触发词，每个最多 80 字。');
      }
      await request('/console/api/skills/' + encodeURIComponent(id), {
        method: 'PUT', body: {name: fields.name.value, description: fields.description.value,
          triggers, instructions: fields.instructions.value, enabled: fields.enabled.checked,
          if_revision: selected?.revision || 0},
      });
      ({skills} = await request('/console/api/skills'));
      edit(skills.find(item => item.skill_id === id));
      notice('Skill 已保存。');
    }, event.submitter);
  });
  edit(skills[0]);
  el('skills-workspace').hidden = false;
  el('new-skill').hidden = false;
}

function formatDuration(seconds) {
  if (seconds < 60) return seconds + ' 秒';
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds % 3600 / 60);
  return (hours ? hours + ' 小时 ' : '') + minutes + ' 分钟';
}

async function submitRuntimeCommand(type, args, revision) {
  const {status_url: path} = await request('/console/api/server/commands', {
    method: 'POST', headers: {'Idempotency-Key': crypto.randomUUID()},
    body: {type, args, ...(revision ? {if_revision: revision} : {})},
  });
  for (let index = 0; index < 20; index += 1) {
    const result = await request(path);
    if (result.status === 'failed') throw Error('角色指令失败（' + (result.code || result.error?.code || '请检查角色状态') + '）。');
    if (result.status === 'succeeded') return true;
    await new Promise(done => setTimeout(done, 450));
  }
  return false;
}

async function loadServer() {
  const limits = el('server-limits');
  const field = limits.elements.max_calls_per_round;
  let current;
  async function render() {
    const data = await request('/console/api/server');
    current = data;
    el('server-status').textContent = runtimeLabels[data.runtime_status] || '未知';
    el('server-status').dataset.tone = data.runtime_status === 'running' ? 'up' : 'neutral';
    el('server-uptime').textContent = formatDuration(data.uptime_seconds);
    el('server-current-mode').textContent = modes[data.mode] || '—';
    el('server-sleep').textContent = sleepLabels[data.sleep_phase] || '—';
    el('server-mode').value = data.mode;
    field.value = data.max_calls_per_round;
    el('background-limit').textContent = '当前模式的后台每轮上限为 ' + data.background_max_calls + ' 步。';
    el('server-mode-form').hidden = !data.commands.includes('set_mode');
    for (const control of el('server-commands').querySelectorAll('button')) {
      control.hidden = !data.commands.includes(control.dataset.command);
    }
    const usage = await request(characterPath + '/usage');
    const counts = [['调用', usage.call_count], ['输入 token', usage.input_tokens], ['输出 token', usage.output_tokens],
      ['缓存输入', usage.cached_input_tokens]];
    if (usage.unreported_call_count) counts.push(['待统计', usage.unreported_call_count]);
    const format = new Intl.NumberFormat('zh-CN');
    el('server-usage').replaceChildren(...counts.map(([label, count]) => {
      const item = node('div');
      item.append(node('span', label, 'subtle'), node('strong', format.format(count)));
      return item;
    }));
  }
  try {
    await render();
  } catch (error) {
    if (error.code === 'console_plugin_disabled') return disabledPage(el('server-workspace'));
    throw error;
  }

  async function command(type, args = {}) {
    const applied = await submitRuntimeCommand(type, args);
    await render();
    notice(applied ? '角色指令已执行。' : '指令已排队，等待运行器处理。');
  }

  limits.addEventListener('submit', event => {
    event.preventDefault();
    void act(async () => {
      await request('/console/api/server/limits', {method: 'PUT',
        body: {max_calls_per_round: field.valueAsNumber, if_revision: current.revision}});
      await render();
      notice('调用限制已保存，下一次模型调用即按新上限检查。');
    }, event.submitter);
  });
  el('server-mode-form').addEventListener('submit', event => {
    event.preventDefault();
    void act(() => command('set_mode', {mode: el('server-mode').value}), event.submitter);
  });
  el('server-commands').addEventListener('click', event => {
    const control = event.target.closest('[data-command]');
    if (control) void act(() => command(control.dataset.command), control);
  });
  el('server-workspace').hidden = false;
}

async function loadProjects() {
  const path = '/console/api/projects';
  async function refresh() {
    const [{documents, actions}, workspace] = await Promise.all([
      request(path), request(path + '/workspace'),
    ]);
    el('character-workspace').hidden = !workspace.configured;
    el('workspace-download').hidden = workspace.latest?.result !== 'written';
    const latest = workspace.latest;
    el('workspace-status').textContent = !workspace.enabled ? '工作区插件已关闭。'
      : !latest ? '等待角色完成一次草稿检查点。'
      : latest.result === 'written' ? `已写入第 ${latest.revision} 版 · 回执 ${latest.receipt_id}`
      : latest.result === 'name_conflict' ? '同名文件内容不同，原文件已保留。'
      : '写入未完成，请检查角色资料目录。';
    const entries = documents.map(item => {
      const row = node('article', '', 'list-item');
      row.append(node('strong', `${item.title} · 第 ${item.version} 版`),
        node('span', item.authorized ? '已授权检查' : '授权已撤回', 'subtle'));
      if (item.authorized) row.append(button('撤回授权', '撤回文档检查授权', async () => {
        await request(path + '/' + item.project_key + '/revoke', {
          method: 'POST', body: {version: item.version, revision: item.revision},
        });
        await refresh();
      }));
      return row;
    });
    el('project-documents').replaceChildren(...(entries.length ? entries : [node('p', '暂无已导入的文档。', 'subtle')]));
    const receipts = actions.map(action => {
      const row = node('article', '', 'list-item');
      const operation = action.action === 'footnotes' ? '检查脚注' : '检查目录';
      row.append(node('strong', `${action.title} · 第 ${action.version} 版 · ${operation}`));
      const result = action.result;
      if (action.status === 'completed') {
        row.append(node('p', action.action === 'footnotes'
          ? `${result.references} 处引用，${result.definitions} 条定义`
          : `${result.headings} 处标题，${result.level_jumps} 次层级跳跃`));
        if (result.missing?.length) row.append(node('p', '缺少定义 · ' + result.missing.join('、')));
        if (result.duplicate?.length) row.append(node('p', '重复定义 · ' + result.duplicate.join('、')));
        row.append(node('small', '回执 ' + result.receipt_event_id, 'subtle'));
      } else {
        row.append(node('p', action.status === 'pending' ? '等待检查' : '安排或授权发生变化，检查已取消。'));
      }
      return row;
    });
    el('project-results').replaceChildren(...(receipts.length ? receipts : [node('p', '暂无检查结果。', 'subtle')]));
  }
  const form = el('project-import');
  form.addEventListener('submit', event => {
    event.preventDefault();
    void act(async () => {
      const file = form.elements.document.files[0];
      if (!file || file.size > 250000) throw Error(errors.project_document_invalid);
      const markdown = new TextDecoder('utf-8', {fatal: true}).decode(await file.arrayBuffer());
      await request(path, {
        method: 'POST',
        body: {title: form.elements.title.value, version: Number(form.elements.version.value), markdown},
      });
      form.reset();
      notice('已授权检查。可以在桌宠对话中告诉她项目版本和下一步。');
      await refresh();
    }, event.submitter);
  });
  el('project-refresh').addEventListener('click', event => void act(refresh, event.currentTarget));
  await refresh();
}

async function start() {
  const session = await window.consoleSession;
  if (!session) return;
  characterPath = '/v1/characters/' + encodeURIComponent(session.character_id);
  const handlers = {
    overview: loadOverview, plugins: loadPlugins, skills: loadSkills, server: loadServer,
    projects: loadProjects,
    scenes: () => loadScenes(session, {request, act, notice, disabledPage}),
    persona: () => loadPersona(session, {request, act, notice}),
  };
  await act(() => handlers[pane]?.(session));
}
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => void start(), {once: true});
} else {
  void start();
}

"use strict";

const el = id => document.getElementById(id);
const labels = {
  sleep: {awake: "醒着", sleeping: "自然睡眠", forced_sleep: "强制休眠"},
  cause: {manual: "手动休眠", planned_stop: "计划停机", unexpected_stop: "运行器意外中断"},
  runtime: {running: "在线", stopping: "正在停止", offline: "离线", starting: "正在启动", recovering: "正在恢复", unknown: "未知"},
  mode: {brain_only: "仅大脑", on_demand: "按需", normal: "常规", eco: "省电"},
  activity: {
    draft: "写草稿", boil_water: "烧水", prepare_noodles: "煮泡面", eat_noodles: "吃泡面",
    brew_tea: "泡茶", drink_tea: "喝茶", read: "阅读", clean: "整理房间", craft: "做手工",
    use_phone: "使用手机", use_computer: "使用电脑", bathroom: "如厕", cook: "做饭",
    wash_up: "洗漱", stretch: "拉伸", short_rest: "午间小憩",
    drink_milk: "喝热牛奶", shower: "洗澡", wipe_down: "简单清洁",
    care_rest: "身体不适，正在休息", take_remedy: "模拟用药", consult_clinic: "模拟就医",
    clean_litter: "清理猫砂",
    order_food: "等外卖", eat_meal: "用餐", game: "打内置游戏", maintain_server: "维护虚拟服务器",
    assemble_model: "拼胶", feed_cat: "喂虚拟猫", play_with_cat: "逗虚拟猫"
  },
  activityState: {running: "进行中", paused: "已暂停", completed: "已完成", failed: "未完成", cancelled: "已取消"},
  alarm: {armed: "待触发", fired: "已触发", cancelled: "已取消", missed: "已错过"},
  event: {
    "activity.changed": "活动变化", "room.background_changed": "后台活动变化",
    "room.goal_selected": "选定目标", "room.draft_checkpoint": "保存草稿进度",
    "life.goal_changed": "生活目标变化",
    "room.inventory_changed": "库存变化", "sleep.changed": "休眠变化", "mode.changed": "运行模式变化",
    "room.operation_recorded": "物件操作记录",
    "message.received": "收到消息", "message.delivery_changed": "递送变化",
    "wake_alarm.changed": "唤醒计划变化", "observation.recorded": "记录观察"
  },
  source: {runtime: "角色运行器", control: "控制服务", channel: "聊天渠道", sensor: "观察源"},
  command: {
    force_sleep: "强制休眠", resume: "恢复活动", wake: "管理员唤醒", prepare_shutdown: "准备停机",
    set_mode: "应用运行模式", set_wake_alarm: "设置闹钟", cancel_wake_alarm: "取消闹钟"
  }
};
const commandButtons = [...document.querySelectorAll("[data-command]")];
const eventLimit = 50;
let active = null;

function label(group, key) {
  return Object.hasOwn(labels[group], key) ? labels[group][key] : (key || "—");
}

class ApiError extends Error {
  constructor(status, code) {
    super(code || ("HTTP " + status));
    this.status = status;
  }
}

function connectionStatus(value, state) {
  el("connection-status").textContent = value;
  el("connection-status").dataset.state = state;
}

function valid(session) {
  return active === session && !session.abort.signal.aborted;
}

function api(session, path, options = {}) {
  const url = new URL(path, location.origin);
  if (url.origin !== location.origin || !url.pathname.startsWith("/v1/")) {
    throw new Error("无法验证 API 地址");
  }
  return fetch(url, {
    ...options,
    credentials: "omit",
    mode: "same-origin",
    redirect: "error",
    cache: "no-store",
    signal: options.signal || session.abort.signal,
    headers: {...options.headers, Authorization: "Bearer " + session.token},
  });
}

async function json(session, path, options) {
  const request = timedRequest(session, 12000);
  try {
    const response = await api(session, path, {...options, signal: request.signal});
    if (!response.ok) {
      const problem = await response.json().catch(() => null);
      throw new ApiError(response.status, problem?.code);
    }
    return await response.json();
  } finally {
    request.finish();
  }
}

function timedRequest(session, deadline) {
  const controller = new AbortController();
  const abort = () => controller.abort();
  let timer;
  const reset = () => {
    clearTimeout(timer);
    timer = setTimeout(abort, deadline);
  };
  if (session.abort.signal.aborted) abort();
  else session.abort.signal.addEventListener("abort", abort, {once: true});
  reset();
  return {
    signal: controller.signal,
    reset,
    finish: () => {
      clearTimeout(timer);
      session.abort.signal.removeEventListener("abort", abort);
    }
  };
}

function timeLabel(value, zone, options) {
  if (!value || !Number.isFinite(Date.parse(value))) return "—";
  const date = new Date(value);
  try {
    return new Intl.DateTimeFormat("zh-CN", {timeZone: zone, ...options}).format(date);
  } catch {
    return new Intl.DateTimeFormat("zh-CN", {timeZone: "UTC", ...options}).format(date) + " UTC";
  }
}

function fullTime(value, zone) {
  return timeLabel(value, zone, {dateStyle: "short", timeStyle: "medium", hour12: false});
}

function renderControls(session) {
  const commands = session.commands;
  const alarmAllowed = commands.has("set_wake_alarm") || commands.has("cancel_wake_alarm");
  el("controls").hidden = commands.size === 0;
  el("mode-control").hidden = !commands.has("set_mode");
  el("alarm-controls").hidden = !alarmAllowed;
  el("alarm-set").hidden = !commands.has("set_wake_alarm");
  for (const button of commandButtons) button.hidden = !commands.has(button.dataset.command);
  const alarm = session.snapshot?.wake_alarm;
  el("cancel-alarm").hidden = !commands.has("cancel_wake_alarm") || alarm?.status !== "armed";
  el("alarm-status").textContent = alarm
    ? label("alarm", alarm.status) + " · " + fullTime(alarm.wake_at, session.snapshot.world_timezone)
    : "暂无唤醒计划。";
}

function renderSnapshot(session, snapshot) {
  const previousMode = session.snapshot?.mode;
  session.snapshot = snapshot;
  const zone = snapshot.world_timezone || "UTC";
  el("world-clock").textContent = timeLabel(snapshot.world_time, zone, {
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23"
  });
  el("world-date").textContent = timeLabel(snapshot.world_time, zone, {dateStyle: "full"}) + " · " + zone;
  el("sleep-phase").textContent = label("sleep", snapshot.sleep?.phase);
  el("runtime-state").textContent = label("runtime", snapshot.runtime_status);
  el("current-mode").textContent = label("mode", snapshot.mode);
  if (previousMode !== snapshot.mode && Object.hasOwn(labels.mode, snapshot.mode)) {
    el("mode-choice").value = snapshot.mode;
  }
  const reason = snapshot.sleep?.cause ? label("cause", snapshot.sleep.cause) : "";
  const since = snapshot.sleep?.since ? "自 " + fullTime(snapshot.sleep.since, zone) : "";
  el("sleep-reason").textContent = [reason, since].filter(Boolean).join(" · ");
  const activity = snapshot.activity;
  el("activity-name").textContent = activity ? label("activity", activity.kind) : "暂无活动";
  el("activity-description").textContent = activity
    ? [label("activityState", activity.status), activity.result_summary].filter(Boolean).join(" · ")
    : "";
  const progress = activity?.progress;
  const validProgress = progress && Number.isFinite(progress.current);
  el("activity-progress-line").hidden = !validProgress;
  if (validProgress) {
    const total = Number.isFinite(progress.total) && progress.total > 0 ? progress.total : null;
    el("activity-progress").hidden = total === null;
    if (total !== null) {
      el("activity-progress").max = total;
      el("activity-progress").value = Math.max(0, Math.min(total, progress.current));
    }
    const unit = {checkpoints: "个检查点", frames: "帧"}[progress.unit] || progress.unit || "";
    el("activity-progress-text").textContent = progress.current + (total !== null ? " / " + total : "") + " " + unit;
  }
  renderGame(activity?.game);
  const observed = fullTime(snapshot.observed_at, zone);
  el("snapshot-observed").textContent = "观测于 " + observed + " · 状态修订 " + snapshot.state_revision;
  el("snapshot-observed").removeAttribute("data-stale");
  renderControls(session);
}

function renderGame(game) {
  const screen = el("game-screen");
  screen.hidden = !game || !Number.isInteger(game.frame) || game.frame < 1;
  if (screen.hidden) return;
  const track = el("game-lanes");
  track.setAttribute("aria-label", "角色在第 " + (game.lane + 1) + " 道，障碍在第 " + (game.blocked_lane + 1) + " 道");
  track.replaceChildren(...[0, 1, 2].map(index => {
    const cell = document.createElement("span");
    cell.className = "game-lane";
    cell.dataset.player = String(index === game.lane);
    cell.dataset.obstacle = String(index === game.blocked_lane);
    cell.textContent = index === game.lane ? "角色" : index === game.blocked_lane ? "障碍" : "·";
    return cell;
  }));
  el("game-record").textContent = "实际方向输入 " + game.hand_inputs + " 次 · 碰撞 " + game.collisions + " 次";
}

function renderEvents(session) {
  const zone = session.snapshot?.world_timezone || "UTC";
  const list = el("event-list");
  const expanded = new Set(
    [...list.querySelectorAll("details[open]")].map(item => item.dataset.eventId)
  );
  const rows = [...session.events.values()].sort((a, b) =>
    (Date.parse(b.recorded_at) || 0) - (Date.parse(a.recorded_at) || 0) || b.order - a.order
  );
  for (const item of rows.slice(eventLimit)) session.events.delete(item.event_id);
  const content = document.createDocumentFragment();
  for (const item of rows.slice(0, eventLimit)) {
    const li = document.createElement("li");
    const header = document.createElement("div");
    header.className = "event-head";
    const type = document.createElement("span");
    type.className = "event-kind";
    type.textContent = label("event", item.type);
    const meta = document.createElement("span");
    meta.className = "event-meta";
    const source = label("source", item.source);
    meta.textContent = [source, item.data?.channel_id, fullTime(item.occurred_at, zone)]
      .filter(Boolean).join(" · ");
    header.append(type, meta);
    const details = document.createElement("details");
    details.dataset.eventId = item.event_id;
    details.open = expanded.has(item.event_id);
    const summary = document.createElement("summary");
    summary.textContent = "查看事件资料";
    const data = document.createElement("pre");
    data.textContent = JSON.stringify(item.data ?? {}, null, 2);
    details.append(summary, data);
    li.append(header, details);
    content.append(li);
  }
  list.replaceChildren(content);
  el("event-empty").hidden = rows.length > 0;
}

function collect(session, entries) {
  if (!valid(session)) return;
  let changed = false;
  for (const entry of entries) {
    if (!entry?.event_id || session.events.has(entry.event_id)) continue;
    session.events.set(entry.event_id, {...entry, order: ++session.order});
    changed = true;
  }
  if (changed) renderEvents(session);
}

function logout(status = "未连接", tone = "idle") {
  if (active) {
    active.abort.abort();
    active.token = "";
    active = null;
  }
  el("access-token").value = "";
  el("connect").disabled = false;
  el("connection-form").hidden = false;
  el("connected-session").hidden = true;
  el("connected-character").textContent = "";
  el("connection-title").textContent = "连接本地角色";
  el("snapshot").hidden = true;
  el("observation-area").hidden = true;
  el("snapshot-observed").textContent = "";
  el("operation-status").textContent = "";
  el("event-list").replaceChildren();
  el("event-empty").hidden = false;
  el("load-history").textContent = "读取历史";
  el("load-history").disabled = false;
  connectionStatus(status, tone);
}

function handleAccessError(session, error) {
  if (!valid(session)) return true;
  if ([401, 403, 404].includes(error.status)) {
    logout(error.status === 401 ? "令牌无效或已失效" : "此角色当前不可读取", "error");
    return true;
  }
  return false;
}

function sleep(session, millis) {
  return new Promise(resolve => {
    const stop = () => {
      clearTimeout(timer);
      session.abort.signal.removeEventListener("abort", stop);
      resolve();
    };
    const timer = setTimeout(stop, millis);
    if (!valid(session)) stop();
    else session.abort.signal.addEventListener("abort", stop, {once: true});
  });
}

function refresh(session) {
  if (!session.refreshing) {
    session.refreshing = json(session, session.prefix + "/state").then(snapshot => {
      if (valid(session)) renderSnapshot(session, snapshot);
      return snapshot;
    }).finally(() => { session.refreshing = null; });
  }
  return session.refreshing;
}

async function refreshCommands(session) {
  const capabilities = await json(session, "/v1/capabilities");
  if (!valid(session)) return;
  const enabled = capabilities.enabled_commands || [];
  session.commands = new Set(enabled.filter(key => Object.hasOwn(labels.command, key)));
  renderControls(session);
}

async function watchSnapshots(session) {
  while (valid(session)) {
    await sleep(session, 3500);
    if (!valid(session)) return;
    try {
      await refresh(session);
    } catch (error) {
      if (handleAccessError(session, error)) return;
      const note = el("snapshot-observed");
      if (!note.hasAttribute("data-stale")) {
        note.textContent += " · 快照暂未更新";
        note.setAttribute("data-stale", "");
      }
    }
  }
}

async function loadHistory(session) {
  if (!valid(session) || session.historyBusy || session.historyDone) return;
  const generation = session.historyGeneration;
  const params = new URLSearchParams({limit: "100"});
  if (session.historyCursor) params.set("after", session.historyCursor);
  session.historyBusy = true;
  el("load-history").disabled = true;
  el("event-caption").textContent = "正在读取可见历史。";
  try {
    const page = await json(session, session.prefix + "/events?" + params);
    if (!valid(session) || generation !== session.historyGeneration) return;
    collect(session, page.events);
    session.historyCursor = page.next_cursor;
    session.historyDone = !page.has_more;
    if (!session.historyDone) el("load-history").textContent = "读取下一批";
    el("event-caption").textContent = "显示最近 " + eventLimit + " 条已读取的可见事件。";
  } catch (error) {
    if (handleAccessError(session, error)) return;
    if (generation !== session.historyGeneration) return;
    if (error.status === 410) {
      clearHistory(session);
      el("event-caption").textContent = "历史位置已失效，可重新读取。";
    } else {
      el("event-caption").textContent = "暂时无法读取历史，可以重试。";
    }
  } finally {
    if (valid(session) && generation === session.historyGeneration) {
      session.historyBusy = false;
      el("load-history").disabled = session.historyDone;
    }
  }
}

function clearHistory(session) {
  ++session.historyGeneration;
  session.historyCursor = null;
  session.historyDone = false;
  session.historyBusy = false;
  session.events.clear();
  renderEvents(session);
  el("load-history").textContent = "读取历史";
  el("load-history").disabled = false;
}

function parseFrame(frame) {
  const result = {data: []};
  for (const line of frame.split(/\r?\n/)) {
    if (!line || line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    if (colon < 0) continue;
    const field = line.slice(0, colon);
    const value = line.slice(colon + 1).replace(/^ /, "");
    if (field === "event" || field === "id") result[field] = value;
    if (field === "data") result.data.push(value);
  }
  return result;
}

async function consumeStream(session, response, heartbeat) {
  const reader = response.body?.getReader();
  if (!reader) throw new Error("事件流不可用");
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (valid(session)) {
      const read = await reader.read();
      if (read.done) return;
      heartbeat();
      buffer += decoder.decode(read.value, {stream: true});
      let separator;
      while ((separator = /\r?\n\r?\n/.exec(buffer))) {
        const frame = parseFrame(buffer.slice(0, separator.index));
        buffer = buffer.slice(separator.index + separator[0].length);
        if (frame.event !== "character-event" || !frame.id || !frame.data.length) continue;
        collect(session, [JSON.parse(frame.data.join("\n"))]);
        session.streamCursor = frame.id;
        if (!session.refreshing) {
          refresh(session).catch(error => { handleAccessError(session, error); });
        }
      }
      if (buffer.length > 2_000_000) throw new Error("事件帧超出观测台容量");
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}

async function followEvents(session) {
  let retry = 800;
  while (valid(session)) {
    const stream = timedRequest(session, 35000);
    try {
      const headers = {Accept: "text/event-stream"};
      if (session.streamCursor) headers["Last-Event-ID"] = session.streamCursor;
      const response = await api(session, session.prefix + "/event-stream", {headers, signal: stream.signal});
      if (!response.ok) throw new ApiError(response.status);
      if (!valid(session)) return;
      const connectedAt = Date.now();
      connectionStatus("实时连接", "live");
      await consumeStream(session, response, stream.reset);
      if (Date.now() - connectedAt > 15000) retry = 800;
    } catch (error) {
      if (handleAccessError(session, error)) return;
      if (error.status === 410) {
        clearHistory(session);
        el("event-caption").textContent = "事件位置已过期，正在重取快照。";
        try {
          const [snapshot] = await Promise.all([refresh(session), refreshCommands(session)]);
          if (!valid(session)) return;
          session.streamCursor = snapshot.event_cursor;
        } catch (recoveryError) {
          if (handleAccessError(session, recoveryError)) return;
        }
      }
    } finally {
      stream.finish();
    }
    if (!valid(session)) return;
    connectionStatus("事件流重连中", "retry");
    await sleep(session, retry);
    retry = Math.min(retry * 2, 15000);
  }
}

async function connect(event) {
  event.preventDefault();
  const characterId = el("character-id").value.trim();
  const token = el("access-token").value.trim();
  if (!characterId || !token) return;
  logout("正在连接", "retry");
  const session = {
    token, abort: new AbortController(), prefix: "/v1/characters/" + encodeURIComponent(characterId),
    commands: new Set(), events: new Map(), uncertain: new Map(), order: 0,
    snapshot: null, historyGeneration: 0
  };
  active = session;
  el("connect").disabled = true;
  try {
    await refreshCommands(session);
    const snapshot = await refresh(session);
    if (!valid(session)) return;
    el("connection-title").textContent = "当前连接";
    el("connected-character").textContent = snapshot.character_id || characterId;
    el("connection-form").hidden = true;
    el("connected-session").hidden = false;
    el("snapshot").hidden = false;
    el("observation-area").hidden = false;
    session.streamCursor = snapshot.event_cursor;
    el("event-caption").textContent = "从本次连接的位置接收事件。";
    followEvents(session);
    watchSnapshots(session);
  } catch (error) {
    if (!handleAccessError(session, error) && valid(session)) logout("本地 API 暂不可用", "error");
  }
}

function operationNote(session, value) {
  if (valid(session)) el("operation-status").textContent = value;
}

async function watchOperation(session, operation) {
  while (valid(session) && session.operation === operation) {
    try {
      const result = await json(session, operation.path);
      if (!valid(session) || session.operation !== operation) return;
      const name = label("command", operation.type);
      if (result.status === "succeeded" || result.status === "failed") {
        const outcome = result.status === "succeeded" ? "已完成" : "失败 · " + (result.error?.code || "未知错误");
        operationNote(session, name + "：" + outcome);
        refresh(session).catch(error => { handleAccessError(session, error); });
        return;
      }
      operationNote(session, name + (result.status === "running" ? "：执行中" : "：已受理，等待执行"));
    } catch (error) {
      if (!valid(session) || session.operation !== operation) return;
      operationNote(session, label("command", operation.type) + "：暂无法核对 · " + error.message);
      if ([401, 403, 404].includes(error.status)) return;
    }
    await sleep(session, 1300);
  }
}

function commandKey() {
  return [...crypto.getRandomValues(new Uint8Array(16))]
    .map(byte => byte.toString(16).padStart(2, "0")).join("");
}

async function submitCommand(type, args = {}) {
  const session = active;
  if (!session || !valid(session) || !session.commands.has(type) || session.sending) return;
  session.sending = true;
  session.operation = null;
  const identity = JSON.stringify({type, args});
  let pending = session.uncertain.get(identity);
  if (!pending) {
    const request = {type, args};
    if (session.snapshot?.state_revision) request.if_revision = session.snapshot.state_revision;
    pending = {request, key: commandKey()};
  }
  operationNote(session, label("command", type) + "：提交中");
  try {
    const result = await json(session, session.prefix + "/commands", {
      method: "POST",
      headers: {"Content-Type": "application/json", "Idempotency-Key": pending.key},
      body: JSON.stringify(pending.request),
    });
    const prefix = session.prefix + "/operations/";
    if (typeof result.status_url !== "string" || !result.status_url.startsWith(prefix)) {
      throw new Error("无法验证操作回执地址");
    }
    session.uncertain.delete(identity);
    const operation = {type, path: result.status_url};
    session.operation = operation;
    operationNote(session, label("command", type) + "：已受理");
    watchOperation(session, operation);
  } catch (error) {
    const uncertain = !error.status || error.status >= 500 || error.status === 408;
    if (uncertain) session.uncertain.set(identity, pending);
    else session.uncertain.delete(identity);
    const suffix = uncertain ? "。相同操作会沿用原请求编号。" : "";
    operationNote(session, label("command", type) + "：提交未确认 · " + error.message + suffix);
    if (valid(session) && error.status === 409) {
      refresh(session).catch(refreshError => { handleAccessError(session, refreshError); });
    }
    if (valid(session) && error.status === 403) {
      refreshCommands(session).catch(refreshError => { handleAccessError(session, refreshError); });
    }
  } finally {
    session.sending = false;
  }
}

el("connection-form").addEventListener("submit", connect);
el("disconnect").addEventListener("click", () => logout());
el("load-history").addEventListener("click", () => { if (active) loadHistory(active); });
for (const button of commandButtons) {
  button.addEventListener("click", () => submitCommand(button.dataset.command));
}
el("set-mode").addEventListener("click", () => submitCommand("set_mode", {mode: el("mode-choice").value}));
el("set-alarm").addEventListener("click", () => {
  if (!active) return;
  const date = new Date(el("alarm-time").value + "Z");
  if (!Number.isFinite(date.getTime())) {
    operationNote(active, "请填入有效的 UTC 唤醒时间。");
    return;
  }
  submitCommand("set_wake_alarm", {wake_at: date.toISOString()});
});
el("cancel-alarm").addEventListener("click", () => {
  const alarm = active?.snapshot?.wake_alarm;
  if (alarm?.status === "armed") submitCommand("cancel_wake_alarm", {alarm_id: alarm.alarm_id});
});

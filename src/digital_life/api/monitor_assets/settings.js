"use strict";

const el = id => document.getElementById(id);
const uri = encodeURIComponent;
const page = document.querySelector("main").dataset;
const integrationsEnabled = page.integrations === "1";
const presentationEnabled = page.presentation === "1";
const updatesEnabled = page.updates === "1";
el("monitor-link").hidden = !integrationsEnabled;
el("show-models").hidden = !integrationsEnabled;
el("show-chats").hidden = !integrationsEnabled;
el("show-plugins").hidden = !presentationEnabled;
el("show-updates").hidden = !updatesEnabled;
const state = {
  session: null, models: null, provider: null, catalog: [], picked: new Set(),
  chatgpt: null,
  accounts: [], account: null, chat: null, allow: new Set(), before: null, archiveRequest: 0, memoryRequest: 0, socialRequest: 0,
};
const errors = {
  authentication_required: "令牌无效，请重新连接。",
  capability_required: "此操作需要角色所有者权限。",
  provider_key_required: "请填写 API Key。更换 API 地址时也需要重新填写。",
  invalid_provider_url: "请输入 HTTPS 地址。本机服务支持回环 HTTP。",
  provider_auth_failed: "供应商拒绝凭证，请核对 URL、Key 和账号权限。",
  provider_rejected: "供应商拒绝了该请求，请检查模型和接口协议。",
  provider_unavailable: "供应商暂时不可达，或返回了无效响应。",
  provider_rate_limited: "供应商限流，请稍后再试。",
  provider_changed: "供应商配置已变化，请刷新后重新测试。",
  channel_access_changed: "白名单已被其他操作修改，请刷新后再保存。",
  invalid_conversation: "会话号、类型或话题号格式不正确。",
  social_agenda_changed: "计划已变化或到期，请展开计划查看最新状态。",
  social_delivery_started: "这条发言已进入发送阶段或已有回执。",
  invalid_social_deferral: "延后时间超出了计划有效期。",
  plugin_connection_changed: "插件设置已被其他操作修改，列表已刷新。",
  plugin_not_installed: "请先重新安装插件。",
  console_plugin_disabled: "账号连接插件已关闭，可在插件页面重新开启。",
  console_settings_changed: "账号配置已更新，请刷新页面后再保存。",
  channel_account_mismatch: "此连接器已绑定其他账号，请先备份旧会话并更换连接器配置。",
  invalid_channel_credential: "请核对 Bot Token、机器人 QQ 号及访问令牌。QQ 访问令牌至少 12 位。",
  telegram_token_rejected: "Telegram 拒绝了 Bot Token，请检查凭证。",
  telegram_account_unverified: "无法验证 Telegram Bot 身份，请检查凭证。",
  telegram_webhook_already_registered: "该 Bot 已注册 Webhook。要启用轮询，请先在原有服务中解除 Webhook。",
  telegram_webhook_info_unavailable: "无法核对 Telegram Webhook，请检查服务器到 Telegram 的连接。",
  operation_unconfirmed: "未能确认平台响应，请检查连接后重试。",
  chatgpt_plan_ineligible: "当前账号或工作区没有可用的 ChatGPT 套餐推理权限。",
  chatgpt_plan_limit: "ChatGPT 套餐已达到用量限制，请在「管理用量」查看。",
  chatgpt_plan_permission: "当前授权没有开启套餐推理，请重新授权。",
  chatgpt_plan_sign_in_required: "ChatGPT 授权已失效，请重新登录。",
  chatgpt_plan_account_changed: "已授权账号发生变化，请刷新模型列表。",
  chatgpt_plan_model_unavailable: "当前账号没有这个模型，请刷新模型列表。",
  chatgpt_plan_model_required: "请先保存一个套餐模型。",
  chatgpt_plan_unavailable: "ChatGPT 套餐服务暂时不可用，请稍后重试。",
  chatgpt_plan_storage_unavailable: "无法读取本机 ChatGPT 授权记录。",
  chatgpt_plan_recovery_directory: "这个目录里找不到旧版资料，请选择旧版 EXE 所在文件夹或资料目录。",
  chatgpt_plan_recovery_missing: "这个目录里没有当前角色可恢复的授权。",
  chatgpt_plan_empty_reply: "模型已完成这次请求，未返回可显示的回复。",
};
const updateStates = {
  idle: "待检查", checking: "正在检查", up_to_date: "已是最新版本", available: "发现新版本",
  downloading: "正在下载、校验并安装依赖", ready: "已准备更新", error: "更新检查或下载失败",
};
const media = {image: "识图", video: "视频", audio: "音频"};
const probeLabels = {
  verified: "已通过", not_verified: "未验证", unsupported_transport: "接口未提供此输入",
};

function node(tag, value, className) {
  const item = document.createElement(tag);
  if (value != null) item.textContent = value;
  if (className) item.className = className;
  return item;
}
function option(value, label) {
  const item = node("option", label);
  item.value = value;
  return item;
}
function message(text = "", error = false) {
  el("notice").textContent = text;
  el("notice").dataset.error = String(error);
}
function button(label, onClick, className) {
  const item = node("button", label, className);
  item.type = "button";
  item.addEventListener("click", onClick);
  return item;
}
async function api(path, method = "GET", body) {
  const session = state.session;
  if (!session) throw new Error("请先连接角色。");
  const headers = session.token ? {Authorization: "Bearer " + session.token} : {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(session.root + path, {
    method, headers, signal: session.controller.signal,
    body: body === undefined ? undefined : JSON.stringify(body), cache: "no-store",
  });
  const result = await response.json();
  if (session !== state.session) throw new DOMException("closed", "AbortError");
  if (!response.ok) throw new Error(errors[result.code] || "操作失败（" + (result.code || response.status) + "）。");
  return result;
}
async function perform(action, control) {
  if (control) control.disabled = true;
  message();
  try {
    await action();
  } catch (error) {
    if (error.name !== "AbortError") message(error.message, true);
  } finally {
    if (control) control.disabled = false;
  }
}

async function chatgpt(path = "", method = "GET", body) {
  const session = state.session;
  if (!session || session.token) throw Error("请先登录控制台。");
  const response = await fetch("/console/api/chatgpt" + path, {
    method, cache: "no-store", signal: session.controller.signal,
    headers: body === undefined ? {} : {"Content-Type": "application/json"},
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  if (session !== state.session) throw new DOMException("closed", "AbortError");
  if (!response.ok) throw Error(errors[data.code] || "ChatGPT 操作失败，请稍后重试。");
  return data;
}

async function loadChatGPT() {
  const status = await chatgpt();
  state.chatgpt = status;
  el("chatgpt-login-controls").hidden = !status.available;
  el("chatgpt-recovery").hidden = !status.can_recover || status.connected || !!status.accounts?.length;
  el("chatgpt-model-controls").hidden = !status.connected;
  el("chatgpt-preview").hidden = !status.model || !status.connected;
  el("chatgpt-reply").hidden = true;
  if (!status.available) {
    el("chatgpt-state").textContent = "在本机 127.0.0.1 的控制台开启套餐授权。";
    return;
  }
  const choice = el("chatgpt-account");
  choice.replaceChildren(option("", "添加 ChatGPT 账号"),
    ...status.accounts.map(account => option(account.id, account.label)));
  choice.value = status.active || "";
  updateChatGPTAccount();
  el("chatgpt-state").textContent = status.connected
    ? "已授权 " + (choice.selectedOptions[0]?.textContent || "ChatGPT") + "。试聊和人设识别按套餐计量。"
    : "登录后可以授权使用 ChatGPT 套餐额度，无需填写 API Key。";
  const url = new URL(location.href);
  const result = url.searchParams.get("chatgpt");
  if (result) {
    url.searchParams.delete("chatgpt");
    history.replaceState(null, "", url);
    if (result === "welcome") el("chatgpt-welcome").showModal();
    if (result === "declined") message("已取消 ChatGPT 授权。");
    if (result === "permission") message(errors.chatgpt_plan_permission, true);
    if (result === "failed") message("ChatGPT 登录未完成，请重新授权。", true);
  }
  el("chatgpt-model").replaceChildren(option("", "选择模型"));
  if (status.connected) await loadChatGPTModels();
}

function updateChatGPTAccount() {
  const selected = el("chatgpt-account").value;
  el("chatgpt-disconnect").hidden = !state.chatgpt?.accounts?.some(
    account => account.id === selected && account.connected,
  );
}
el("chatgpt-account").addEventListener("change", updateChatGPTAccount);

async function loadChatGPTModels() {
  const {models} = await chatgpt("/models");
  const list = el("chatgpt-model");
  list.replaceChildren(option("", models.length ? "选择模型" : "此账号暂时没有可用模型"),
    ...models.map(model => option(model.id, model.label)));
  list.value = models.some(model => model.id === state.chatgpt.model) ? state.chatgpt.model : "";
  el("chatgpt-preview").hidden = !list.value;
}

el("chatgpt-login").addEventListener("click", event => void perform(async () => {
  const {authorization_url} = await chatgpt("/start", "POST", {
    client_id: el("chatgpt-account").value || null,
  });
  location.assign(authorization_url);
}, event.currentTarget));
el("chatgpt-disconnect").addEventListener("click", event => void perform(async () => {
  const result = await chatgpt("/disconnect", "POST", {client_id: el("chatgpt-account").value});
  await loadChatGPT();
  message(result.revocation_confirmed ? "已解除授权。" : "本机已停止使用额度。请在 ChatGPT 登录连接中确认撤销。");
}, event.currentTarget));
el("chatgpt-refresh").addEventListener("click", event => void perform(loadChatGPT, event.currentTarget));
el("chatgpt-recovery-form").addEventListener("submit", event => {
  event.preventDefault();
  void perform(async () => {
    const input = el("chatgpt-recovery-directory");
    await chatgpt("/recover", "POST", {directory: input.value.trim()});
    input.value = "";
    await loadChatGPT();
    message("已恢复本机旧版的 ChatGPT 授权。");
  }, event.submitter);
});
el("chatgpt-model-form").addEventListener("submit", event => {
  event.preventDefault();
  void perform(async () => {
    const result = await chatgpt("/model", "PUT", {
      client_id: state.chatgpt.active, model: el("chatgpt-model").value,
    });
    state.chatgpt.model = result.model;
    el("chatgpt-preview").hidden = false;
    el("chatgpt-reply").hidden = true;
    message("已保存套餐模型。");
  }, event.submitter);
});
el("chatgpt-preview").addEventListener("submit", event => {
  event.preventDefault();
  void perform(async () => {
    el("chatgpt-reply").hidden = true;
    const result = await chatgpt("/reply-preview", "POST", {
      client_id: state.chatgpt.active, text: el("chatgpt-prompt").value.trim(),
    });
    el("chatgpt-reply").querySelector("p").textContent = result.text;
    el("chatgpt-reply").hidden = false;
  }, event.submitter);
});

function showChatGPTProvider() {
  selectProvider(null);
  el("preset").value = "openai";
  el("base-url").value = state.models.presets.find(item => item.id === "openai")?.base_url || "";
  el("provider-heading").textContent = "OpenAI";
  el("provider-auth").value = "chatgpt";
  renderProviderAuth();
}

function renderProviderAuth() {
  const openai = el("preset").value === "openai" && !state.session?.token
    && page.consolePage === "settings";
  const plan = openai && el("provider-auth").value === "chatgpt";
  el("provider-auth-field").hidden = !openai;
  el("chatgpt-plan").hidden = !plan;
  document.querySelectorAll("[data-key-field]").forEach(field => { field.hidden = plan; });
  el("catalog-pane").hidden = plan || !state.catalog.length;
  if (plan) void perform(loadChatGPT);
}

function currentProvider() {
  return state.models?.providers.find(item => item.provider_id === state.provider);
}
function renderProviders() {
  const items = state.models.providers.map(provider => {
    const control = button(provider.name, () => selectProvider(provider.provider_id), "item");
    control.setAttribute("aria-pressed", String(provider.provider_id === state.provider));
    control.append(node("small", provider.base_url));
    return control;
  });
  if (!state.session?.token && page.consolePage === "settings") {
    items.push(button("OpenAI · ChatGPT 套餐", showChatGPTProvider, "item"));
  }
  el("provider-list").replaceChildren(...(items.length ? items : [node("p", "尚无供应商。", "dim")]));
}
function selectProvider(provider) {
  state.provider = provider;
  state.catalog = [];
  state.picked.clear();
  const selected = currentProvider();
  el("provider-heading").textContent = selected ? selected.name : "添加供应商";
  el("preset").value = selected?.preset || "custom";
  el("provider-auth").value = "key";
  el("provider-name").value = selected?.name || "";
  el("base-url").value = selected?.base_url || "";
  el("api-key").value = "";
  el("api-key").placeholder = selected ? "已保存密钥，留空沿用" : "填写供应商密钥";
  el("catalog-refresh").hidden = !selected;
  el("catalog-pane").hidden = true;
  el("model-filter").value = "";
  renderProviders();
  renderSaved();
  renderProviderAuth();
}
function renderBindings() {
  const roles = Object.entries(state.models.roles).map(([role, title]) => {
    const select = node("select");
    select.dataset.role = role;
    select.setAttribute("aria-label", title);
    select.append(option("", role === "main" ? "未配置" : "跟随主模型"));
    for (const provider of state.models.providers) {
      for (const model of provider.models) {
        select.append(option(JSON.stringify({provider_id: provider.provider_id, model_id: model.id}),
          model.label + " · " + provider.name));
      }
    }
    const binding = state.models.bindings[role];
    if (binding) select.value = JSON.stringify({provider_id: binding.provider_id, model_id: binding.model_id});
    const label = node("label", title);
    label.append(select);
    return label;
  });
  el("roles").replaceChildren(...roles);
}
async function loadModels() {
  state.models = await api("/model-settings");
  const previous = el("preset").value;
  el("preset").replaceChildren(...state.models.presets.map(item => option(item.id, item.label)));
  el("preset").value = previous || currentProvider()?.preset || "custom";
  renderBindings();
  renderProviders();
  renderSaved();
}
function shownCatalog() {
  const query = el("model-filter").value.trim().toLocaleLowerCase();
  return state.catalog.filter(model => [model.id, model.label].some(x => x.toLocaleLowerCase().includes(query)));
}
function renderCatalog() {
  const imported = new Set((currentProvider()?.models || []).map(item => item.id));
  const controls = shownCatalog().map(model => {
    const label = node("label", model.label);
    const box = node("input");
    box.type = "checkbox";
    box.checked = state.picked.has(model.id);
    box.disabled = imported.has(model.id);
    box.addEventListener("change", () => box.checked ? state.picked.add(model.id) : state.picked.delete(model.id));
    label.prepend(box);
    const row = node("div", undefined, "checkline");
    row.append(label, node("small", imported.has(model.id) ? "已添加" : model.id));
    return row;
  });
  el("model-catalog").replaceChildren(...(controls.length ? controls : [node("p", "没有匹配的模型。", "dim")]));
}
async function fetchCatalog() {
  const provider = state.provider;
  const result = await api("/model-settings/providers/" + uri(provider) + "/catalog");
  if (state.provider !== provider) return;
  state.catalog = result.models;
  state.picked.clear();
  el("catalog-pane").hidden = false;
  renderCatalog();
}
function renderSaved() {
  const provider = currentProvider();
  const rows = (provider?.models || []).map(model => {
    const row = node("article", undefined, "probe");
    const heading = node("div", undefined, "row between");
    heading.append(node("strong", model.label), node("small", model.id));
    const actions = node("div", undefined, "row");
    const trace = node("details");
    trace.hidden = true;
    const traceText = node("p", undefined, "dim");
    trace.append(node("summary", "查看本次测试返回的思考"), traceText);
    for (const [medium, label] of Object.entries(media)) {
      const status = node("span", probeLabels[model.probes[medium]] || "未测试", "pill");
      const probe = button("测" + label, () => perform(async () => {
        const path = "/model-settings/providers/" + uri(provider.provider_id) + "/probe?model_id=" +
          uri(model.id) + "&medium=" + uri(medium);
        const result = await api(path, "POST");
        model.probes[medium] = result.status;
        status.textContent = probeLabels[result.status] || result.status;
        traceText.textContent = result.reasoning || "";
        trace.hidden = !result.reasoning;
        trace.open = false;
        message(label + "测试完成。");
      }, probe));
      actions.append(probe, status);
    }
    row.append(heading, actions, trace);
    return row;
  });
  el("saved-models").replaceChildren(...(rows.length ? rows : [node("p", "尚无已添加的模型。", "dim")]));
}

function currentAccount() {
  return state.accounts.find(account => account.channel_id === state.account);
}
async function loadChats(keep = false) {
  const result = await api("/chat-settings");
  state.accounts = result.accounts;
  el("account").replaceChildren(...state.accounts.map(item =>
    option(item.channel_id, (managedAccounts?.accounts.find(account => account.platform === item.platform
      && account.account_id === item.account_id)?.display_name || item.label) + " · " + item.account_id)));
  const empty = el("empty-accounts");
  if (empty) empty.hidden = state.accounts.length > 0;
  selectAccount(keep && currentAccount() ? state.account : state.accounts[0]?.channel_id,
    keep ? state.chat : null);
}

let managedAccounts;
const accountCodes = {
  onebot_waiting_api_socket: "等待 OneBot 网关连接", onebot_waiting_event_socket: "等待 OneBot 事件连接",
  telegram_webhook_already_registered: "Webhook 已被其他服务使用",
  channel_credential_unavailable: "凭据不可用 · 请重新填入", core_account_conflict: "与原连接的账号不同",
};

async function accountsRequest(platform = "", body) {
  const path = "/console/api/accounts" + (platform ? "/" + uri(platform) : "");
  const response = await fetch(path, {
    method: body ? "PUT" : "GET", mode: "same-origin", cache: "no-store",
    headers: body ? {"Content-Type": "application/json"} : {},
    body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(11000),
  });
  if (response.status === 401) location.replace("/login");
  const result = await response.json();
  if (!response.ok) {
    const error = Error(errors[result.code] || "账号配置请求失败（" + (result.code || response.status) + "）。");
    error.code = result.code;
    throw error;
  }
  return result;
}

function accountStatus(platform) {
  const item = managedAccounts.accounts.find(account => account.platform === platform);
  const statuses = {pending: "等待连接", ready: "已连接", disabled: "已停用", waiting: "连接待核对", error: "凭据不可用"};
  el("account-state").textContent = accountCodes[item?.code] || statuses[item?.status] || "未配置";
  return item;
}

function drawAccountForm() {
  const platform = el("account-platform").value;
  const qq = platform === "onebot";
  const item = accountStatus(platform);
  el("account-display-name").value = item?.display_name || "";
  el("account-enabled").checked = item?.enabled ?? true;
  el("account-secret-label").textContent = qq ? "网关访问令牌" : "Bot Token";
  el("account-secret").value = "";
  el("account-secret").required = !item;
  el("account-secret").placeholder = item ? "留空保留现有凭据" : "";
  el("onebot-id-field").hidden = !qq;
  el("onebot-id").required = qq;
  el("onebot-id").value = qq ? item?.account_id || "" : "";
  el("onebot-endpoint-field").hidden = !qq;
  el("onebot-endpoint").textContent = managedAccounts.onebot_endpoint;
  el("account-hint").textContent = qq ? "请在已登录 QQ 的 OneBot 网关中配置反向连接。"
    : "连接后会把收到过消息的会话加入列表。也可以手工补充会话号。";
  el("account-config").dataset.revision = item?.revision || 0;
}

async function loadConsoleAccounts() {
  managedAccounts = await accountsRequest();
  el("account-enrollment").hidden = false;
  el("account-config").hidden = !managedAccounts.managed;
  if (!managedAccounts.managed) {
    el("account-hint").textContent = "当前服务使用独立连接器。连接器登记的账号和会话在下方显示。";
    return;
  }
  drawAccountForm();
}
function selectAccount(id, previousChat = null) {
  state.account = id;
  state.chat = previousChat;
  const account = currentAccount();
  state.allow = new Set((account?.conversations || []).filter(chat => chat.selected).map(chat => chat.conversation_id));
  el("account").value = id || "";
  el("access-panel").hidden = !account;
  if (account) {
    document.querySelector("#access-form input[value=" + account.access_mode + "]").checked = true;
    el("proactive").checked = account.allow_proactive;
    el("connection-evidence").checked = account.allow_diagnostics;
  }
  el("topic-id").closest("label").hidden = account?.platform !== "telegram";
  const kindOption = el("chat-kind").querySelector("option[value=channel]");
  kindOption.hidden = account?.platform === "onebot";
  el("chat-kind").querySelector("option[value=group]").hidden = account?.platform === "discord";
  el("chat-kind").value = account?.platform === "discord" ? "channel" : "group";
  drawChats();
  if (state.chat) void perform(() => loadArchive());
  else clearArchive();
}
function drawChats() {
  const account = currentAccount();
  const query = el("chat-filter").value.trim().toLocaleLowerCase();
  const items = (account?.conversations || []).filter(chat =>
    (chat.display + " " + chat.title).toLocaleLowerCase().includes(query));
  const mode = document.querySelector("#access-form input[name=access]:checked")?.value;
  const cards = items.map(chat => {
    const row = node("div", undefined, "stack chat-check");
    const pick = button(chat.title || chat.display, () => {
      state.chat = chat.conversation_id;
      drawChats();
      void perform(() => loadArchive());
    }, "item");
    pick.setAttribute("aria-pressed", String(chat.conversation_id === state.chat));
    if (chat.title) pick.append(node("small", chat.display));
    const box = node("input");
    box.type = "checkbox";
    box.checked = mode === "all" || (mode === "selected" && state.allow.has(chat.conversation_id));
    box.setAttribute("aria-label", "允许 " + chat.display);
    box.addEventListener("change", () => {
      if (mode === "all") state.allow = new Set(account.conversations.map(item => item.conversation_id));
      document.querySelector("#access-form input[value=selected]").checked = true;
      if (box.checked) state.allow.add(chat.conversation_id);
      else state.allow.delete(chat.conversation_id);
      drawChats();
    });
    const label = node("label", "白名单");
    label.prepend(box);
    row.append(pick, label);
    return row;
  });
  el("chat-list").replaceChildren(...(cards.length ? cards : [node("p",
    account ? "该账号尚无匹配的会话。" : "请先连接 OneBot、Telegram 或 Discord。", "dim")]));
}
function clearArchive() {
  ++state.archiveRequest;
  ++state.memoryRequest;
  ++state.socialRequest;
  el("memory-pane").hidden = true;
  el("memory-review").replaceChildren();
  el("social-pane").hidden = true;
  el("social-review").replaceChildren();
  state.before = null;
  el("archive-title").textContent = "聊天记录";
  el("messages").replaceChildren(node("p", "选择一个会话查看记录。", "dim"));
  el("more-messages").hidden = true;
}
async function loadArchive(earlier = false) {
  const conversation = currentAccount()?.conversations.find(chat => chat.conversation_id === state.chat);
  if (!conversation) return clearArchive();
  const serial = ++state.archiveRequest;
  const params = new URLSearchParams({
    channel_id: state.account, conversation_id: state.chat, view: el("archive-view").value,
  });
  if (earlier && state.before) params.set("before", state.before);
  if (!earlier) {
    el("messages").replaceChildren();
    el("more-messages").hidden = true;
  }
  el("archive-title").textContent = conversation.display;
  el("memory-pane").hidden = false;
  el("social-pane").hidden = false;
  if (!earlier && el("memory-pane").open) void perform(loadMemoryReview);
  if (!earlier && el("social-pane").open) void perform(loadSocialReview);
  const data = await api("/chat-settings/archive?" + params);
  if (serial !== state.archiveRequest) return;
  state.before = data.before;
  const records = document.createDocumentFragment();
  for (const item of [...data.messages].reverse()) {
    const card = node("article", undefined, "message");
    const bot = item.speaker === "bot";
    card.dataset.bot = String(bot);
    const date = new Date(item.at).toLocaleString();
    const top = node("div", undefined, "row between");
    top.append(node("strong", bot ? "Bot" : item.sender_id || "来信"), node("small", date));
    card.append(top, node("p", item.text || "媒体消息"));
    if (bot && item.has_reasoning) {
      const details = node("details");
      const reasoning = node("pre");
      const summary = node("summary", "展开供应商返回的思考");
      details.append(summary, reasoning);
      let loaded = false;
      details.addEventListener("toggle", () => {
        if (!details.open || loaded) return;
        void perform(async () => {
          const trace = await api("/chat-settings/archive/" + uri(item.delivery_id) + "/reasoning");
          reasoning.textContent = trace.content;
          summary.textContent = trace.kind === "summary" ? "供应商思考摘要" : "供应商返回的思考";
          loaded = true;
        });
      });
      card.append(details);
    }
    records.append(card);
  }
  if (earlier) el("messages").prepend(records);
  else el("messages").append(records);
  if (!data.messages.length && !earlier) el("messages").append(node("p", "暂无符合筛选的记录。", "dim"));
  el("more-messages").hidden = !data.before;
}

async function connect(character, token, section) {
  state.session = {token, root: "/v1/characters/" + uri(character), controller: new AbortController()};
  try {
    if (section === "models") {
      await loadModels();
      selectProvider(state.models.providers[0]?.provider_id || null);
    } else if (section === "chats") {
      await loadConsoleAccounts();
      await loadChats();
    } else if (section === "plugins") {
      await loadPlugins();
    } else if (section === "updates") {
      renderUpdate(await api("/application-updates"), true);
    }
  } catch (error) {
    disconnect();
    throw error;
  }
  el("token").value = "";
  el("connection-label").textContent = "已连接 " + character;
  el("connect").hidden = true;
  el("connected").hidden = false;
  el("workspace").hidden = false;
  showSection(section);
  if (section === "models" && !token && new URLSearchParams(location.search).has("chatgpt")) {
    showChatGPTProvider();
  }
}

el("connect").addEventListener("submit", event => {
  event.preventDefault();
  const section = integrationsEnabled ? "models" : presentationEnabled ? "plugins" : "updates";
  void perform(() => connect(el("character").value.trim(), el("token").value.trim(), section), event.submitter);
});
function disconnect() {
  state.session?.controller.abort();
  Object.assign(state, {session: null, models: null, provider: null, catalog: [], accounts: [], account: null, chat: null});
  el("api-key").value = "";
  el("token").value = "";
  el("connect").hidden = false;
  el("connected").hidden = true;
  el("workspace").hidden = true;
  el("chatgpt-plan").hidden = true;
  state.chatgpt = null;
  el("plugin-list").replaceChildren();
  clearArchive();
}
function showSection(section) {
  for (const id of ["models", "chats", "plugins", "updates"]) {
    el(id).hidden = section !== id;
    el("show-" + id).setAttribute("aria-pressed", String(section === id));
  }
}
el("disconnect").addEventListener("click", disconnect);
el("show-models").addEventListener("click", () => showSection("models"));
el("show-chats").addEventListener("click", () => {
  showSection("chats");
  void perform(() => loadChats(true));
});
el("show-plugins").addEventListener("click", () => {
  showSection("plugins");
  void perform(loadPlugins);
});
el("refresh-plugins").addEventListener("click", (event) => void perform(loadPlugins, event.currentTarget));

function renderUpdate(info, preferences = false) {
  if (preferences) {
    el("update-auto-check").checked = info.automatic_check;
    el("update-auto-install").checked = info.automatic_update;
  }
  const status = ["当前 v" + info.installed_version, updateStates[info.state] || "待检查"];
  if (info.prepared_version) {
    const paused = info.prepared_automatically && !info.automatic_update;
    status.push("v" + info.prepared_version + (paused ? " 暂停自动应用" : " 将在下次启动时使用"));
  } else if (info.available_version) {
    status.push("v" + info.available_version);
  }
  el("update-status").textContent = status.join(" · ");
  el("update-check-now").disabled = ["checking", "downloading"].includes(info.state);
  el("update-download").hidden = !info.available_version && !info.prepared_version;
  el("update-download").disabled = el("update-check-now").disabled;
}

async function requestUpdate(action) {
  renderUpdate(await api("/application-updates", "POST", {action}));
  message(action === "check" ? "正在请求检查。" : "已请求在后台准备更新。");
}

el("show-updates").addEventListener("click", () => {
  showSection("updates");
  void perform(async () => renderUpdate(await api("/application-updates"), true));
});
el("update-check-now").addEventListener("click", event =>
  void perform(() => requestUpdate("check"), event.currentTarget));
el("update-download").addEventListener("click", event =>
  void perform(() => requestUpdate("download"), event.currentTarget));
el("update-policy").addEventListener("submit", event => {
  event.preventDefault();
  void perform(async () => renderUpdate(await api("/application-updates", "PUT", {
    automatic_check: el("update-auto-check").checked,
    automatic_update: el("update-auto-install").checked,
  }), true), event.submitter);
});
if (updatesEnabled) setInterval(() => {
  if (!state.session || el("workspace").hidden || el("updates").hidden) return;
  void api("/application-updates").then(info => renderUpdate(info)).catch(() => {});
}, 2500);

function pluginControl(label, name, path, changes, revision) {
  const control = button(label, event => void perform(async () => {
    if (changes.installed === false && !window.confirm("卸载" + name + "？之后可以从当前包重新安装。")) return;
    try {
      await api(path, "PUT", {...changes, if_revision: revision});
    } finally {
      await loadPlugins();
    }
  }, event.currentTarget));
  control.setAttribute("aria-label", label + name);
  return control;
}

function pluginRow(name, status, controls) {
  const item = node("article", undefined, "row between memory-card");
  const actions = node("div", undefined, "row");
  actions.append(...controls);
  item.append(node("strong", name), node("span", status, "pill"), actions);
  return item;
}

async function loadPlugins() {
  const {desktop, plugins} = await api("/presentation-plugins");
  const master = pluginRow("桌面总开关", desktop.enabled ? "已启用" : "已关闭", [
    pluginControl(desktop.enabled ? "关闭" : "启用", "桌面总开关", "/desktop-plugin",
      {enabled: !desktop.enabled}, desktop.connection_revision),
  ]);
  const components = plugins.map(plugin => {
    const {name, plugin_id} = plugin.manifest;
    const path = "/presentation-plugins/" + uri(plugin_id);
    const control = (label, changes) => pluginControl(label, name, path, changes, plugin.connection_revision);
    if (!plugin.installed) {
      return pluginRow(name, "已卸载", [control("重新安装", {enabled: false, installed: true})]);
    }
    const status = plugin.enabled ? (desktop.enabled ? "已启用" : "随桌面暂停") : "已关闭";
    return pluginRow(name, status, [
      control(plugin.enabled ? "关闭" : "启用", {enabled: !plugin.enabled}),
      control("卸载", {enabled: false, installed: false}),
    ]);
  });
  el("plugin-list").replaceChildren(master, ...components);
}
el("new-provider").addEventListener("click", () => selectProvider(null));
el("preset").addEventListener("change", () => {
  const preset = state.models.presets.find(item => item.id === el("preset").value);
  el("base-url").value = preset?.base_url || "";
  el("provider-auth").value = "key";
  renderProviderAuth();
});
el("provider-auth").addEventListener("change", renderProviderAuth);
el("provider-form").addEventListener("submit", event => {
  event.preventDefault();
  if (!el("chatgpt-plan").hidden) return;
  void perform(async () => {
    const path = "/model-settings/providers" + (state.provider ? "/" + uri(state.provider) : "");
    const item = await api(path, state.provider ? "PUT" : "POST", {
      preset: el("preset").value, name: el("provider-name").value,
      base_url: el("base-url").value, key: el("api-key").value || null,
    });
    el("api-key").value = "";
    await loadModels();
    selectProvider(item.provider_id);
    await fetchCatalog();
    message("供应商已保存，模型列表已获取。");
  }, event.submitter);
});
el("catalog-refresh").addEventListener("click", () => void perform(fetchCatalog, el("catalog-refresh")));
el("model-filter").addEventListener("input", renderCatalog);
el("select-models").addEventListener("click", () => {
  const imported = new Set((currentProvider()?.models || []).map(item => item.id));
  for (const model of shownCatalog()) if (!imported.has(model.id)) state.picked.add(model.id);
  renderCatalog();
});
el("clear-models").addEventListener("click", () => { state.picked.clear(); renderCatalog(); });
el("import-models").addEventListener("click", () => void perform(async () => {
  if (!state.picked.size) return message("请勾选需要添加的模型。");
  const result = await api("/model-settings/providers/" + uri(state.provider) + "/models", "POST",
    {models: state.catalog.filter(model => state.picked.has(model.id))});
  state.picked.clear();
  await loadModels();
  renderCatalog();
  message("已添加 " + result.count + " 个模型。");
}, el("import-models")));
el("bindings").addEventListener("submit", event => {
  event.preventDefault();
  const bindings = Object.fromEntries([...el("roles").querySelectorAll("select")].map(select =>
    [select.dataset.role, select.value ? JSON.parse(select.value) : null]));
  void perform(async () => {
    await api("/model-settings/bindings", "PUT", {bindings});
    await loadModels();
    message("模型配置已保存。");
  }, event.submitter);
});
el("refresh-chats").addEventListener("click", () => void perform(() => loadChats(true), el("refresh-chats")));
el("account").addEventListener("change", () => selectAccount(el("account").value));
el("chat-filter").addEventListener("input", drawChats);
el("access-form").addEventListener("change", event => {
  if (event.target.name === "access") drawChats();
});
el("access-form").addEventListener("submit", event => {
  event.preventDefault();
  const account = currentAccount();
  const mode = new FormData(el("access-form")).get("access");
  void perform(async () => {
    await api("/chat-settings/accounts/" + uri(account.channel_id) + "/access", "PUT", {
      mode, selected: mode === "all" ? [] : [...state.allow],
      allow_proactive: el("proactive").checked, allow_diagnostics: el("connection-evidence").checked,
      if_revision: account.revision,
    });
    await loadChats(true);
    message("会话白名单已保存。");
  }, event.submitter);
});
el("manual-chat").addEventListener("submit", event => {
  event.preventDefault();
  const account = currentAccount();
  void perform(async () => {
    await api("/chat-settings/accounts/" + uri(account.channel_id) + "/conversations", "POST", {
      kind: el("chat-kind").value, platform_chat_id: el("chat-id").value.trim(),
      topic_id: account.platform === "telegram" ? el("topic-id").value.trim() || null : null,
      title: el("chat-title").value,
    });
    el("manual-chat").reset();
    await loadChats(true);
    message("会话已加入目录，可以勾选后保存白名单。");
  }, event.submitter);
});
el("archive-view").addEventListener("change", () => void perform(() => loadArchive()));
el("more-messages").addEventListener("click", () => void perform(() => loadArchive(true), el("more-messages")));

const memoryStatus = {
  active: "有效", paused: "暂缓", cancelled: "已取消", deleted: "已撤回",
  superseded: "已替换", expired: "已到期",
};
const memoryCategory = {project: "项目安排", preference: "明确偏好", behavior: "从行动观察"};
const localDate = value => new Date(value).toLocaleString();

async function loadMemoryReview() {
  if (!state.account || !state.chat) return;
  const serial = ++state.memoryRequest;
  const params = new URLSearchParams({channel_id: state.account, conversation_id: state.chat});
  const current = await api("/memory?" + params);
  if (serial !== state.memoryRequest) return;
  const cards = current.records.map(record => {
    const card = node("article", undefined, "memory-card");
    const header = node("div", undefined, "row between");
    header.append(node("strong", memoryCategory[record.category]), node("span", memoryStatus[record.status], "pill"));
    card.append(header, node("p", record.summary || "内容已撤回"),
      node("small", "主体 " + record.person_id + " · 修订 " + record.revision));
    if (record.next_step && ["active", "paused"].includes(record.status)) {
      card.append(node("p", "下一步　" + record.next_step));
    }
    if (record.status === "paused" && record.resume_at) {
      card.append(node("small", "暂缓到 " + localDate(record.resume_at)));
    }
    const evidence = node("details");
    evidence.append(node("summary", "来源 " + record.sources.length + " 条"));
    for (const source of record.sources) {
      const line = node("div", undefined, "row between");
      const label = source.deleted ? "来源已撤回" : source.raw_available ? "原文仍在存档"
        : source.type === "message.received" ? "原文留存已到期" : "授权行为回执";
      line.append(node("small", label + " · " + localDate(source.occurred_at) + " · " + source.event_id));
      if (!source.deleted) {
        line.append(button("撤回来源", () => {
          if (window.confirm("撤回后，依赖这个来源的记忆及待发送回复会失效。继续撤回？")) {
            void perform(async () => {
              await api("/memory/sources/" + uri(source.event_id), "DELETE");
              await loadMemoryReview();
            });
          }
        }));
      }
      evidence.append(line);
    }
    card.append(evidence);
    if (["active", "paused", "cancelled"].includes(record.status)) {
      card.append(button("排除记忆", () => {
        if (window.confirm("排除这条记忆并停止引用这个修订？")) {
          void perform(async () => {
            await api("/memory/records/" + uri(record.record_id) + "?if_revision=" + record.revision, "DELETE");
            await loadMemoryReview();
          });
        }
      }));
    }
    return card;
  });
  for (const pending of current.candidates) {
    const card = node("article", undefined, "memory-card");
    card.append(node("strong", "待确认候选"), node("p", pending.note),
      node("small", "来源 " + pending.event_id + " · " + localDate(pending.occurred_at)));
    cards.push(card);
  }
  el("memory-review").replaceChildren(...(cards.length ? cards : [node("p", "这个会话暂无长期记忆。", "dim")]));
}

el("memory-pane").addEventListener("toggle", () => {
  if (el("memory-pane").open && !el("memory-pane").hidden) void perform(loadMemoryReview);
});

const agendaKind = {agreement: "已约定的续聊", activity: "分享已完成的活动", relationship: "向熟悉的会话问候"};
const agendaStatus = {waiting: "等待时机", deferred: "已暂缓", queued: "已排队", cancelled: "已取消", expired: "已过期"};
const agendaReason = {
  awaiting_time: "等待约定或适合开口的时间", selected: "已选用这条依据", quiet_hours: "在安静时段",
  sleeping: "角色正在休息", incoming_first: "先处理收到的消息", busy: "角色正在忙",
  low_social_energy: "现在精力不足或压力较高", occupied: "角色当前想继续自己的活动",
  cooldown: "会话或角色仍在冷却期", channel_disabled: "渠道暂时离线", permission_changed: "会话授权已变更",
  evidence_changed: "原有依据已变更", topic_expired: "话题已超过有效期", owner_deferred: "所有者延后了计划",
  owner_cancelled: "所有者取消了计划", restored: "恢复备份时取消了待发计划",
};
const agendaDelivery = {
  queued: "等待递送", leased: "已领取", in_flight: "发送中", submitted: "平台已受理",
  delivered: "平台确认送达", failed: "发送失败", unknown: "发送结果待核实", revoked: "已撤回待发送", expired: "发送已过期",
};

async function loadSocialReview() {
  if (!state.account || !state.chat) return;
  const serial = ++state.socialRequest;
  const scope = new URLSearchParams({channel_id: state.account, conversation_id: state.chat});
  const list = el("social-review");
  list.replaceChildren(node("p", "正在加载计划…", "dim"));
  const result = await api("/social-agenda?" + scope);
  if (serial !== state.socialRequest) return;
  const cards = result.items.map(item => {
    const card = node("article", undefined, "social-card");
    const header = node("div", undefined, "row between");
    header.append(node("strong", agendaKind[item.kind]),
      node("span", agendaDelivery[item.delivery_status] || agendaStatus[item.status], "pill"));
    const actedAt = item.delivery_id || ["cancelled", "expired"].includes(item.status);
    card.append(header, node("p", agendaReason[item.reason] || item.reason),
      node("small", (actedAt ? "更新于 " : "最早可发 ") + localDate(actedAt ? item.changed_at : item.ready_at)));
    const source = item.memory_record_id || item.evidence_event_id || item.contact_event_id;
    const label = item.memory_record_id ? "记忆记录" : item.evidence_event_id ? "完成事件" : "往来事件";
    card.append(node("small", label + " · " + source));
    const observed = Date.parse(result.observed_at);
    const adjustable = observed < Date.parse(item.expires_at) && (["waiting", "deferred"].includes(item.status)
      || ["queued", "leased"].includes(item.delivery_status));
    if (adjustable) {
      const actions = node("div", undefined, "row");
      const update = (action, control, until) => perform(async () => {
        try {
          await api("/social-agenda/" + uri(item.agenda_id) + "/control", "POST", {
            action, if_revision: item.revision, ...(until && {until}),
          });
        } finally {
          if (serial === state.socialRequest) await loadSocialReview();
        }
      }, control);
      // 使用服务器观察时钟，让历史回放和实时计划的延后操作遵循同一时间尺度。
      const later = Math.max(observed, Date.parse(item.ready_at)) + 3600_000;
      if (later < Date.parse(item.expires_at)) {
        actions.append(button("延后 1 小时", event => void update("defer", event.currentTarget, new Date(later).toISOString())));
      }
      actions.append(button("取消计划", event => void update("cancel", event.currentTarget)));
      card.append(actions);
    }
    return card;
  });
  list.replaceChildren(...(cards.length ? cards : [node("p", "这个会话暂无自主发言计划。", "dim")]));
}

el("social-pane").addEventListener("toggle", () => {
  if (el("social-pane").open && !el("social-pane").hidden) void perform(loadSocialReview);
});

if (page.consolePage) document.addEventListener("DOMContentLoaded", async () => {
  const session = await window.consoleSession;
  if (!session) return;
  const section = {settings: page.settingsTab || "models", accounts: "chats", updates: "updates"}[page.consolePage];
  void perform(() => connect(session.character_id, null, section));
}, {once: true});

if (page.consolePage === "accounts") {
  el("account-platform").addEventListener("change", drawAccountForm);
  el("account-config").addEventListener("submit", event => {
    event.preventDefault();
    void perform(async () => {
      const platform = el("account-platform").value;
      await accountsRequest(platform, {
        account_id: el("onebot-id").value.trim(), display_name: el("account-display-name").value.trim(),
        credential: el("account-secret").value.trim(), enabled: el("account-enabled").checked,
        if_revision: Number(el("account-config").dataset.revision),
      });
      el("account-secret").value = "";
      await loadConsoleAccounts();
      await loadChats(true);
      message("已保存连接。会话目录由连接器同步。");
    }, event.submitter);
  });
  setInterval(async () => {
    if (document.hidden || !managedAccounts?.managed || !state.session) return;
    try {
      const latest = await accountsRequest();
      // 状态刷新只改状态胶囊，保留输入中的内容和原保存版本。
      managedAccounts = latest;
      accountStatus(el("account-platform").value);
    } catch (error) {
      if (error.code === "console_plugin_disabled") {
        el("workspace").hidden = true;
        message(error.message, true);
      }
    }
  }, 5000);
}

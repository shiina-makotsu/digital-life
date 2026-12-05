"use strict";
(() => {
  const data = JSON.parse(document.getElementById("guide-data").textContent);
  const byId = new Map(data.topics.map(topic => [topic.id, topic]));
  const groups = new Map(data.groups.map(group => [group[0], group]));
  const page = document.getElementById("content");
  const navigation = document.getElementById("navigation");
  const query = document.getElementById("query");
  const results = document.getElementById("results");
  const lightbox = document.getElementById("lightbox");
  const theme = document.getElementById("theme");
  const titles = [["overview", "总览"], ...data.groups, ["directory", "全部说明"]];
  const currentRelease = `release-v${data.version.replaceAll(".", "-")}`;
  const symbols = {"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"};
  const escape = value => String(value ?? "").replace(/[&<>"']/g, item => symbols[item]);
  const original = path => `${data.repo}/blob/main/${path.split("/").map(encodeURIComponent).join("/")}`;
  const label = id => byId.get(id)?.title || titles.find(item => item[0] === id)?.[1] || id;
  const tab = (key, title = label(key), style = "") => `<a class="pill ${style}" href="#${escape(key)}">${escape(title)}</a>`;
  const external = (url, title, css = "") => `<a class="${css}" href="${escape(url)}" target="_blank" rel="noopener noreferrer">${escape(title)}</a>`;
  let observer = null;
  let active = null;

  function text(value, topic) {
    return escape(value).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\{ref:([a-z0-9-]+)\}/g, (_, key) => {
      const citation = data.refs[key];
      return `<a class="citation" href="${escape(citation[1])}" title="${escape(citation[0])}" target="_blank" rel="noopener noreferrer">[${topic.references.indexOf(key) + 1}]</a>`;
    });
  }

  function references(identifiers, all = false) {
    if (!identifiers.length) return "";
    return `<section class="surface refs${all ? " all" : ""}"><h2>${all ? "参考资料 · 全部来源" : "参考资料"}</h2><ol>${identifiers.map(key => {
      const [name, url] = data.refs[key];
      return `<li>${external(url, name)}</li>`;
    }).join("")}</ol></section>`;
  }

  function figure(key) {
    const image = data.images[key];
    return `<figure class="media">
      <button class="media-button" type="button" data-picture="${key}" aria-label="放大${escape(image.title)}">
        <img src="${image.src}" width="${image.width}" height="${image.height}" loading="lazy" alt="${escape(image.title)}">
      </button>
      <figcaption><span><strong>${escape(image.title)}</strong><small>${escape(image.credit)}</small></span>${external(image.link, "原图 ↗")}</figcaption>
    </figure>`;
  }

  function showPicture(key) {
    const image = data.images[key];
    const enlarged = document.getElementById("enlarged");
    enlarged.src = image.src;
    enlarged.alt = image.title;
    document.getElementById("image-title").textContent = image.title;
    document.getElementById("image-caption").textContent = image.credit;
    lightbox.showModal();
  }

  function card(topic) {
    const meta = topic.version ? `v${topic.version}` : topic.label;
    const stages = topic.steps.slice(0, 2).map(step => `<span>${escape(step[0])}</span>`).join('<b aria-hidden="true">→</b>');
    return `<a class="surface topic-card" href="#${topic.id}">
      ${meta ? `<span class="pills"><span class="pill micro ${topic.id === currentRelease ? "aqua" : "violet"}">${escape(meta)}</span></span>` : ""}
      <h3>${escape(topic.title)}</h3><p>${escape(topic.summary)}</p><div class="card-flow">${stages}</div>
    </a>`;
  }

  function overview() {
    const nodes = data.graph.nodes.map(([key, title, x, y]) => `<a class="node" href="#${key}" data-map-node="${key}" style="--x:${x}%;--y:${y}%"><span class="node-mark" aria-hidden="true">↗</span>${escape(title)}</a>`).join("");
    const relationships = data.graph.edges.map(([from, to, note]) => `<li><a href="#${from}">${escape(label(from))}</a> → <a href="#${to}">${escape(label(to))}</a>${note ? ` · ${escape(note)}` : ""}</li>`).join("");
    return `<div class="layout">
      <section class="surface panel"><div class="panel-head"><div><h2>从启动到生活</h2><p>沿连线找到下一步，点胶囊打开说明。</p></div></div>
        <div class="board map" id="guide-map"><canvas aria-hidden="true"></canvas>${nodes}</div>
        <div class="legend" aria-label="连线说明"><span>使用入口</span><span>状态与资料</span></div>
        <details class="edge-list"><summary>查看连线清单</summary><ul>${relationships}</ul></details>
      </section>
      <aside class="aside" aria-label="常用任务">
        <section class="surface panel"><h2>我要做什么</h2>
          <div class="quick"><a href="#install">下载后怎么启动</a><a href="#storage">更换资料保存位置</a><a href="#channels">接入 Telegram 或 QQ</a><a href="#scenes">导入自己的场景</a><a href="#operations">排查与恢复</a></div>
        </section>
        <section class="surface panel"><h2>v${escape(data.version)} · 版本说明</h2><p>${escape(byId.get(currentRelease)?.summary)}</p><div class="quick"><a href="#${currentRelease}">查看版本说明</a></div></section>
      </aside>
    </div>
    <div class="divider"><h2>对应的实际画面</h2></div>
    <section class="cards two examples" aria-label="控制台截图">${figure("console")}${figure("storage")}</section>
    ${references(data.referenceOrder, true)}`;
  }

  function groupContent(key) {
    const group = groups.get(key);
    const cards = data.topics.filter(topic => topic.group === key).map(card);
    return `<header class="surface page-head"><div class="crumb"><a href="#overview">总览</a><span>›</span>${escape(group[1])}</div><h2>${escape(group[1])}</h2><p>${escape(group[2])}</p></header>
    ${key === "versions" ? `<ol class="timeline">${cards.map(item => `<li>${item}</li>`).join("")}</ol>` : `<section class="cards" aria-label="${escape(group[1])}专题">${cards.join("")}</section>`}`;
  }

  function directory() {
    return `<header class="surface page-head"><h2>全部说明</h2><p>收录仓库中的 ${data.documentCount} 份 Markdown 说明。每个胶囊可打开流程图、相关说明和原文。</p></header>
    <div class="sections">${data.groups.map(([key, title]) => {
      const topics = data.topics.filter(topic => topic.group === key);
      return `<section><div class="group-head"><h2>${escape(title)}</h2><a href="#${key}">打开分类 ↗</a></div><div class="cards">${topics.map(card).join("")}</div></section>`;
    }).join("")}</div>`;
  }

  function explainStep(topic, index) {
    const [title, detail, related] = topic.steps[index];
    return `<strong>${escape(title)}</strong><p>${text(detail, topic)}</p>${related ? `<a href="#${related}">${escape(label(related))} ↗</a>` : ""}`;
  }

  function command(heading, snippet) {
    return `<details class="cmd"><summary>${escape(heading)}</summary><pre><code>${escape(snippet)}</code></pre></details>`;
  }

  function flow(topic) {
    return `<div class="board"><ol class="flow" style="--steps:${topic.steps.length}" aria-label="按顺序查看步骤">${topic.steps.map(([name], index) => `<li><button type="button" data-step="${index}" aria-controls="step-detail" aria-pressed="${index === 0}">${escape(name)}</button></li>`).join("")}</ol></div>
      <div class="step-note" id="step-detail" aria-live="polite">${explainStep(topic, 0)}</div>`;
  }

  function choiceButtons(kind, options, value) {
    return `<div class="choices" role="group" aria-label="${escape(options.label)}">${options.values.map(([title], index) => `<button class="pill" type="button" data-choice="${kind}" data-index="${index}" aria-pressed="${value === index}" aria-controls="widget-result">${escape(title)}</button>`).join("")}</div>`;
  }

  const platforms = {
    label: "选择平台",
    values: [
      ["Windows 64 位", "windows-x86_64-portable.exe", "双击 EXE，按提示确认，等待桌宠和控制台打开。"],
      ["Linux 64 位", "linux-x86_64.zip", "准备 Python 3.12 与 PostgreSQL 16，再解压并运行安装命令。"],
      ["macOS Apple 芯片", "macos-arm64.zip", "在「关于本机」看到 Apple 芯片时选择。用系统归档工具解压，保留文件权限。"],
      ["macOS Intel", "macos-x86_64.zip", "在「关于本机」看到 Intel 处理器时选择。用系统归档工具解压，保留文件权限。"],
      ["Windows ZIP", "windows-x86_64.zip", "连接现有 PostgreSQL 或单独部署服务时使用，另备 Python 3.12 与 PostgreSQL 16。"],
    ],
  };
  const environments = {
    label: "切换活动环境",
    values: [
      ["场景", "可去具备所需物品的房间、走廊或导入地点。", "咖啡机 → 磨豆 → 冲煮 → 喝咖啡"],
      ["桌宠", "电脑是唯一活动地点。可用电脑与内置游戏，睡眠和身体状态继续更新。", "电脑 → 使用电脑或玩内置游戏"],
      ["两项都关", "角色以基础画面展示，核心仍按作息和身体状态运行。", "独立核心 → 作息与活动状态"],
    ],
  };
  const bedroom = {
    label: "选择卧室活动和机位",
    values: [
      ["日间全景", "白天靠太阳照亮房间。空闲时显示整个卧室。", "bedroom-day"],
      ["电脑前", "到电脑桌前坐下，屏幕点亮，主画面聚焦电脑桌。", "bedroom-work"],
      ["黄昏用餐", "暖光照入房间。她坐在桌边用餐，手上的食物图位默认留空。", "bedroom-dusk"],
      ["躺床看手机", "主画面看床区，床头小夜灯与月光同时亮起。", "bedroom-phone"],
      ["关灯睡觉", "床区近景保留月光。点右下角全景小窗可看整间卧室。", "bedroom-night"],
    ],
  };
  const whitelist = {
    label: "选择白名单方式",
    values: [
      ["全部关闭", "新账号的默认状态。已发现会话可显示在目录，正文不会进入存档和认知流程。"],
      ["手动白名单", "仅开放勾选的会话。空名单保持关闭，可以先按会话号手工补充目录。"],
      ["全部会话", "已发现以及以后发现的会话开放。主动发言仍由独立开关控制。"],
    ],
  };
  const modes = {
    label: "选择回放模式",
    values: data.replayModes.map(mode => [mode.label, mode.input_tokens, mode.output_tokens, mode.background_calls]),
  };
  const evidence = {
    label: "选择连接证据示例",
    values: [
      ["首次失败", "09:00 检查失败。记录故障段起点。"],
      ["再次检查失败", "09:06 检查仍未通过，故障仍从 09:00 开始。本段未见恢复尝试。"],
      ["重连后仍失败", "09:10 收到重连握手。09:11 校验仍失败，保留同一故障段。"],
      ["恢复后新故障", "09:20 确认可用，结束旧故障。09:32 检查失败，开始新的故障段。"],
    ],
  };

  function choiceContent(kind, index) {
    if (kind === "platforms") {
      const [title, file, detail] = platforms.values[index];
      const base = `${data.repo}/releases/download/v${data.publishedVersion}/digital-life-${data.publishedVersion}-${file}`;
      const script = index === 4 ? ".\\run.cmd" : "sh ./run.sh";
      if (data.version !== data.publishedVersion) {
        return `<strong>${escape(title)}</strong><p>${escape(detail)}</p><div class="spec">${external(`${data.repo}/releases/latest`, "获取最新发布", "action primary")}</div>
          ${index === 0 ? "" : command("展开 ZIP 启动命令", `${script} install\n${script} init\n# 编辑 .env 中的 DL_DATABASE_URL\n${script}`)}`;
      }
      return `<strong>${escape(title)} · v${escape(data.publishedVersion)}</strong><p>${escape(detail)}</p><div class="spec">${external(base, "下载对应版本", "action primary")}${external(`${base}.sha256`, "SHA-256", "pill")}</div>
        ${index === 0 ? "" : command("展开 ZIP 启动命令", `${script} install\n${script} init\n# 编辑 .env 中的 DL_DATABASE_URL\n${script}`)}`;
    }
    if (kind === "environment") {
      const [title, detail, outcome] = environments.values[index];
      return `<strong>${escape(title)}</strong><p>${escape(detail)}</p><span class="pill micro aqua">${escape(outcome)}</span>`;
    }
    if (kind === "bedroom") {
      const [title, detail, picture] = bedroom.values[index];
      return `<strong>${escape(title)}</strong><p>${escape(detail)}</p>${figure(picture)}`;
    }
    if (kind === "whitelist" || kind === "evidence") {
      const [title, detail] = (kind === "whitelist" ? whitelist : evidence).values[index];
      return `<strong>${escape(title)}</strong><p>${escape(detail)}</p>`;
    }
    const [title, entry, output, background] = modes.values[index];
    return `<strong>${escape(title)} · 这组模拟输入</strong><div class="spec"><span class="pill micro">输入 ${entry} token</span><span class="pill micro">输出 ${output} token</span><span class="pill micro aqua">后台调用 ${background} 次</span></div>`;
  }

  function updateStatus(check, install) {
    if (check && install) return "自动检查、下载和校验。已准备好的版本在下次正常启动时应用。";
    if (check) return "自动检查并显示可用版本。可以手动点「准备更新」。";
    if (install) return "不定时检查。已经自动准备的版本仍可在下次启动时应用。";
    return "可以手动检查和准备。以前自动准备的更新暂停应用。";
  }

  function widget(kind) {
    if (!kind) return "";
    if (kind === "updates") {
      return `<section class="surface panel widget"><h3>两个开关怎么配</h3><div class="choices" role="group" aria-label="试选更新开关">
        <label class="check"><input type="checkbox" id="auto-check" checked>自动检查</label>
        <label class="check"><input type="checkbox" id="auto-install" checked>自动更新</label>
        </div><div id="widget-result" class="widget-result" aria-live="polite">${updateStatus(true, true)}</div></section>`;
    }
    const widgets = {platforms, environment: environments, bedroom, whitelist, replay: modes, evidence};
    const headings = {platforms: "选平台，找安装包", environment: "切换环境看活动变化", bedroom: "切换活动，看实际机位", whitelist: "试选一个会话范围", replay: "同一回放的输入 token", evidence: "合成故障时间线"};
    const peak = Math.max(...modes.values.map(([, count]) => count));
    const chart = kind === "replay" ? `<div class="bars numbers" role="img" aria-label="${modes.values.map(([label, count]) => `${label} ${count} token`).join("，")}">${modes.values.map(([name, entry]) => `<div class="bar-row"><span>${name}</span><div class="track"><span style="--width:${entry / peak * 100}%"></span></div><b>${entry}</b></div>`).join("")}</div>` : "";
    return `<section class="surface panel widget"><h3>${headings[kind]}</h3>${chart}${choiceButtons(kind, widgets[kind], 0)}<div id="widget-result" class="widget-result" aria-live="polite">${choiceContent(kind, 0)}</div></section>`;
  }

  function topicContent(topic) {
    const facts = topic.facts?.length ? `<dl class="facts">${topic.facts.map(([name, value]) => `<div><dt>${escape(name)}</dt><dd>${escape(value)}</dd></div>`).join("")}</dl>` : "";
    const example = topic.example ? `<section class="surface panel note-block"><h3>对话与结果示例</h3><ul class="example">${topic.example.map(([name, value]) => `<li><b>${escape(name)}</b><span>${escape(value)}</span></li>`).join("")}</ul></section>` : "";
    const group = groups.get(topic.group);
    const notes = topic.notes?.length || topic.command ? `<section class="surface panel note-block"><h3>${topic.command ? "操作要点" : "使用时留意"}</h3>${topic.notes?.length ? `<ul class="notes">${topic.notes.map(note => `<li>${text(note, topic)}</li>`).join("")}</ul>` : ""}${topic.command ? command(...topic.command) : ""}</section>` : "";
    const version = topic.version ? `<div class="pills"><span class="pill micro violet">v${topic.version}</span></div>` : "";
    const release = topic.version && data.releaseTags.includes(`v${topic.version}`) ? external(`${data.repo}/releases/tag/v${topic.version}`, "对应发布页 ↗", "pill blue") : "";
    return `<header class="surface page-head"><div class="crumb"><a href="#overview">总览</a><span>›</span><a href="#${topic.group}">${escape(group[1])}</a>${topic.label ? `<span>›</span>${escape(topic.label)}` : ""}</div>
      ${version}<h2>${escape(topic.title)}</h2><p>${escape(topic.summary)}</p></header>
    <div class="layout"><div class="stack">
      ${topic.widget === "platforms" ? widget(topic.widget) : ""}
      <section class="surface panel"><div class="panel-head"><h3>${topic.version ? "这版增加了什么" : "流程图"}</h3></div>${flow(topic)}${facts}</section>
      ${topic.widget === "platforms" ? "" : widget(topic.widget)}${example}
      ${topic.picture ? `<section class="surface panel topic-media" aria-label="对应截图">${figure(topic.picture)}</section>` : ""}${notes}
      </div>
      <aside class="aside" aria-label="相关说明">
        <section class="surface panel"><h2>接着看</h2><div class="quick">${topic.related.map(key => `<a href="#${key}">${escape(label(key))}</a>`).join("")}</div></section>
        <section class="surface panel"><h2>仓库原文</h2><p><code>${escape(topic.source)}</code></p><div class="pills" style="margin-top:9px">${external(original(topic.source), "打开 Markdown ↗", "pill blue")}${release}${(topic.outputs || []).map(([title, path]) => external(original(path), `${title} ↗`, "pill" )).join("")}</div></section>
      </aside>
    </div>${references(topic.references)}`;
  }

  function drawMap() {
    const map = document.getElementById("guide-map");
    if (!map) return;
    const canvas = map.querySelector("canvas");
    if (getComputedStyle(canvas).display === "none") return;
    const bounds = map.getBoundingClientRect();
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(bounds.width * ratio);
    canvas.height = Math.round(bounds.height * ratio);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.scale(ratio, ratio);
    ctx.font = "600 11px system-ui, sans-serif";
    const colors = getComputedStyle(map);
    for (const [from, to, title, type] of data.graph.edges) {
      const a = map.querySelector(`[data-map-node="${from}"]`).getBoundingClientRect();
      const b = map.querySelector(`[data-map-node="${to}"]`).getBoundingClientRect();
      const vertical = Math.abs(b.left - a.left) < 2;
      const x1 = (vertical ? a.left + a.width / 2 : a.right) - bounds.left;
      const y1 = (vertical ? a.bottom : a.top + a.height / 2) - bounds.top;
      const x2 = (vertical ? b.left + b.width / 2 : b.left - 2) - bounds.left;
      const y2 = (vertical ? b.top - 2 : b.top + b.height / 2) - bounds.top;
      const mx = (x1 + x2) / 2;
      const my = (y1 + y2) / 2;
      const color = colors.getPropertyValue(type === "data" ? "--aqua" : "--accent").trim();
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.globalAlpha = 0.72;
      ctx.lineWidth = 1.4;
      ctx.setLineDash(type === "data" ? [4, 3] : []);
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      if (vertical) ctx.lineTo(x2, y2);
      else ctx.bezierCurveTo(mx, y1, mx, y2, x2, y2);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(x2, y2);
      ctx.lineTo(x2 - (vertical ? 3.4 : 7), y2 - (vertical ? 7 : 3.4));
      ctx.lineTo(x2 + (vertical ? 3.4 : -7), y2 + (vertical ? -7 : 3.4));
      ctx.fill();
      ctx.globalAlpha = 1;
      if (title && Math.abs(x2 - x1) > 36) {
        const size = ctx.measureText(title).width;
        ctx.fillStyle = colors.getPropertyValue("--surface").trim();
        ctx.fillRect(mx - size / 2 - 4, my - 17, size + 8, 14);
        ctx.fillStyle = color;
        ctx.textAlign = "center";
        ctx.fillText(title, mx, my - 6);
      }
    }
  }

  function render() {
    const requested = location.hash.slice(1);
    const named = byId.get(requested);
    active = named || null;
    const route = named ? named.group : titles.some(item => item[0] === requested) ? requested : "overview";
    navigation.innerHTML = titles.map(([key, title]) => `<a class="tab" href="#${key}"${route === key ? ' aria-current="page"' : ""}>${title}</a>`).join("");
    observer?.disconnect();
    page.innerHTML = named ? topicContent(named) : route === "overview" ? overview() : route === "directory" ? directory() : groupContent(route);
    document.title = `${named ? named.title : label(route)} · 数字生命图解手册`;
    const map = document.getElementById("guide-map");
    if (map) {
      drawMap();
      if (window.ResizeObserver) {
        observer = new ResizeObserver(drawMap);
        observer.observe(map);
      }
    }
  }

  const index = data.topics.map(topic => ({topic, body: [topic.id, topic.title, topic.version, topic.summary, topic.source, JSON.stringify(topic.steps), JSON.stringify(topic.notes || []), topic.widget === "replay" ? "token 预算 模型费用" : ""].join(" ").toLowerCase()}));
  function closeSearch() {
    results.hidden = true;
    query.setAttribute("aria-expanded", "false");
  }
  query.addEventListener("input", () => {
    const value = query.value.trim().toLowerCase();
    if (!value) { closeSearch(); return; }
    const words = value.split(/\s+/);
    const found = index.filter(item => words.every(word => item.body.includes(word)))
      .sort((a, b) => Number(b.topic.title.includes(value)) - Number(a.topic.title.includes(value))).slice(0, 9);
    results.innerHTML = found.length ? found.map(({topic}) => `<li><a href="#${topic.id}"><span>${topic.version ? `v${topic.version} · ` : ""}${escape(topic.title)}</span><small>${escape(groups.get(topic.group)[1])}</small></a></li>`).join("") : '<li class="empty">没有匹配的说明。</li>';
    results.hidden = false;
    query.setAttribute("aria-expanded", "true");
  });
  document.getElementById("search").addEventListener("submit", event => {
    event.preventDefault();
    if (!results.hidden) results.querySelector("a")?.click();
  });
  query.addEventListener("keydown", event => { if (event.key === "Escape") closeSearch(); });
  document.addEventListener("click", event => {
    if (!event.target.closest("#search") || event.target.closest("#results a")) closeSearch();
  });

  page.addEventListener("click", event => {
    const picture = event.target.closest("[data-picture]");
    if (picture) { showPicture(picture.dataset.picture); return; }
    const control = event.target.closest("[data-step]");
    if (control && active) {
      for (const button of page.querySelectorAll("[data-step]")) button.setAttribute("aria-pressed", String(button === control));
      document.getElementById("step-detail").innerHTML = explainStep(active, Number(control.dataset.step));
    }
    const option = event.target.closest("[data-choice]");
    if (option) {
      for (const button of option.parentNode.querySelectorAll("[data-choice]")) button.setAttribute("aria-pressed", String(button === option));
      document.getElementById("widget-result").innerHTML = choiceContent(option.dataset.choice, Number(option.dataset.index));
    }
  });
  page.addEventListener("change", event => {
    if (["auto-check", "auto-install"].includes(event.target.id)) {
      document.getElementById("widget-result").textContent = updateStatus(document.getElementById("auto-check").checked, document.getElementById("auto-install").checked);
    }
  });

  function setTheme(dark) {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    theme.textContent = dark ? "切换浅色" : "切换深色";
    theme.setAttribute("aria-pressed", String(dark));
    drawMap();
  }
  try { setTheme(localStorage.getItem("digital-life-guide-theme") === "dark"); } catch { setTheme(false); }
  theme.addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme !== "dark";
    setTheme(dark);
    try { localStorage.setItem("digital-life-guide-theme", dark ? "dark" : "light"); } catch { /* file:// 仍可切换当页主题 */ }
  });
  document.getElementById("build-version").textContent = `v${data.version}`;
  document.getElementById("build-version").href = `#${currentRelease}`;
  document.getElementById("footer").innerHTML = `<span>数字生命 · 对应 v${escape(data.version)} · ${data.documentCount} 份说明</span>${external(`${data.repo}/tree/main`, "GitHub 项目资料 ↗")}`;
  window.addEventListener("hashchange", () => { closeSearch(); render(); window.scrollTo(0, 0); });
  render();
})();

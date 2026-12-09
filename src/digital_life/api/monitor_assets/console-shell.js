"use strict";
(() => {
  const shell = document.querySelector('#console-sidebar');
  if (!shell) return;
  const current = document.body.dataset.page;
  const flags = document.body.dataset;
  const entries = [
    ['overview', '/console', '◈', '生活总览'],
    ['persona', '/console/persona', '♙', '人设'],
    ['settings', '/console/settings', '⚙', '设置', flags.integrations === '1' || flags.portableStorage === '1'],
    ['accounts', '/console/accounts', '♧', '账号与会话', flags.integrations === '1'],
    ['scenes', '/console/scenes', '◇', '场景', flags.presentation === '1'],
    ['projects', '/console/projects', '▤', '项目', flags.presentation === '1'],
    ['plugins', '/console/plugins', '▦', '插件'],
    ['skills', '/console/skills', '✧', 'Skill'],
    ['server', '/console/server', '≋', '服务器管理'],
    ['updates', '/console/updates', '↑', '应用更新', flags.updates === '1'],
  ];
  const node = (tag, value, className) => {
    const el = document.createElement(tag);
    if (value) el.textContent = value;
    if (className) el.className = className;
    return el;
  };
  const brand = node('a', '', 'console-brand');
  brand.href = '/console';
  brand.append(node('span', '✦', 'brand-mark'), node('span', '数字生命'));
  const toggle = node('button', '☰', 'console-drawer-toggle');
  toggle.type = 'button';
  toggle.setAttribute('aria-label', '展开侧栏');
  toggle.setAttribute('aria-controls', shell.id);
  toggle.setAttribute('aria-haspopup', 'dialog');
  toggle.setAttribute('aria-expanded', 'false');
  shell.before(toggle);
  const close = node('button', '×', 'console-drawer-close');
  close.type = 'button';
  close.setAttribute('aria-label', '关闭侧栏');
  const header = node('div', '', 'console-drawer-header');
  header.append(brand, close);
  const nav = node('nav', '', 'console-nav');
  nav.setAttribute('aria-label', '控制台');
  for (const [page, href, icon, label, visible] of entries) {
    if (visible === false) continue;
    const link = node('a');
    link.href = href;
    const marker = node('span', icon, 'nav-mark');
    marker.setAttribute('aria-hidden', 'true');
    link.append(marker, node('span', label));
    if (page === current) link.setAttribute('aria-current', 'page');
    nav.append(link);
  }
  const bottom = node('div', '', 'console-sidebar-footer');
  const release = node('small', '', 'console-release');
  const logout = node('button', '退出账号', 'nav-logout');
  logout.type = 'button';
  if (flags.booting !== '1') bottom.append(release, logout);
  if (flags.localLauncher === '1') {
    const exit = node('button', '退出数字生命');
    exit.type = 'button';
    exit.addEventListener('click', async () => {
      exit.disabled = true;
      try {
        const result = await fetch('/console/api/application/exit', {method: 'POST', mode: 'same-origin'});
        if (!result.ok) throw Error('无法退出数字生命。');
        exit.textContent = '正在结束本机运行…';
      } catch {
        exit.disabled = false;
      }
    });
    bottom.append(exit);
  }
  shell.append(header, nav, bottom);
  toggle.addEventListener('click', () => {
    shell.showModal();
    toggle.setAttribute('aria-expanded', 'true');
    close.focus();
  });
  close.addEventListener('click', () => shell.close());
  shell.addEventListener('close', () => {
    toggle.setAttribute('aria-expanded', 'false');
    toggle.focus({preventScroll: true});
  });
  const outside = event => event.target === shell && event.clientX >= shell.getBoundingClientRect().right;
  let pressedOutside = false;
  shell.addEventListener('pointerdown', event => { pressedOutside = outside(event); });
  shell.addEventListener('click', event => {
    if (pressedOutside && outside(event)) shell.close();
    pressedOutside = false;
  });
  if (flags.booting === '1') {
    for (const control of document.querySelectorAll('main button, main input, main select, main textarea')) {
      control.disabled = true;
    }
    return;
  }
  window.consoleSession = fetch('/console/api/session', {mode: 'same-origin', cache: 'no-store'})
    .then(async response => {
      if (response.status === 401) {
        location.replace('/login');
        return null;
      }
      if (!response.ok) throw Error('控制台会话暂时不可用。');
      const data = await response.json();
      release.textContent = 'v' + data.release;
      return data;
    }).catch(error => {
      const notice = document.querySelector('#page-notice') || document.querySelector('#notice');
      if (notice) {
        notice.hidden = false;
        notice.textContent = error.message;
      }
      return null;
    });
  logout.addEventListener('click', async () => {
    const response = await fetch('/console/api/session', {method: 'DELETE', mode: 'same-origin'});
    if (response.ok || response.status === 401) location.replace('/login');
  });
})();

"use strict";
(() => {
  const shell = document.querySelector('#console-sidebar');
  if (!shell) return;
  const flags = document.body.dataset;
  const booting = flags.booting === '1';
  const entries = [
    [
      ['overview', '/console', 'grid', '生活总览'],
      ['persona', '/console/persona', 'person', '人设'],
      ['scenes', '/console/scenes', 'image', '场景', flags.presentation === '1'],
      ['projects', '/console/projects', 'folder', '项目', flags.presentation === '1'],
      ['plugins', '/console/plugins', 'plugin', '插件'],
      ['skills', '/console/skills', 'book', 'Skill'],
      ['accounts', '/console/accounts', 'messages', '账号与会话', flags.integrations === '1'],
    ],
    [
      ['settings', '/console/settings', 'settings', '设置', flags.integrations === '1' || flags.portableStorage === '1'],
      ['server', '/console/server', 'server', '服务器管理'],
      ['updates', '/console/updates', 'download', '应用更新', flags.updates === '1'],
    ],
  ];
  const paths = {
    grid: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
    person: 'M5 20v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2M15.5 8a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0Z',
    image: 'M3 6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM21 16l-5-5-7 9m1-11a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z',
    folder: 'M3 19V6a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v2M3 19l3-9h15a1 1 0 0 1 1 1.3l-2.3 6.5a2 2 0 0 1-1.9 1.2z',
    plugin: 'M4 4h6a2 2 0 1 1 4 0h6v6a2 2 0 1 1 0 4v6h-6a2 2 0 1 0-4 0H4v-6a2 2 0 1 0 0-4Z',
    book: 'M12 6v14M3 4h4a5 5 0 0 1 5 2 5 5 0 0 1 5-2h4v14h-4a5 5 0 0 0-5 2 5 5 0 0 0-5-2H3zM6 9h3m6 4 1.4 1.4 2.6-3',
    messages: 'M4 4h12a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H8l-4 3v-3a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm17 5h.1a1 1 0 0 1 .9 1v6a2 2 0 0 1-2 2v3l-4-3h-3',
    settings: 'M10 3h4l.5 2.4 2 .9 2-1.1 2 3.5-1.7 1.6v2.4l1.7 1.6-2 3.5-2-1.1-2 .9L14 21h-4l-.5-2.4-2-.9-2 1.1-2-3.5 1.7-1.6v-2.4L3.5 8.7l2-3.5 2 1.1 2-.9zM14.5 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z',
    server: 'M4 4h16a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zm0 10h16a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1zM6.5 7h.01m-.01 10h.01',
    download: 'M12 3v12m-4-4 4 4 4-4m-12 5v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3',
    logout: 'M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4m-1-8h12m-4-4 4 4-4 4',
    power: 'M12 3v9m5-6a8 8 0 1 1-10 0',
  };
  const node = (tag, value, className) => {
    const element = document.createElement(tag);
    if (value) element.textContent = value;
    if (className) element.className = className;
    return element;
  };
  const icon = name => {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'console-nav-icon');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS(svg.namespaceURI, 'path');
    path.setAttribute('d', paths[name]);
    svg.append(path);
    return svg;
  };
  const brand = node('a', '', 'console-brand');
  brand.href = '/console';
  brand.title = '数字生命';
  const logo = node('img', '', 'brand-mark');
  logo.src = '/console/assets/pixel-house.png';
  logo.alt = '';
  logo.width = logo.height = 30;
  brand.append(logo, node('span', '数字生命', 'console-brand-label'));

  const nav = node('nav', '', 'console-nav');
  nav.setAttribute('aria-label', '控制台');
  let activeIcon;
  for (const items of entries) {
    const group = node('div', '', 'console-nav-group');
    for (const [page, href, name, label, visible] of items) {
      if (visible === false) continue;
      const link = node('a');
      link.href = href;
      link.title = label;
      const marker = node('span', '', 'console-nav-mark');
      marker.append(icon(name));
      link.append(marker, node('span', label, 'console-nav-label'));
      if (page === flags.page) {
        link.setAttribute('aria-current', 'page');
        activeIcon = name;
      }
      group.append(link);
    }
    nav.append(group);
  }
  if (activeIcon && flags.page !== 'overview') {
    const heading = document.querySelector('.console-main h1');
    if (heading) {
      const marker = node('span', '', 'console-page-mark');
      marker.append(icon(activeIcon));
      heading.classList.add('console-page-title');
      heading.prepend(marker);
    }
  }

  const bottom = node('div', '', 'console-sidebar-footer');
  const release = node('small', '', 'console-release');
  const logout = node('button', '', 'console-sidebar-action');
  logout.type = 'button';
  logout.title = '退出账号';
  logout.append(icon('logout'), node('span', '退出账号', 'console-nav-label'));
  if (!booting) bottom.append(release, logout);
  if (!booting && flags.localLauncher === '1') {
    const exit = node('button', '', 'console-sidebar-action');
    const exitLabel = node('span', '退出数字生命', 'console-nav-label');
    exit.type = 'button';
    exit.title = '退出数字生命';
    exit.append(icon('power'), exitLabel);
    exit.addEventListener('click', async () => {
      exit.disabled = true;
      try {
        const result = await fetch('/console/api/application/exit', {method: 'POST', mode: 'same-origin'});
        if (!result.ok) throw Error('无法退出数字生命。');
        exitLabel.textContent = exit.title = '正在结束本机运行…';
      } catch {
        exit.disabled = false;
      }
    });
    bottom.append(exit);
  }
  const sidebar = node('div', '', 'console-sidebar-inner');
  sidebar.append(brand, nav);
  if (!booting) sidebar.append(bottom);
  shell.append(sidebar);

  if (booting) {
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
      release.textContent = release.title = 'v' + data.release;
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

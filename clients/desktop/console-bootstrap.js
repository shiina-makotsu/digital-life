import { readFile } from 'node:fs/promises'
import { join } from 'node:path'

export const consoleScheme = 'digital-life-console'
export const initialConsole = consoleScheme + '://local/console'

const pages = new Map([
  ['/console', ['overview', '生活总览']],
  ['/console/persona', ['persona', '人设管理']],
  ['/console/settings', ['settings', '设置']],
  ['/console/accounts', ['accounts', '账号与会话']],
  ['/console/scenes', ['scenes', '场景']],
  ['/console/projects', ['projects', '项目']],
  ['/console/plugins', ['plugins', '插件']],
  ['/console/skills', ['skills', 'Skill']],
  ['/console/server', ['server', '服务器管理']],
  ['/console/updates', ['updates', '应用更新']],
])

const staticPanels = new Set(['settings', 'accounts', 'updates'])
const assets = new Map([
  ['console.css', 'text/css'],
  ['console-shell.js', 'application/javascript'],
  ['makotsu-portrait.webp', 'image/webp'],
  ['pixel-house.png', 'image/png'],
])
const policy = "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'"
const sceneFrame = /<iframe\b[^>]*><\/iframe>/g

function localURL(value) {
  if (!URL.canParse(value)) return null
  const url = new URL(value)
  return url.protocol === consoleScheme + ':' && url.host === 'local'
    && !url.username && !url.password ? url : null
}

export function bootstrapPage(value) {
  return pages.get(localURL(value)?.pathname)?.[0]
}

export async function bootstrapResponse(directory, request) {
  const address = localURL(request.url)
  if (!address || request.method !== 'GET') return new Response(null, {status: 404})
  const assetPrefix = '/console/assets/'
  const asset = address.pathname.slice(assetPrefix.length)
  if (address.pathname.startsWith(assetPrefix) && assets.has(asset)) {
    return new Response(await readFile(join(directory, asset)), {
      headers: {'Content-Type': assets.get(asset), 'X-Content-Type-Options': 'nosniff'},
    })
  }
  const page = pages.get(address.pathname)
  if (!page) return new Response(null, {status: 404})
  const [pane, title] = page
  const outer = await readFile(join(directory, 'console.html'), 'utf8')
  let panel
  if (staticPanels.has(pane)) {
    panel = '<header class="page-heading"><div><h1>' + title + '</h1></div></header>'
  } else {
    panel = await readFile(join(directory, 'console-' + pane + '.html'), 'utf8')
  }
  if (pane === 'overview') {
    panel = panel.replace(sceneFrame,
      '<div class="boot-scene"><p class="subtle" id="boot-scene-status">正在准备场景素材</p></div>')
      .replace('aria-labelledby="life-diary-title" hidden', 'aria-labelledby="life-diary-title"')
      .replace('正在获取天气', '等待本机服务')
  } else {
    panel = panel.replace(sceneFrame, '') + '<section class="section-card" aria-busy="true"><p class="subtle" id="boot-panel-status" role="status">正在准备本机数据</p></section>'
  }
  const html = outer.replace('{{PAGE}}', pane).replace('{{TITLE}}', title)
    .replace('{{FLAGS}}', 'data-booting="1" data-integrations="1" data-presentation="1" data-portable-storage="1" data-updates="1"')
    .replace('{{CONTENT}}', panel)
    .replace('<script type="module" src="/console/assets/console.js"></script>', '')
  return new Response(html, {
    headers: {'Content-Type': 'text/html; charset=utf-8', 'Content-Security-Policy': policy},
  })
}

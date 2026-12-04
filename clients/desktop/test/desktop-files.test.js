import assert from 'node:assert/strict'
import test from 'node:test'
import { chmod, mkdir, mkdtemp, realpath, rename, rm, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { DesktopFiles, petBesideIcon } from '../desktop-files.js'
import { DesktopFilePermits } from '../desktop-file-permits.js'
import { portableMove } from '../desktop-files-native.js'

async function fixture(t) {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'digital-life-files-')))
  t.after(() => rm(root, {recursive:true, force:true}))
  const desktop = join(root, '桌面')
  await mkdir(desktop)
  const path = join(desktop, '笔记.txt')
  const folder = join(desktop, '文档')
  await writeFile(path, 'temporary')
  await mkdir(folder)
  const actions = []
  const catalog = new DesktopFiles(desktop, {
    shell: {
      openPath: async path => { actions.push(['open', path]); return '' },
      trashItem: async path => { await rename(path, join(root, '模拟回收站')); actions.push(['trash', path]) },
    },
    layout: {
      list: async () => ({canPlace:true, items:[{path, point:{x:40,y:100}}]}),
      place: async (...args) => { actions.push(['place', ...args]) },
    },
  })
  return {root, desktop, path, folder, catalog, actions}
}

test('只公开桌面对象 ID，走到图标位置后用系统端口打开、挪动和回收', async t => {
  const {root, desktop, path, catalog, actions} = await fixture(t)
  if (process.platform !== 'win32') await symlink(join(root, '模拟回收站'), join(desktop, 'link'))
  const {items} = await catalog.list()
  const note = items.find(item => item.name === '笔记.txt')
  assert.equal(items.length, 2)
  assert.equal(note.canPlace, true)
  assert.equal(note.path, undefined)
  assert.deepEqual(await catalog.position(await catalog.item(note.id)), {x:40,y:100})
  await assert.rejects(catalog.execute({id:path, kind:'trash'}), {message:'desktop_item_changed'})
  await catalog.execute({id:note.id, kind:'open'})
  await catalog.execute({id:note.id, kind:'place', point:{x:700,y:503}})
  const receipt = await catalog.execute({id:note.id, kind:'trash'})
  assert.equal(receipt.name, note.name)
  assert.deepEqual(actions, [['open', path], ['place', path, {x:700,y:503}], ['trash',path]])
  await assert.rejects(catalog.execute({id:note.id, kind:'trash'}), {message:'desktop_item_changed'})
})

test('授权只匹配原文件和目标目录，用完后重开客户端也不会重做', async t => {
  const {root, desktop, path, folder, catalog} = await fixture(t)
  catalog.moveFile = rename
  const permissions = join(root, 'permissions.json')
  const permits = new DesktopFilePermits(permissions)
  const {items} = await catalog.list()
  const note = items.find(item => item.name === '笔记.txt')
  const target = items.find(item => item.name === '文档')
  await permits.authorize(catalog, {kind:'move', mode:'allow', id:note.id, targetId:target.id})
  assert.equal(await permits.propose(catalog, 'game'), null)
  const proposal = await permits.propose(catalog, 'clean')
  assert.equal(proposal.mode, 'allow')
  await permits.consume(proposal.grantId)
  await catalog.execute(proposal)
  const restarted = new DesktopFilePermits(permissions)
  await restarted.load()
  assert.equal(restarted.canPropose, false)
  await assert.rejects(restarted.refreshProposal(catalog, proposal), {message:'desktop_permission_revoked'})
  await assert.rejects(writeFile(join(folder, '笔记.txt'), 'collision', {flag:'wx'}), {code:'EEXIST'})
  await assert.rejects(rename(path, join(desktop, '不存在.txt')), {code:'ENOENT'})
})

test('重新创建同名文件不会继承回收授权，改过内容的程序不会自主启动', async t => {
  const {root, desktop, path, catalog} = await fixture(t)
  const run = join(desktop, process.platform === 'win32' ? 'example.exe' : 'example')
  await writeFile(run, 'first-version')
  if (process.platform !== 'win32') await chmod(run, 0o700)
  catalog.launch = () => { assert.fail('an altered program must not be started') }
  const permits = new DesktopFilePermits(join(root, 'permissions.json'))
  const {items} = await catalog.list()
  const id = items.find(item => item.name === '笔记.txt').id
  await permits.authorize(catalog, {kind:'trash', mode:'confirm', id})
  await permits.authorize(catalog, {kind:'run', mode:'allow', id:items.find(item => item.kind === 'program').id})
  await rename(path, join(root, 'original'))
  await writeFile(path, 'replacement')
  assert.equal(await permits.propose(catalog, 'clean'), null)
  const proposal = await permits.propose(catalog, 'use_computer')
  await writeFile(run, 'second-version')
  await assert.rejects(catalog.execute(proposal), {message:'desktop_program_changed'})
})

test('系统移动不会覆盖已有同名文件', {skip: process.platform === 'win32'}, async t => {
  const {path, folder} = await fixture(t)
  const destination = join(folder, '笔记.txt')
  await writeFile(destination, 'existing')
  const move = portableMove(process.platform)
  await assert.rejects(move(path, destination), {message:'desktop_move_conflict'})
  await rm(destination)
  await move(path, destination)
  await assert.rejects(writeFile(destination, 'conflict', {flag:'wx'}), {code:'EEXIST'})
})

test('角色用真实屏幕坐标走到图标旁，允许副屏坐标为负值', () => {
  const area = {x:-1920, y:0, width:1920, height:1000}
  const bounds = {width:240, height:240}
  const left = petBesideIcon(bounds, area, {x:-1900,y:8})
  assert.deepEqual(left, {x:-1920,y:0})
  const right = petBesideIcon(bounds, area, {x:-60,y:955})
  assert.deepEqual(right, {x:-240,y:752})
})

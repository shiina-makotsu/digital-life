import { randomUUID } from 'node:crypto'
import { readFile, rename, rm, writeFile } from 'node:fs/promises'

const supportedKinds = new Set(['move', 'trash', 'run'])
const periods = { clean: ['move', 'trash'], use_computer: ['move', 'trash', 'run'], maintain_server: ['run'] }
const sameItem = (saved, current) => saved.name === current.view.name && saved.identity === current.identity
const pin = item => ({name: item.view.name, identity: item.identity})

export class DesktopFilePermits {
  #state = {grants: [], receipts: []}

  constructor(path) {
    this.path = path
  }

  async load() {
    try {
      const saved = JSON.parse(await readFile(this.path, 'utf8'))
      if (saved.version === 1 && Array.isArray(saved.grants) && Array.isArray(saved.receipts)) {
        this.#state = {grants: saved.grants.slice(0, 128), receipts: saved.receipts.slice(0, 30)}
      }
    } catch (error) {
      if (error.code !== 'ENOENT') throw new Error('desktop_permissions_unavailable')
    }
  }

  async save(state) {
    const temporary = this.path + '.new'
    try {
      await writeFile(temporary, JSON.stringify({version: 1, ...state}) + '\n', {mode: 0o600})
      await rename(temporary, this.path)
      this.#state = state
    } finally {
      await rm(temporary, {force: true}).catch(() => {})
    }
  }

  get canPropose() {
    return this.#state.grants.length > 0
  }

  view() {
    return {
      grants: this.#state.grants.map(grant => ({
        grantId: grant.grantId, name: grant.source.name, target: grant.destination?.name,
        kind: grant.kind, mode: grant.mode,
      })),
      receipts: this.#state.receipts,
    }
  }

  async authorize(catalog, request) {
    if (!supportedKinds.has(request.kind) || !['allow', 'confirm'].includes(request.mode)) {
      throw new Error('desktop_action_unsupported')
    }
    const item = await catalog.item(request.id)
    const grant = {
      grantId: randomUUID(), source: pin(item), kind: request.kind, mode: request.mode,
    }
    if (request.kind === 'move') {
      const destination = await catalog.item(request.targetId)
      if (!item.view.canMove || request.id === request.targetId || destination.view.kind !== 'directory') {
        throw new Error('desktop_move_unsupported')
      }
      grant.destination = pin(destination)
    }
    if (request.kind === 'run') {
      if (!item.view.canRun) throw new Error('desktop_run_unsupported')
      if (grant.mode === 'allow') grant.programDigest = await catalog.programDigest(item)
    }
    const grants = this.#state.grants.filter(old => !(old.kind === grant.kind && sameItem(old.source, item)))
    if (grants.length >= 128) throw new Error('desktop_permission_limit')
    await this.save({...this.#state, grants: [...grants, grant]})
  }

  async consume(grantId) {
    const grants = this.#state.grants.filter(grant => grant.grantId !== grantId)
    if (grants.length === this.#state.grants.length) throw new Error('desktop_permission_revoked')
    // 一次性授权先核销再执行，进程中途退出也不会自动重做。
    await this.save({...this.#state, grants})
  }

  async record(receipt) {
    await this.save({...this.#state, receipts: [receipt, ...this.#state.receipts].slice(0, 30)})
  }

  async propose(catalog, activityKind) {
    const candidates = this.#state.grants.filter(grant => periods[activityKind]?.includes(grant.kind))
    if (!candidates.length) return null
    const {items} = await catalog.list()
    const byName = new Map(items.map(item => [item.name, item.id]))
    for (const grant of candidates) {
      if (grant.kind === 'run' && grant.mode === 'allow' && !/^[0-9a-f]{64}$/.test(grant.programDigest)) continue
      const id = byName.get(grant.source.name)
      const item = await catalog.item(id).catch(() => null)
      if (!item || !sameItem(grant.source, item)) continue
      const targetId = grant.destination ? byName.get(grant.destination.name) : null
      if (grant.destination) {
        const target = await catalog.item(targetId).catch(() => null)
        if (!target || !sameItem(grant.destination, target)) continue
      }
      return {id, targetId, kind: grant.kind, mode: grant.mode, grantId: grant.grantId,
        source: pin(item), destination: grant.destination, programDigest: grant.programDigest}
    }
    return null
  }

  async refreshProposal(catalog, proposal) {
    if (!this.#state.grants.some(grant => grant.grantId === proposal.grantId)) {
      throw new Error('desktop_permission_revoked')
    }
    const {items} = await catalog.list()
    const matching = async (pin) => {
      const treeItem = items.find(item => item.name === pin.name)
      const item = await catalog.item(treeItem?.id)
      if (!sameItem(pin, item)) throw new Error('desktop_item_changed')
      return treeItem.id
    }
    return {...proposal, id: await matching(proposal.source),
      targetId: proposal.destination ? await matching(proposal.destination) : null}
  }
}

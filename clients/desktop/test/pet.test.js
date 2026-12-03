import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

const source = readFileSync(new URL('../room/pet.js', import.meta.url), 'utf8')
const pet = vm.runInNewContext(`${source}\n;({ firstEditionPet, petClipFor, petClips })`)

test('Makotsu is the default with the original eight-frame idle cycle', () => {
  assert.equal(pet.firstEditionPet, 'Makotsu')
  const idle = pet.petClipFor(null)
  assert.equal(idle, 'idle')
  assert.equal(pet.petClips.get(idle).frames, 8)
  assert.equal(pet.petClips.get(idle).stepMs, 90)
})

test('active tasks select distinct animations, with sleep taking precedence', () => {
  const reading = { sleep_phase: 'awake', activity: { status: 'running', kind: 'read' } }
  assert.equal(pet.petClipFor(reading), 'reading')
  assert.equal(pet.petClipFor({ ...reading, sleep_phase: 'forced_sleep' }), 'sleeping')
  assert.equal(pet.petClipFor({ activity: { status: 'running', kind: 'brew_tea' } }), 'pouring')
  assert.equal(pet.petClipFor({ activity: { status: 'paused', kind: 'brew_tea' } }), 'idle')
  assert.equal(pet.petClipFor({ activity: { status: 'running', kind: 'future_action' } }), 'idle')
})

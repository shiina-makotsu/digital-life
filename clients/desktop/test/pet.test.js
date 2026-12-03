import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

const source = readFileSync(new URL('../room/pet.js', import.meta.url), 'utf8')
const pet = vm.runInNewContext(`${source}\n;({ firstEditionPet, petClipFor, petClips })`)

test('Makotsu defaults to the front-facing eight-frame idle', () => {
  assert.equal(pet.firstEditionPet, 'Makotsu')
  const idle = pet.petClipFor(null)
  assert.equal(idle, 'idle')
  const clip = pet.petClips.get(idle)
  assert.equal(clip.asset, 'makotsu_idle_front.png')
  assert.equal(clip.frames, 8)
  assert.equal(clip.frameDurations.length, 8)
  assert.ok(clip.frameDurations[0] > clip.frameDurations[5])
})

test('active tasks select distinct animations, with sleep taking precedence', () => {
  const reading = { sleep_phase: 'awake', activity: { status: 'running', kind: 'read' } }
  assert.equal(pet.petClipFor(reading), 'reading')
  assert.equal(pet.petClipFor({ ...reading, sleep_phase: 'forced_sleep' }), 'sleeping')
  assert.equal(pet.petClipFor({ activity: { status: 'running', kind: 'brew_tea' } }), 'pouring')
  assert.equal(pet.petClipFor({ activity: { status: 'running', kind: 'bathroom' } }), 'walk')
  assert.equal(pet.petClipFor({ activity: { status: 'paused', kind: 'brew_tea' } }), 'idle')
  assert.equal(pet.petClipFor({ activity: { status: 'running', kind: 'future_action' } }), 'idle')
})

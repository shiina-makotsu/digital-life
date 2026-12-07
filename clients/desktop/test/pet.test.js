import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'

const source = readFileSync(new URL('../room/pet.js', import.meta.url), 'utf8')
const smooth = readFileSync(new URL('../room/motion-frames.js', import.meta.url), 'utf8')
const pet = vm.runInNewContext(`${smooth}\n${source}\n;({ firstEditionPet, petClipFor, petClips, smoothPetClips,
  everydayMotions, everydayMotionAt, canUseEverydayMotion, sleepMotionAt, petFrameEnds, petFrameAt })`)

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

test('自定义场景和默认卧室共用同一行空手用餐帧', () => {
  const meal = { sleep_phase: 'awake', activity: { status: 'running', kind: 'eat_meal' } }
  const generic = pet.petClips.get(pet.petClipFor(meal))
  const bedroom = pet.petClips.get(pet.petClipFor({ ...meal, scene: { bedroom: { anchor: 'desk' } } }))
  assert.equal(generic.asset, 'bedroom-desk.webp')
  assert.equal(bedroom.asset, generic.asset)
  assert.equal(bedroom.first, generic.first)
  assert.equal(bedroom.frames, 4)
  assert.notEqual(bedroom.anchor, generic.anchor)
})

test('ambient poses preserve front idle and use a single deterministic sequence for both surfaces', () => {
  const windowStart = 26000 * 14
  assert.equal(pet.everydayMotionAt(windowStart).clip, 'idle')
  assert.equal(pet.everydayMotionAt(windowStart + 10500).clip, 'sit_down')
  assert.equal(pet.everydayMotionAt(windowStart + 11960).clip, 'chair_rest')
  assert.equal(pet.everydayMotionAt(windowStart + 21360).clip, 'rise_from_chair')
  assert.equal(pet.everydayMotionAt(windowStart + 25800).clip, 'idle')
  assert.equal(pet.everydayMotionAt(windowStart + 26000 * 4 + 11000).clip, 'prone_rest')
  assert.equal(pet.canUseEverydayMotion({ sleep_phase: 'awake', activity: null }), true)
  assert.equal(pet.canUseEverydayMotion({ sleep_phase: 'awake', activity: { status: 'running' } }), false)
  assert.equal(pet.canUseEverydayMotion({ sleep_phase: 'sleeping', activity: null }), false)
  assert.equal(pet.canUseEverydayMotion(null), false)
  assert.equal(pet.everydayMotions.size, 22)
  assert.equal(pet.petClips.get('rise_from_squat').reverse, true)
  assert.ok(readFileSync(new URL('../room/assets/makotsu/postures.png', import.meta.url)).length > 8)
})

test('每个动作使用自己的补帧节奏，显示刷新率不改变动作总时长', () => {
  const { smoothPetClips, petFrameEnds, petFrameAt } = pet
  for (const id of pet.petClips.keys()) {
    const clip = smoothPetClips[id]
    const original = pet.petClips.get(id)
    if (id === 'walk') {
      assert.equal(clip.asset,'makotsu_walk.png')
      assert.deepEqual(Array.from(clip.poses),[0,1,2,3,4,5,6,7])
      assert.equal(clip.frameDurations.length,original.frames)
      assert.equal(petFrameEnds(clip.frameDurations).at(-1),880)
    } else assert.ok(clip.frameDurations.length > original.frames,id)
    assert.ok(clip.frameDurations.every(ms => ms >= 20), id)
    assert.equal(clip.poses.length, clip.frameDurations.length, id)
  }
  assert.equal(smoothPetClips.bed_sleep.fps, 12)
  assert.equal(smoothPetClips.bed_upright.fps, 24)
  assert.equal(smoothPetClips.wash_brush.fps, 36)
  const ends = petFrameEnds(smoothPetClips.wash_brush.frameDurations)
  assert.equal(ends.at(-1), 500)
  assert.equal(petFrameAt(ends, 500, false), 0)
  assert.equal(petFrameAt(ends, 500, true), ends.length - 1)
  assert.equal(petFrameAt(ends, 2040, false), 1)
})

test('睡眠时先静卧，再翻身裹被子，辗转后重新躺稳', () => {
  assert.equal(pet.sleepMotionAt(0).name, 'rest')
  assert.equal(pet.sleepMotionAt(17300).name, 'turn')
  assert.ok(pet.sleepMotionAt(17300).pull > 0)
  assert.equal(pet.sleepMotionAt(19000).pull, 1)
  assert.equal(pet.sleepMotionAt(71400).name, 'toss')
  assert.notEqual(pet.sleepMotionAt(71400).roll, pet.sleepMotionAt(73600).roll)
  assert.equal(pet.sleepMotionAt(75400).name, 'rest')
  assert.equal(pet.sleepMotionAt(17300, true).roll, 0)
})

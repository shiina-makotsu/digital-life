import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'
import { petPosition, petRelease, petTravel, pickupDelay, pickupDistance } from '../desktop-pet-motion.js'

const source = readFileSync(new URL('../room/pet.js', import.meta.url), 'utf8')
const smooth = readFileSync(new URL('../room/motion-frames.js', import.meta.url), 'utf8')
const pet = vm.runInNewContext(`${smooth}\n${source}\n;({ firstEditionPet, petClipFor, petClips, smoothPetClips,
  everydayMotions, everydayMotionAt, canUseEverydayMotion, sleepMotionAt, petFrameEnds, petFrameAt,
  desktopNightTransition, desktopNightClip, desktopLocalPeriod, desktopLocalOutfit,
  desktopDressedClip, desktopThermalState })`)

test('桌宠按本机时刻和气温换装，手动装束独立于昼夜', () => {
  const snapshot = {world_timezone:'UTC', world_period:'day', sleep_outfit:'underwear'}
  const time = (hour, minute = 0) => new Date(2026, 11, 8, hour, minute)
  assert.equal(pet.desktopLocalOutfit(snapshot, time(6, 59)), 'underwear')
  assert.equal(pet.desktopLocalOutfit(snapshot, time(7)), 'coat')
  assert.equal(pet.desktopLocalOutfit(snapshot, time(18, 59)), 'coat')
  assert.equal(pet.desktopLocalOutfit(snapshot, time(19)), 'underwear')
  assert.equal(pet.desktopLocalOutfit(null, time(20)), 'pajamas')
  assert.equal(pet.desktopLocalOutfit(snapshot, time(14), 'pajamas'), 'pajamas')
  assert.equal(pet.desktopLocalPeriod(time(14)), 'day')
  assert.equal(pet.desktopLocalOutfit(snapshot, time(22), 'coat'), 'coat')
  assert.equal(pet.desktopDressedClip('desktop_walk', 'underwear'), 'underwear_desktop_walk')
  assert.equal(pet.desktopDressedClip('desktop_icon_bite', 'pajamas'), 'pajamas_desktop_icon_bite')
  assert.equal(pet.desktopDressedClip('wave', 'coat'), 'wave')
  assert.equal(pet.desktopThermalState('pajamas', 24), 'hot')
  assert.equal(pet.desktopThermalState('underwear', 18), 'cold')
  assert.equal(pet.desktopThermalState('underwear', 18.1), '')
  assert.equal(pet.desktopThermalState('pajamas', null), '')
})

test('自动换装保留各类装束的偏好，手动换装覆盖本机时刻和气温', () => {
  const choices = {coat:'coat-knit', pajamas:'pajamas-robe', underwear:'underwear-bone'}
  const warm = {sleep_outfit:'underwear'}
  const cool = {sleep_outfit:'pajamas'}
  const morning = new Date(2026, 11, 8, 8)
  const night = new Date(2026, 11, 8, 20)
  assert.equal(pet.desktopLocalOutfit(warm, morning, 'auto', choices), 'coat-knit')
  assert.equal(pet.desktopLocalOutfit(warm, night, 'auto', choices), 'underwear-bone')
  assert.equal(pet.desktopLocalOutfit(cool, night, 'auto', choices), 'pajamas-robe')
  assert.equal(pet.desktopLocalOutfit(cool, night, 'coat-mesh', choices), 'coat-mesh')
  assert.equal(pet.desktopLocalOutfit(warm, night, 'auto', {...choices, underwear:'pajamas-slip'}), 'underwear')
  assert.equal(pet.desktopDressedClip('desktop_walk', 'coat-mesh'), 'coat-mesh_desktop_walk')
  assert.equal(pet.desktopDressedClip('wave', 'pajamas-shirt'), 'pajamas-shirt_wave')
  assert.equal(pet.desktopThermalState('pajamas-shorts', 28), 'hot')
  assert.equal(pet.desktopThermalState('underwear-veil', 14), 'cold')
})

test('桌宠夜间使用天气选中的服装，起床后才换回日常帧', () => {
  const awake = {environment:'desktop', sleep_phase:'awake'}
  const sleeping = {environment:'desktop', sleep_phase:'sleeping', sleep_outfit:'underwear'}
  const night = pet.desktopNightTransition(null, awake, sleeping, 100)
  assert.equal(pet.desktopNightClip(night, 100, false).clip, 'underwear_idle')
  assert.equal(pet.desktopNightClip(night, 1500, false).clip, 'underwear_lie_down')
  assert.equal(pet.desktopNightClip(night, 8000, false).clip, 'underwear_rest')
  const wake = pet.desktopNightTransition(night, sleeping, awake, 8100)
  assert.equal(pet.desktopNightClip(wake, 8300, false).clip, 'underwear_rise')
  assert.equal(pet.desktopNightClip(wake, 15000, false), null)
  const cold = pet.desktopNightTransition(null, null, {...sleeping, sleep_outfit:'pajamas'}, 0)
  assert.equal(pet.desktopNightClip(cold, 0, true).clip, 'pajamas_rest')
})

test('桌宠跟随全局光标跨屏，按住时悬空，松手后落地', () => {
  const handlers = new Map()
  const motions = []
  const bounds = {x:-1200,y:0,width:1200,height:900}
  const display = {id:1, bounds, workArea:bounds}
  let cursor = {x:150,y:200}
  let now = 0
  let position = [100, 170]
  let ignored
  let poll
  const window = {isVisible:()=>true, isDestroyed:()=>false, getPosition:()=>position,
    setPosition:(x,y)=>{
      assert.equal(x, x | 0)
      assert.equal(y, y | 0)
      position=[x,y]
    }, setIgnoreMouseEvents:value=>{ignored=value},
    webContents:{send:(name, value)=>{ if (name === 'room:pet-motion') motions.push(value.clip) }},
    getBounds:()=>({x:position[0],y:position[1],width:240,height:240})}
  const desktop = readFileSync(new URL('../desktop-pet.js', import.meta.url), 'utf8')
    .replace(/^import .+\r?\n/gm, '').replace('export function', 'function')
  const start = vm.runInNewContext(`${desktop}\nstartDesktopPet`, {
    screen:{getCursorScreenPoint:()=>cursor,
      getDisplayNearestPoint:()=>display, getAllDisplays:()=>[display]},
    performance:{now:()=>now}, petPosition, petRelease, petTravel, pickupDelay, pickupDistance,
    setInterval:tick=>{poll=tick},
  })
  start({action:(key,fn)=>handlers.set(key,fn), windows:new Map([['desktop',window]]),
    isLocked:()=>false, isClickThrough:()=>false})
  const send = (name,input) => handlers.get('room:'+name)(input,'desktop',window)
  // PointerEvent coordinates on a scaled display can be fractional.
  assert.equal(send('begin-pet-drag',{x:49.75,y:30.25}), true)
  cursor = {x:-600,y:415}
  send('hit-test',false)
  assert.equal(ignored, false)
  poll()
  assert.deepEqual(position, [-650,385])
  assert.deepEqual(motions, ['desktop_held'])
  assert.equal(send('end-pet-drag',true), true)
  assert.deepEqual(position, [-650,385])
  now = 150
  poll()
  assert.ok(position[1] > 385 && position[1] < 471)
  now = 400
  poll()
  assert.deepEqual(position, [-650,471])
  assert.deepEqual(motions, ['desktop_held','desktop_fall','desktop_land'])
  now = 800
  poll()
  cursor = {x:-600,y:501}
  assert.equal(send('begin-pet-drag',{x:49.75,y:30.25}), true)
  assert.equal(send('end-pet-drag',true), false)
  assert.equal(send('begin-pet-drag',{x:50,y:30}), true)
  now += pickupDelay
  poll()
  assert.equal(motions.at(-1), 'desktop_held')
  assert.equal(send('end-pet-drag',true), true)
  assert.equal(motions.at(-1), 'desktop_fall')
  assert.equal(send('begin-pet-drag',{x:50,y:30}), true)
  cursor = {x:-1192,y:506}
  poll()
  assert.equal(send('end-pet-drag',true), true)
  now += 300
  poll()
  assert.deepEqual(position, [-1302,476])
  assert.equal(motions.at(-1), 'desktop_peek')
  cursor = {x:-1182,y:506}
  assert.equal(send('begin-pet-drag',{x:120,y:30}), true)
  assert.equal(send('end-pet-drag',true), false)
  assert.deepEqual(position, [-1200,476])
  assert.equal(motions.at(-1), null)
})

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
